"""Retrieval strategies — vector, hybrid (RRF), cross-encoder reranking, multi-query (RRF)."""

from __future__ import annotations

import asyncio
import threading
import time
from abc import ABC, abstractmethod
from typing import Any

import structlog
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.db.database import get_session_factory
from app.observability.metrics import RAG_RERANKING_LATENCY
from app.observability.tracing import get_tracer, record_span_error
from app.rag.embeddings import (
    embed_text_timed_async,
    embed_texts_async,
    get_ml_semaphore,
)

logger = structlog.get_logger()

_reranker: Any | None = None
_reranker_lock = threading.Lock()


def _get_reranker():
    """Thread-safe lazy fallback loader for the cross-encoder reranker."""
    global _reranker
    if _reranker is None:
        with _reranker_lock:
            if _reranker is None:
                from sentence_transformers import CrossEncoder

                settings = get_settings()
                logger.info("loading_reranker", model=settings.reranker_model)
                _reranker = CrossEncoder(settings.reranker_model)
                logger.info("reranker_loaded", model=settings.reranker_model)
    return _reranker


def preload_reranker_model() -> None:
    """Eagerly load the cross-encoder model during startup if enabled."""
    if get_settings().reranker_enabled:
        _get_reranker()


def is_reranker_model_loaded() -> bool:
    """Report whether the cross-encoder reranker is loaded in memory."""
    return _reranker is not None


class RetrievedChunk:
    """A chunk returned by a retriever with its relevance score."""

    def __init__(
        self,
        chunk_id: str,
        document_id: str,
        document_filename: str,
        content: str,
        chunk_index: int,
        score: float,
    ):
        self.chunk_id = chunk_id
        self.document_id = document_id
        self.document_filename = document_filename
        self.content = content
        self.chunk_index = chunk_index
        self.score = score

    def to_dict(self) -> dict:
        return {
            "chunk_id": self.chunk_id,
            "document_id": self.document_id,
            "document_filename": self.document_filename,
            "content": self.content,
            "chunk_index": self.chunk_index,
            "score": round(self.score, 4),
        }


def reciprocal_rank_fusion(
    ranked_lists: list[list[RetrievedChunk]],
    rrf_k: int = 60,
    weights: list[float] | None = None,
    top_k: int | None = None,
) -> list[RetrievedChunk]:
    """Fuse multiple ranked chunk lists using weighted Reciprocal Rank Fusion."""
    if weights is None:
        weights = [1.0] * len(ranked_lists)
    if len(weights) != len(ranked_lists):
        raise ValueError("weights length must match ranked_lists length")

    fused: dict[str, dict[str, Any]] = {}
    for list_idx, chunk_list in enumerate(ranked_lists):
        weight = weights[list_idx]
        if weight <= 0:
            continue
        for rank, chunk in enumerate(chunk_list):
            if chunk.chunk_id not in fused:
                fused[chunk.chunk_id] = {
                    "chunk": RetrievedChunk(
                        chunk_id=chunk.chunk_id,
                        document_id=chunk.document_id,
                        document_filename=chunk.document_filename,
                        content=chunk.content,
                        chunk_index=chunk.chunk_index,
                        score=0.0,
                    ),
                    "rrf_score": 0.0,
                }
            fused[chunk.chunk_id]["rrf_score"] += weight / (rrf_k + rank + 1)

    ordered = sorted(fused.values(), key=lambda item: item["rrf_score"], reverse=True)
    if top_k is not None:
        ordered = ordered[:top_k]

    results: list[RetrievedChunk] = []
    for item in ordered:
        chunk = item["chunk"]
        chunk.score = float(item["rrf_score"])
        results.append(chunk)
    return results


def _rows_to_chunks(rows) -> list[RetrievedChunk]:
    return [
        RetrievedChunk(
            chunk_id=str(r.id),
            document_id=str(r.document_id),
            document_filename=r.document_filename,
            content=r.content,
            chunk_index=r.chunk_index,
            score=float(r.score) if r.score is not None else 0.0,
        )
        for r in rows
    ]


