"""RAG pipeline — orchestrates retrieval, prompt construction, generation, streaming, and logging."""

import json
import time
import uuid
from collections.abc import AsyncIterator

import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.db.database import get_session_factory
from app.models.models import QueryLog
from app.observability.metrics import LLM_TOKENS_TOTAL
from app.observability.tracing import get_active_trace_id, get_tracer, record_span_error
from app.rag.cache import query_cache
from app.rag.llm import generate, generate_stream
from app.rag.prompts import SYSTEM_PROMPT, USER_PROMPT_TEMPLATE
from app.rag.retriever import RetrievedChunk, get_retriever
from app.schemas.schemas import QueryResponse, SourceOut

logger = structlog.get_logger()


def _build_context(chunks: list[RetrievedChunk]) -> str:
    """Assemble retrieved chunks into an LLM context string."""
    parts = []
    for i, chunk in enumerate(chunks):
        parts.append(
            f"[Source {i + 1}: {chunk.document_filename}, Chunk {chunk.chunk_index}]\n"
            f"{chunk.content}\n"
        )
    return "\n".join(parts)


def _to_sources(chunks: list[RetrievedChunk]) -> list[SourceOut]:
    return [
        SourceOut(
            chunk_id=c.chunk_id,
            document_id=c.document_id,
            document_filename=c.document_filename,
            content=c.content,
            chunk_index=c.chunk_index,
            score=c.score,
        )
        for c in chunks
    ]


def _record_token_metrics(token_usage: dict | None) -> None:
    if not token_usage:
        return
    prompt_t = token_usage.get("prompt_tokens") or 0
    comp_t = token_usage.get("completion_tokens") or 0
    if prompt_t:
        LLM_TOKENS_TOTAL.labels(token_type="prompt").inc(prompt_t)
    if comp_t:
        LLM_TOKENS_TOTAL.labels(token_type="completion").inc(comp_t)


async def _persist_failed_query_log(
    query_log_id: str,
    question: str,
    strategy: str,
    total_latency_ms: float,
    error_type: str,
    trace_id: str | None,
) -> None:
    """Persist failed query telemetry independently of caller transaction rollback."""
    try:
        session_factory = get_session_factory()
        async with session_factory() as err_db:
            err_db.add(
                QueryLog(
                    id=uuid.UUID(query_log_id),
                    question=question,
                    retrieval_strategy=strategy,
                    latency_ms=total_latency_ms,
                    error=error_type,
                    trace_id=trace_id,
                )
            )
            await err_db.commit()
    except Exception:
        logger.warning("failed_to_persist_query_error", query_log_id=query_log_id)


async def run_rag_pipeline(
    question: str,
    strategy: str,
    top_k: int,
    db: AsyncSession,
    bypass_cache: bool = False,
) -> QueryResponse:
    """Execute the full RAG pipeline: cache check -> embed -> retrieve -> build_prompt -> llm_generate -> persist."""
    settings = get_settings()
    tracer = get_tracer()
    pipeline_start = time.perf_counter()
    query_log_id = str(uuid.uuid4())
    trace_id = None

    with tracer.start_as_current_span("rag_pipeline") as span:
        span.set_attribute("query.log_id", query_log_id)
        span.set_attribute("retrieval.strategy", strategy)
        span.set_attribute("retrieval.top_k", top_k)
        trace_id = get_active_trace_id()

        try:
            cached = None if bypass_cache else query_cache.get(question, strategy, top_k)
            if cached is not None:
                total_latency = (time.perf_counter() - pipeline_start) * 1000
                span.set_attribute("cache.hit", True)
                return QueryResponse(
                    query_log_id=query_log_id,
                    question=question,
                    answer=cached["answer"],
                    sources=[SourceOut(**s) for s in cached["sources"]],
                    strategy=strategy,
                    num_chunks_retrieved=len(cached["sources"]),
                    latency_ms=round(total_latency, 2),
                    embedding_latency_ms=0.0,
                    retrieval_latency_ms=0.0,
                    generation_latency_ms=0.0,
                    cache_hit=True,
                    trace_id=trace_id,
                )

            span.set_attribute("cache.hit", False)
            retriever = get_retriever(strategy)
            chunks, emb_latency, ret_latency = await retriever.retrieve(question, db, top_k)
            span.set_attribute("retrieval.result_count", len(chunks))

            with tracer.start_as_current_span("build_prompt") as prompt_span:
                context = _build_context(chunks)
                user_prompt = USER_PROMPT_TEMPLATE.format(context=context, question=question)
                prompt_span.set_attribute("prompt.context_chunks", len(chunks))

            gen_start = time.perf_counter()
            with tracer.start_as_current_span("llm_generate") as gen_span:
                gen_span.set_attribute("llm.model", settings.llm_model)
                answer, token_usage = await generate(SYSTEM_PROMPT, user_prompt)
                gen_span.set_attribute("llm.prompt_tokens", token_usage.get("prompt_tokens", 0))
                gen_span.set_attribute("llm.completion_tokens", token_usage.get("completion_tokens", 0))
                gen_span.set_attribute("llm.total_tokens", token_usage.get("total_tokens", 0))
            gen_latency = (time.perf_counter() - gen_start) * 1000
            _record_token_metrics(token_usage)

            total_latency = (time.perf_counter() - pipeline_start) * 1000

            with tracer.start_as_current_span("persist_query_log"):
                query_log = QueryLog(
                    id=uuid.UUID(query_log_id),
                    question=question,
                    answer=answer,
                    retrieval_strategy=strategy,
                    retrieved_chunk_ids=[c.chunk_id for c in chunks],
                    num_chunks_retrieved=len(chunks),
                    latency_ms=total_latency,
                    embedding_latency_ms=emb_latency,
                    retrieval_latency_ms=ret_latency,
                    generation_latency_ms=gen_latency,
                    token_usage=token_usage,
                    trace_id=trace_id,
                )
                db.add(query_log)
                await db.flush()

            sources_out = _to_sources(chunks)
            query_cache.set(
                question,
                strategy,
                top_k,
                {
                    "answer": answer,
                    "sources": [s.model_dump() for s in sources_out],
                },
            )

            return QueryResponse(
                query_log_id=query_log_id,
                question=question,
                answer=answer,
                sources=sources_out,
                strategy=strategy,
                num_chunks_retrieved=len(chunks),
                latency_ms=round(total_latency, 2),
                embedding_latency_ms=round(emb_latency, 2),
                retrieval_latency_ms=round(ret_latency, 2),
                generation_latency_ms=round(gen_latency, 2),
                cache_hit=False,
                trace_id=trace_id,
            )

        except Exception as exc:
            record_span_error(span, exc)
            logger.error("rag_pipeline_failed", error_type=type(exc).__name__)
            total_latency = (time.perf_counter() - pipeline_start) * 1000
            await _persist_failed_query_log(
                query_log_id, question, strategy, total_latency, type(exc).__name__, trace_id
            )
            raise


