"""API v1 route definitions."""

import time
from pathlib import Path
from uuid import UUID

import structlog
from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import JSONResponse, StreamingResponse
from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.exceptions import NotFoundAppError, PayloadTooLargeError, ValidationAppError
from app.core.rate_limit import limiter
from app.core.security import verify_api_key
from app.db.database import check_db_ready, get_db
from app.evaluation.engine import run_evaluation
from app.models.models import Chunk, Document, EvaluationRun, QueryLog
from app.observability.metrics import (
    ACTIVE_QUERIES,
    EVALUATION_RUNS_TOTAL,
    RAG_EMBEDDING_LATENCY,
    RAG_GENERATION_LATENCY,
    RAG_QUERIES_TOTAL,
    RAG_QUERY_ERRORS_TOTAL,
    RAG_QUERY_LATENCY,
    RAG_RETRIEVAL_LATENCY,
    RAG_RETRIEVED_DOCUMENTS,
)
from app.rag.cache import query_cache
from app.rag.pipeline import run_rag_pipeline, run_rag_pipeline_stream
from app.rag.retriever import get_retriever
from app.schemas.schemas import (
    DashboardStats,
    DocumentListResponse,
    DocumentOut,
    EvalCompareResponse,
    EvalRunDetailOut,
    EvalRunOut,
    EvalRunRequest,
    HealthResponse,
    QueryLogDetailOut,
    QueryLogOut,
    QueryRequest,
    QueryResponse,
    RetrieveResponse,
    SourceOut,
)
from app.services.ingestion import ALLOWED_EXTENSIONS, ingest_document

logger = structlog.get_logger()
router = APIRouter(prefix="/api/v1")


def _status_class(status_code: int) -> str:
    return f"{status_code // 100}xx"


# ── Health ──────────────────────────────────────────────────────
@router.get("/health", response_model=HealthResponse)
async def health_check():
    """Detailed health check — returns 503 if the database is unreachable."""
    settings = get_settings()
    db_status = "healthy"
    try:
        await check_db_ready()
    except Exception:
        db_status = "unhealthy"

    llm_configured = bool(
        settings.groq_api_key and settings.groq_api_key not in {"", "your-groq-api-key-here"}
    )
    payload = HealthResponse(
        status="healthy" if db_status == "healthy" else "unhealthy",
        database=db_status,
        llm="configured" if llm_configured else "not_configured",
        llm_model=settings.llm_model,
        embedding_model=settings.embedding_model,
        reranker_model=settings.reranker_model,
        reranker_enabled=settings.reranker_enabled,
    )
    status_code = 200 if db_status == "healthy" else 503
    return JSONResponse(status_code=status_code, content=payload.model_dump())


# ── Dashboard ───────────────────────────────────────────────────
@router.get("/dashboard", response_model=DashboardStats, dependencies=[Depends(verify_api_key)])
async def get_dashboard(db: AsyncSession = Depends(get_db)):
    """Dashboard stats computed via aggregate SQL queries."""
    total_docs = (await db.execute(select(func.count()).select_from(Document))).scalar() or 0
    total_chunks = (await db.execute(select(func.count()).select_from(Chunk))).scalar() or 0
    total_queries = (await db.execute(select(func.count()).select_from(QueryLog))).scalar() or 0
    total_evals = (await db.execute(select(func.count()).select_from(EvaluationRun))).scalar() or 0

    avg_lat = (await db.execute(select(func.avg(QueryLog.latency_ms)))).scalar() or 0.0
    error_count = (
        await db.execute(
            select(func.count()).select_from(QueryLog).where(QueryLog.error.isnot(None))
        )
    ).scalar() or 0
    error_rate = error_count / total_queries if total_queries > 0 else 0.0

    p95_val = (
        await db.execute(
            select(func.percentile_cont(0.95).within_group(QueryLog.latency_ms)).where(
                QueryLog.error.is_(None)
            )
        )
    ).scalar()
    p95 = float(p95_val) if p95_val is not None else 0.0

    latest_eval = (
        await db.execute(select(EvaluationRun).order_by(desc(EvaluationRun.created_at)).limit(1))
    ).scalar_one_or_none()

    recent_queries = (
        (await db.execute(select(QueryLog).order_by(desc(QueryLog.created_at)).limit(5)))
        .scalars()
        .all()
    )
    recent_evals = (
        (await db.execute(select(EvaluationRun).order_by(desc(EvaluationRun.created_at)).limit(5)))
        .scalars()
        .all()
    )

    return DashboardStats(
        total_documents=total_docs,
        total_chunks=total_chunks,
        total_queries=total_queries,
        total_eval_runs=total_evals,
        avg_latency_ms=round(float(avg_lat), 2),
        p95_latency_ms=round(p95, 2),
        error_rate=round(error_rate, 4),
        latest_eval=EvalRunOut.model_validate(latest_eval) if latest_eval else None,
        recent_queries=[QueryLogOut.model_validate(q) for q in recent_queries],
        recent_evals=[EvalRunOut.model_validate(e) for e in recent_evals],
    )