async def _vector_search_by_embedding(
    query_embedding: list[float],
    db: AsyncSession,
    limit: int,
) -> list[RetrievedChunk]:
    settings = get_settings()
    ef_search = int(settings.hnsw_ef_search)
    bind = getattr(db, "bind", None)
    if bind is not None and getattr(getattr(bind, "dialect", None), "name", "") == "postgresql":
        await db.execute(text(f"SET LOCAL hnsw.ef_search = {ef_search}"))

    result = await db.execute(
        text(
            """
            SELECT tc.id, tc.document_id, tc.content, tc.chunk_index,
                   d.filename AS document_filename,
                   1 - tc.distance AS score
            FROM (
                SELECT c.id, c.document_id, c.content, c.chunk_index,
                       (c.embedding <=> CAST(:embedding AS vector)) AS distance
                FROM chunks c
                ORDER BY c.embedding <=> CAST(:embedding AS vector)
                LIMIT :scan_limit
            ) tc
            JOIN documents d ON d.id = tc.document_id
            WHERE d.status = 'completed'
            ORDER BY tc.distance ASC
            LIMIT :limit
            """
        ),
        {"embedding": str(query_embedding), "scan_limit": limit * 2, "limit": limit},
    )
    return _rows_to_chunks(result.fetchall())


async def _fts_search(query: str, db: AsyncSession, limit: int) -> list[RetrievedChunk]:
    """Full-text keyword search using websearch_to_tsquery for explicit operators and OR semantics for plain natural-language queries."""
    has_operator = any(tok in query for tok in ('"', " OR ", " -"))
    if has_operator:
        sql = text(
            """
            WITH q AS (SELECT websearch_to_tsquery('english', :query) AS tsq)
            SELECT c.id, c.document_id, c.content, c.chunk_index,
                   d.filename AS document_filename,
                   ts_rank_cd(to_tsvector('english', c.content), q.tsq) AS score
            FROM chunks c
            JOIN documents d ON d.id = c.document_id
            CROSS JOIN q
            WHERE d.status = 'completed'
              AND q.tsq IS NOT NULL
              AND to_tsvector('english', c.content) @@ q.tsq
            ORDER BY score DESC
            LIMIT :limit
            """
        )
    else:
        sql = text(
            """
            WITH q AS (SELECT NULLIF(replace(plainto_tsquery('english', :query)::text, ' & ', ' | '), '')::tsquery AS tsq)
            SELECT c.id, c.document_id, c.content, c.chunk_index,
                   d.filename AS document_filename,
                   ts_rank_cd(to_tsvector('english', c.content), q.tsq) AS score
            FROM chunks c
            JOIN documents d ON d.id = c.document_id
            CROSS JOIN q
            WHERE d.status = 'completed'
              AND q.tsq IS NOT NULL
              AND to_tsvector('english', c.content) @@ q.tsq
            ORDER BY score DESC
            LIMIT :limit
            """
        )
    result = await db.execute(sql, {"query": query, "limit": limit})
    return _rows_to_chunks(result.fetchall())


class BaseRetriever(ABC):
    """Abstract base for all retrieval strategies."""

    @abstractmethod
    async def retrieve(
        self, query: str, db: AsyncSession, top_k: int = 5
    ) -> tuple[list[RetrievedChunk], float, float]:
        """Return (chunks, embedding_latency_ms, retrieval_latency_ms)."""
        ...


class VectorRetriever(BaseRetriever):
    """Pure cosine-similarity vector search via pgvector."""

    async def retrieve(self, query: str, db: AsyncSession, top_k: int = 5):
        tracer = get_tracer()
        query_embedding, emb_latency = await embed_text_timed_async(query)

        start = time.perf_counter()
        with tracer.start_as_current_span("retrieve") as span:
            span.set_attribute("retrieval.strategy", "vector-similarity")
            span.set_attribute("retrieval.top_k", top_k)
            try:
                chunks = await _vector_search_by_embedding(query_embedding, db, limit=top_k)
                span.set_attribute("retrieval.result_count", len(chunks))
            except Exception as exc:
                record_span_error(span, exc)
                raise
        ret_latency = (time.perf_counter() - start) * 1000
        return chunks, emb_latency, ret_latency