def _sse_event(event: str, payload: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(payload)}\n\n"


async def run_rag_pipeline_stream(
    question: str,
    strategy: str,
    top_k: int,
    db: AsyncSession,
) -> AsyncIterator[str]:
    """Stream retrieval metadata followed by LLM tokens and final latency summary as SSE."""
    settings = get_settings()
    tracer = get_tracer()
    pipeline_start = time.perf_counter()
    query_log_id = str(uuid.uuid4())
    trace_id = None

    with tracer.start_as_current_span("rag_pipeline_stream") as span:
        span.set_attribute("query.log_id", query_log_id)
        span.set_attribute("retrieval.strategy", strategy)
        span.set_attribute("retrieval.top_k", top_k)
        trace_id = get_active_trace_id()

        try:
            retriever = get_retriever(strategy)
            chunks, emb_latency, ret_latency = await retriever.retrieve(question, db, top_k)
            span.set_attribute("retrieval.result_count", len(chunks))

            with tracer.start_as_current_span("build_prompt"):
                context = _build_context(chunks)
                user_prompt = USER_PROMPT_TEMPLATE.format(context=context, question=question)

            sources = [s.model_dump() for s in _to_sources(chunks)]
            yield _sse_event(
                "metadata",
                {
                    "query_log_id": query_log_id,
                    "strategy": strategy,
                    "num_chunks_retrieved": len(chunks),
                    "sources": sources,
                    "embedding_latency_ms": round(emb_latency, 2),
                    "retrieval_latency_ms": round(ret_latency, 2),
                    "trace_id": trace_id,
                },
            )

            gen_start = time.perf_counter()
            ttft_ms: float | None = None
            answer_parts: list[str] = []
            token_usage: dict = {}

            with tracer.start_as_current_span("llm_generate") as gen_span:
                gen_span.set_attribute("llm.model", settings.llm_model)
                gen_span.set_attribute("llm.stream", True)
                async for delta, usage in generate_stream(SYSTEM_PROMPT, user_prompt):
                    if delta:
                        if ttft_ms is None:
                            ttft_ms = (time.perf_counter() - gen_start) * 1000
                        answer_parts.append(delta)
                        yield _sse_event("token", {"text": delta})
                    if usage is not None:
                        token_usage = usage
                gen_span.set_attribute("llm.total_tokens", token_usage.get("total_tokens", 0))

            gen_latency = (time.perf_counter() - gen_start) * 1000
            total_latency = (time.perf_counter() - pipeline_start) * 1000
            answer = "".join(answer_parts)
            _record_token_metrics(token_usage)

            db.add(
                QueryLog(
                    id=uuid.UUID(query_log_id),
                    question=question,
                    answer=answer,
                    retrieval_strategy=strategy,
                    retrieved_chunk_ids=[c.chunk_id for c in chunks],
                    num_chunks_retrieved=len(chunks),
                    latency_ms=total_latency,
                    embedding_latency_ms=emb_latency,
                    retrieval_latency_ms=ret_latency,
                    generation_latency_ms=gen_latency,
                    token_usage=token_usage or None,
                    trace_id=trace_id,
                )
            )
            await db.commit()

            yield _sse_event(
                "done",
                {
                    "query_log_id": query_log_id,
                    "strategy": strategy,
                    "num_chunks_retrieved": len(chunks),
                    "latency_ms": round(total_latency, 2),
                    "embedding_latency_ms": round(emb_latency, 2),
                    "retrieval_latency_ms": round(ret_latency, 2),
                    "generation_latency_ms": round(gen_latency, 2),
                    "ttft_ms": round(ttft_ms, 2) if ttft_ms is not None else None,
                    "token_usage": token_usage or None,
                    "trace_id": trace_id,
                },
            )
        except Exception as exc:
            record_span_error(span, exc)
            logger.error("rag_pipeline_stream_failed", error_type=type(exc).__name__)
            total_latency = (time.perf_counter() - pipeline_start) * 1000
            await _persist_failed_query_log(
                query_log_id, question, strategy, total_latency, type(exc).__name__, trace_id
            )
            status_code = getattr(exc, "status_code", 500)
            code = getattr(exc, "code", "internal_error")
            message = getattr(exc, "message", "An internal error occurred while streaming the response.")
            yield _sse_event(
                "error",
                {
                    "error": {
                        "code": code,
                        "message": message,
                        "status_code": status_code,
                        "trace_id": trace_id,
                    }
                },
            )