# ── Documents ───────────────────────────────────────────────────
@router.get("/documents", response_model=DocumentListResponse, dependencies=[Depends(verify_api_key)])
async def list_documents(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0, le=100_000),
    db: AsyncSession = Depends(get_db),
):
    total = (await db.execute(select(func.count()).select_from(Document))).scalar() or 0
    result = await db.execute(
        select(Document).order_by(desc(Document.created_at)).limit(limit).offset(offset)
    )
    docs = result.scalars().all()
    return DocumentListResponse(
        documents=[DocumentOut.model_validate(d) for d in docs],
        total=total,
    )


@router.get("/documents/{doc_id}", response_model=DocumentOut, dependencies=[Depends(verify_api_key)])
async def get_document(doc_id: UUID, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Document).where(Document.id == doc_id))
    doc = result.scalar_one_or_none()
    if not doc:
        raise NotFoundAppError("Document not found.")
    return DocumentOut.model_validate(doc)


@router.post(
    "/documents/ingest",
    response_model=DocumentOut,
    status_code=201,
    dependencies=[Depends(verify_api_key)],
)
@limiter.limit(lambda: get_settings().rate_limit_ingest)
async def ingest(
    request: Request,
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
):
    """Upload and ingest a document (PDF, TXT, DOCX)."""
    settings = get_settings()
    if not file.filename:
        raise ValidationAppError("No filename provided.")

    clean_filename = Path(file.filename).name.strip()
    if not clean_filename or clean_filename.startswith("."):
        raise ValidationAppError("Invalid filename provided.")

    ext = clean_filename.rsplit(".", 1)[-1].lower() if "." in clean_filename else ""
    if ext not in ALLOWED_EXTENSIONS:
        raise ValidationAppError(f"Unsupported file type: {ext}. Allowed: {sorted(ALLOWED_EXTENSIONS)}")

    max_size = settings.max_upload_size_mb * 1024 * 1024
    content = await file.read(max_size + 1)
    if len(content) > max_size:
        raise PayloadTooLargeError(f"File too large. Max: {settings.max_upload_size_mb}MB.")

    doc = await ingest_document(clean_filename, content, file.content_type or "", db)
    return DocumentOut.model_validate(doc)


@router.delete("/documents/{doc_id}", status_code=204, dependencies=[Depends(verify_api_key)])
async def delete_document(doc_id: UUID, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Document).where(Document.id == doc_id))
    doc = result.scalar_one_or_none()
    if not doc:
        raise NotFoundAppError("Document not found.")
    await db.delete(doc)
    query_cache.invalidate_all()