class HybridRetriever(BaseRetriever):
    """Combines dense vector search with PostgreSQL full-text search via weighted RRF."""

    async def retrieve(self, query: str, db: AsyncSession, top_k: int = 5):
        settings = get_settings()
        tracer = get_tracer()
        query_embedding, emb_latency = await embed_text_timed_async(query)
        candidate_limit = top_k * settings.hybrid_candidate_multiplier

        start = time.perf_counter()
        with tracer.start_as_current_span("retrieve") as span:
            span.set_attribute("retrieval.strategy", "hybrid-search")
            span.set_attribute("retrieval.top_k", top_k)
            span.set_attribute("retrieval.candidate_limit", candidate_limit)
            try:
                vector_chunks = await _vector_search_by_embedding(
                    query_embedding, db, limit=candidate_limit
                )
                keyword_chunks = await _fts_search(query, db, limit=candidate_limit)
                with tracer.start_as_current_span("fuse") as fspan:
                    fspan.set_attribute("fusion.rrf_k", settings.rrf_k)
                    fspan.set_attribute(
                        "fusion.candidate_count",
                        len(vector_chunks) + len(keyword_chunks),
                    )
                    chunks = reciprocal_rank_fusion(
                        [vector_chunks, keyword_chunks],
                        rrf_k=settings.rrf_k,
                        weights=[settings.hybrid_vector_weight, settings.hybrid_fts_weight],
                        top_k=top_k,
                    )
                    fspan.set_attribute("fusion.result_count", len(chunks))
                span.set_attribute("retrieval.result_count", len(chunks))
            except Exception as exc:
                record_span_error(span, exc)
                raise

        ret_latency = (time.perf_counter() - start) * 1000
        return chunks, emb_latency, ret_latency


class RerankingRetriever(BaseRetriever):
    """Vector retrieval -> bounded cross-encoder reranking offloaded from the event loop."""

    @staticmethod
    def _predict_sync(pairs: list[tuple[str, str]]) -> list[float]:
        reranker = _get_reranker()
        scores = reranker.predict(pairs)
        return [float(s) for s in scores]

    async def retrieve(self, query: str, db: AsyncSession, top_k: int = 5):
        settings = get_settings()
        tracer = get_tracer()
        candidate_limit = max(top_k, settings.rerank_candidates)

        query_embedding, emb_latency = await embed_text_timed_async(query)

        ret_start = time.perf_counter()
        with tracer.start_as_current_span("retrieve") as span:
            span.set_attribute("retrieval.strategy", "reranking")
            span.set_attribute("retrieval.top_k", top_k)
            span.set_attribute("retrieval.candidate_limit", candidate_limit)
            try:
                candidates = await _vector_search_by_embedding(
                    query_embedding, db, limit=candidate_limit
                )
                span.set_attribute("retrieval.candidate_count", len(candidates))

                if candidates and settings.reranker_enabled:
                    rerank_start = time.perf_counter()
                    with tracer.start_as_current_span("rerank") as rspan:
                        rspan.set_attribute("rerank.model", settings.reranker_model)
                        rspan.set_attribute("rerank.candidate_count", len(candidates))
                        pairs = [(query, c.content) for c in candidates]
                        async with get_ml_semaphore():
                            scores = await asyncio.to_thread(self._predict_sync, pairs)
                        for chunk, score in zip(candidates, scores):
                            chunk.score = score
                        candidates.sort(key=lambda x: x.score, reverse=True)
                        rspan.set_attribute("rerank.result_count", min(top_k, len(candidates)))
                    RAG_RERANKING_LATENCY.observe(time.perf_counter() - rerank_start)
                elif candidates and not settings.reranker_enabled:
                    span.set_attribute("rerank.skipped", True)

                results = candidates[:top_k]
                span.set_attribute("retrieval.result_count", len(results))
            except Exception as exc:
                record_span_error(span, exc)
                raise

        ret_latency = (time.perf_counter() - ret_start) * 1000
        return results, emb_latency, ret_latency