# ── Query ───────────────────────────────────────────────────────
@router.post("/query", response_model=QueryResponse, dependencies=[Depends(verify_api_key)])
@limiter.limit(lambda: get_settings().rate_limit_query)
async def query(
    request: Request,
    req: QueryRequest,
    db: AsyncSession = Depends(get_db),
):
    """Execute a RAG query."""
    settings = get_settings()
    if len(req.question) > settings.max_query_length:
        raise ValidationAppError(f"question exceeds max length of {settings.max_query_length}.")
    if req.top_k > settings.max_top_k:
        raise ValidationAppError(f"top_k exceeds configured maximum of {settings.max_top_k}.")

    strategy = req.strategy.value
    request.state.rag_strategy = strategy
    ACTIVE_QUERIES.inc()
    start = time.perf_counter()
    try:
        RAG_QUERIES_TOTAL.labels(strategy=strategy).inc()
        bypass_cache = request.headers.get("X-Bypass-Cache", "").lower() == "true"
        result = await run_rag_pipeline(
            req.question,
            strategy,
            req.top_k,
            db,
            bypass_cache=bypass_cache,
        )

        RAG_QUERY_LATENCY.labels(strategy=strategy).observe(time.perf_counter() - start)
        RAG_RETRIEVAL_LATENCY.labels(strategy=strategy).observe(result.retrieval_latency_ms / 1000)
        RAG_EMBEDDING_LATENCY.observe(result.embedding_latency_ms / 1000)
        RAG_GENERATION_LATENCY.observe(result.generation_latency_ms / 1000)
        RAG_RETRIEVED_DOCUMENTS.labels(strategy=strategy).observe(len(result.sources))

        return result
    except Exception as exc:
        status_code = getattr(exc, "status_code", 500)
        RAG_QUERY_ERRORS_TOTAL.labels(
            strategy=strategy,
            status_class=_status_class(status_code),
        ).inc()
        logger.error("query_failed", strategy=strategy, error_type=type(exc).__name__)
        raise
    finally:
        ACTIVE_QUERIES.dec()


@router.post("/query/stream", dependencies=[Depends(verify_api_key)])
@limiter.limit(lambda: get_settings().rate_limit_query)
async def query_stream(
    request: Request,
    req: QueryRequest,
    db: AsyncSession = Depends(get_db),
):
    """Execute a streaming RAG query returning SSE events (metadata, token, done, error)."""
    settings = get_settings()
    if len(req.question) > settings.max_query_length:
        raise ValidationAppError(f"question exceeds max length of {settings.max_query_length}.")
    if req.top_k > settings.max_top_k:
        raise ValidationAppError(f"top_k exceeds configured maximum of {settings.max_top_k}.")

    strategy = req.strategy.value
    request.state.rag_strategy = strategy
    RAG_QUERIES_TOTAL.labels(strategy=strategy).inc()

    async def event_generator():
        ACTIVE_QUERIES.inc()
        try:
            async for chunk in run_rag_pipeline_stream(req.question, strategy, req.top_k, db):
                yield chunk
        finally:
            ACTIVE_QUERIES.dec()

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/retrieve", response_model=RetrieveResponse, dependencies=[Depends(verify_api_key)])
@limiter.limit(lambda: get_settings().rate_limit_query)
async def retrieve_only(
    request: Request,
    req: QueryRequest,
    db: AsyncSession = Depends(get_db),
):
    """Execute retrieval only (no LLM generation) for retrieval benchmarking."""
    from app.observability.tracing import get_active_trace_id

    settings = get_settings()
    if len(req.question) > settings.max_query_length:
        raise ValidationAppError(f"question exceeds max length of {settings.max_query_length}.")
    if req.top_k > settings.max_top_k:
        raise ValidationAppError(f"top_k exceeds configured maximum of {settings.max_top_k}.")

    strategy = req.strategy.value
    request.state.rag_strategy = strategy
    start = time.perf_counter()
    retriever = get_retriever(strategy)
    chunks, emb_lat, ret_lat = await retriever.retrieve(req.question, db, req.top_k)
    total_ms = (time.perf_counter() - start) * 1000

    RAG_RETRIEVAL_LATENCY.labels(strategy=strategy).observe(ret_lat / 1000)
    RAG_EMBEDDING_LATENCY.observe(emb_lat / 1000)
    RAG_RETRIEVED_DOCUMENTS.labels(strategy=strategy).observe(len(chunks))

    return RetrieveResponse(
        question=req.question,
        sources=[
            SourceOut(
                chunk_id=c.chunk_id,
                document_id=c.document_id,
                document_filename=c.document_filename,
                content=c.content,
                chunk_index=c.chunk_index,
                score=c.score,
            )
            for c in chunks
        ],
        strategy=strategy,
        num_chunks_retrieved=len(chunks),
        latency_ms=round(total_ms, 2),
        embedding_latency_ms=round(emb_lat, 2),
        retrieval_latency_ms=round(ret_lat, 2),
        trace_id=get_active_trace_id(),
    )


# ── Query Logs ──────────────────────────────────────────────────
@router.get("/queries", response_model=list[QueryLogOut], dependencies=[Depends(verify_api_key)])
async def list_queries(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0, le=100_000),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(QueryLog).order_by(desc(QueryLog.created_at)).limit(limit).offset(offset)
    )
    return [QueryLogOut.model_validate(q) for q in result.scalars().all()]


@router.get("/queries/{query_id}", response_model=QueryLogDetailOut, dependencies=[Depends(verify_api_key)])
async def get_query(query_id: UUID, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(QueryLog).where(QueryLog.id == query_id))
    q = result.scalar_one_or_none()
    if not q:
        raise NotFoundAppError("Query log not found.")
    return QueryLogDetailOut.model_validate(q)


# ── Evaluations ─────────────────────────────────────────────────
@router.get("/evaluations", response_model=list[EvalRunOut], dependencies=[Depends(verify_api_key)])
async def list_evaluations(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0, le=100_000),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(EvaluationRun).order_by(desc(EvaluationRun.created_at)).limit(limit).offset(offset)
    )
    return [EvalRunOut.model_validate(e) for e in result.scalars().all()]


@router.get("/evaluations/{eval_id}", response_model=EvalRunDetailOut, dependencies=[Depends(verify_api_key)])
async def get_evaluation(eval_id: UUID, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(EvaluationRun).where(EvaluationRun.id == eval_id))
    e = result.scalar_one_or_none()
    if not e:
        raise NotFoundAppError("Evaluation run not found.")
    return EvalRunDetailOut.model_validate(e)


@router.post(
    "/evaluations/run",
    response_model=EvalRunOut,
    status_code=201,
    dependencies=[Depends(verify_api_key)],
)
@limiter.limit(lambda: get_settings().rate_limit_eval)
async def run_eval(
    request: Request,
    req: EvalRunRequest,
    db: AsyncSession = Depends(get_db),
):
    """Execute an evaluation run against a dataset."""
    strategy = req.strategy.value
    request.state.rag_strategy = strategy
    try:
        EVALUATION_RUNS_TOTAL.labels(strategy=strategy).inc()
        eval_run = await run_evaluation(strategy, req.dataset_name, req.top_k, db)
        return EvalRunOut.model_validate(eval_run)
    except FileNotFoundError as exc:
        raise NotFoundAppError(str(exc)) from exc
    except ValueError as exc:
        raise ValidationAppError(str(exc)) from exc


@router.get(
    "/evaluations/compare/{run_a_id}/{run_b_id}",
    response_model=EvalCompareResponse,
    dependencies=[Depends(verify_api_key)],
)
async def compare_evaluations(
    run_a_id: UUID, run_b_id: UUID, db: AsyncSession = Depends(get_db)
):
    """Compare two evaluation runs."""
    result_a = await db.execute(select(EvaluationRun).where(EvaluationRun.id == run_a_id))
    result_b = await db.execute(select(EvaluationRun).where(EvaluationRun.id == run_b_id))
    run_a = result_a.scalar_one_or_none()
    run_b = result_b.scalar_one_or_none()

    if not run_a or not run_b:
        raise NotFoundAppError("One or both evaluation runs not found.")

    a = EvalRunOut.model_validate(run_a)
    b = EvalRunOut.model_validate(run_b)

    deltas = {
        "hit_at_1": round(b.hit_at_1 - a.hit_at_1, 4),
        "hit_at_3": round(b.hit_at_3 - a.hit_at_3, 4),
        "hit_at_5": round(b.hit_at_5 - a.hit_at_5, 4),
        "mrr": round(b.mrr - a.mrr, 4),
        "avg_latency_ms": round(b.avg_latency_ms - a.avg_latency_ms, 2),
        "p95_latency_ms": round(b.p95_latency_ms - a.p95_latency_ms, 2),
    }

    return EvalCompareResponse(run_a=a, run_b=b, deltas=deltas)