class MultiQueryRetriever(BaseRetriever):
    """Generate query variants, batch-embed, retrieve variants in parallel, and fuse with RRF."""

    async def retrieve(self, query: str, db: AsyncSession, top_k: int = 5):
        from app.rag.llm import generate
        from app.rag.prompts import MULTI_QUERY_SYSTEM, MULTI_QUERY_USER

        settings = get_settings()
        tracer = get_tracer()
        n_queries = settings.multi_query_variants

        with tracer.start_as_current_span("retrieve") as span:
            span.set_attribute("retrieval.strategy", "multi-query")
            span.set_attribute("retrieval.top_k", top_k)
            span.set_attribute("multi_query.variants", n_queries)

            try:
                # 1. Generate query reformulations (LLM expansion timed separately from DB retrieval).
                sys_prompt = MULTI_QUERY_SYSTEM.format(n=n_queries)
                user_prompt = MULTI_QUERY_USER.format(question=query, n=n_queries)
                alt_text, _ = await generate(
                    sys_prompt,
                    user_prompt,
                    temperature=settings.multi_query_temperature,
                    max_tokens=settings.multi_query_max_tokens,
                )
                alt_queries = [q.strip() for q in alt_text.strip().split("\n") if q.strip()]
                all_queries = [query] + alt_queries[:n_queries]

                # 2. Batch-embed all queries in one forward pass.
                emb_start = time.perf_counter()
                with tracer.start_as_current_span("embed_query") as espan:
                    espan.set_attribute("embedding.model", settings.embedding_model)
                    espan.set_attribute("embedding.batch_size", len(all_queries))
                    embeddings = await embed_texts_async(all_queries)
                emb_latency_ms = (time.perf_counter() - emb_start) * 1000

                # 3. Retrieve each variant in parallel using pooled sessions when a real DB engine is bound.
                ret_start = time.perf_counter()
                use_parallel_sessions = getattr(db, "bind", None) is not None
                if use_parallel_sessions:
                    session_factory = get_session_factory()

                    async def _search_variant(emb: list[float]) -> list[RetrievedChunk]:
                        async with session_factory() as v_db:
                            return await _vector_search_by_embedding(emb, v_db, limit=top_k)

                    ranked_lists = await asyncio.gather(
                        *(_search_variant(emb) for emb in embeddings)
                    )
                else:
                    ranked_lists = [
                        await _vector_search_by_embedding(emb, db, limit=top_k)
                        for emb in embeddings
                    ]

                # 4. Fuse ranked lists with RRF instead of raw score maxing.
                with tracer.start_as_current_span("fuse") as fspan:
                    fspan.set_attribute("fusion.rrf_k", settings.rrf_k)
                    fspan.set_attribute("fusion.lists", len(ranked_lists))
                    fused = reciprocal_rank_fusion(
                        list(ranked_lists),
                        rrf_k=settings.rrf_k,
                        top_k=top_k,
                    )
                    fspan.set_attribute("fusion.result_count", len(fused))

                ret_latency_ms = (time.perf_counter() - ret_start) * 1000
                span.set_attribute("retrieval.result_count", len(fused))
                return fused, emb_latency_ms, ret_latency_ms
            except Exception as exc:
                record_span_error(span, exc)
                raise


def get_retriever(strategy: str) -> BaseRetriever:
    """Factory function to get the appropriate retriever."""
    retrievers = {
        "vector-similarity": VectorRetriever,
        "hybrid-search": HybridRetriever,
        "reranking": RerankingRetriever,
        "multi-query": MultiQueryRetriever,
    }
    retriever_cls = retrievers.get(strategy)
    if not retriever_cls:
        raise ValueError(
            f"Unknown retrieval strategy: {strategy}. Available: {list(retrievers.keys())}"
        )
    return retriever_cls()
