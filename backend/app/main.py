"""FastAPI application — main entry point with lifespan, security, logging, and error handling."""

import asyncio
import uuid
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from prometheus_client import make_asgi_app
from slowapi.errors import RateLimitExceeded
from sqlalchemy import text

from app.api.routes import router
from app.core.config import get_settings
from app.core.exceptions import AppError
from app.core.logging import configure_logging, request_id_var
from app.core.rate_limit import limiter
from app.db.database import Base, check_db_ready, close_engine, get_engine
from app.observability.metrics import HTTP_REQUESTS_TOTAL, HTTP_REQUEST_ERRORS_TOTAL
from app.observability.tracing import get_active_trace_id, setup_tracing, shutdown_tracing
from app.rag.embeddings import is_embedding_model_loaded, preload_embedding_model
from app.rag.retriever import is_reranker_model_loaded, preload_reranker_model
from app.schemas.schemas import ErrorDetail, ErrorResponse, LivenessResponse, ReadinessResponse

logger = structlog.get_logger()


def __getattr__(name: str):
    if name == "engine":
        return get_engine()
    raise AttributeError(f"module '{__name__}' has no attribute '{name}'")


def _error_payload(
    code: str,
    message: str,
    request: Request | None = None,
) -> dict:
    req_id = getattr(request.state, "request_id", None) if request is not None else request_id_var.get()
    return ErrorResponse(
        error=ErrorDetail(
            code=code,
            message=message,
            request_id=req_id,
            trace_id=get_active_trace_id(),
        )
    ).model_dump()


@asynccontextmanager
async def lifespan(app_instance: FastAPI):
    """Startup / shutdown lifecycle: validate config, init DB, preload models, configure OTel."""
    settings = get_settings()
    configure_logging(settings.log_level, settings.log_format)

    settings.validate_required_config()
    settings.validate_production_security()

    logger.info(
        "starting_application",
        service=settings.otel_service_name,
        env=settings.environment,
        llm_model=settings.llm_model,
    )

    eng = get_engine()
    setup_tracing(app=app_instance, engine=eng)

    async with eng.begin() as conn:
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        await conn.run_sync(Base.metadata.create_all)
    logger.info("database_initialized")

    if settings.preload_models:
        await asyncio.to_thread(preload_embedding_model)
        await asyncio.to_thread(preload_reranker_model)
        logger.info(
            "models_preloaded",
            embedding_model=settings.embedding_model,
            reranker_enabled=settings.reranker_enabled,
        )

    yield

    shutdown_tracing()
    await close_engine()
    logger.info("application_shutdown")


settings = get_settings()

app = FastAPI(
    title="RAGOps — Evaluation & Observability Platform",
    description="A general-purpose RAG platform with evaluation, query logging, and observability.",
    version="1.0.0",
    lifespan=lifespan,
    docs_url="/docs",
    openapi_url="/openapi.json",
)
app.state.limiter = limiter


@app.exception_handler(AppError)
async def app_error_handler(request: Request, exc: AppError):
    return JSONResponse(
        status_code=exc.status_code,
        content=_error_payload(exc.code, exc.message, request),
    )


@app.exception_handler(RequestValidationError)
async def validation_error_handler(request: Request, exc: RequestValidationError):
    first_err = exc.errors()[0] if exc.errors() else {}
    loc = ".".join(str(part) for part in first_err.get("loc", []))
    msg = first_err.get("msg", "Request validation failed.")
    detail_msg = f"{loc}: {msg}" if loc else msg
    return JSONResponse(
        status_code=422,
        content=_error_payload("validation_error", detail_msg, request),
    )


@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException):
    code = "unauthorized" if exc.status_code == 401 else f"http_{exc.status_code}"
    message = exc.detail if isinstance(exc.detail, str) else "Request error."
    return JSONResponse(
        status_code=exc.status_code,
        content=_error_payload(code, message, request),
        headers=exc.headers,
    )


@app.exception_handler(RateLimitExceeded)
async def rate_limit_handler(request: Request, _exc: RateLimitExceeded):
    return JSONResponse(
        status_code=429,
        content=_error_payload("rate_limit_exceeded", "Rate limit exceeded. Please retry later.", request),
    )


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    logger.error("unhandled_exception", error_type=type(exc).__name__)
    return JSONResponse(
        status_code=500,
        content=_error_payload("internal_error", "An internal server error occurred.", request),
    )


@app.middleware("http")
async def request_context_and_metrics_middleware(request: Request, call_next):
    """Attach request_id, defensive security headers, and low-cardinality HTTP metrics."""
    req_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
    request.state.request_id = req_id
    token = request_id_var.set(req_id)
    try:
        response = await call_next(request)
    except Exception:
        route_obj = request.scope.get("route")
        route_path = getattr(route_obj, "path", request.url.path)
        strategy = getattr(request.state, "rag_strategy", "none")
        HTTP_REQUESTS_TOTAL.labels(
            route=route_path,
            method=request.method,
            status_class="5xx",
            strategy=strategy,
        ).inc()
        HTTP_REQUEST_ERRORS_TOTAL.labels(
            route=route_path,
            method=request.method,
            status_class="5xx",
            strategy=strategy,
        ).inc()
        request_id_var.reset(token)
        raise

    route_obj = request.scope.get("route")
    route_path = getattr(route_obj, "path", request.url.path)
    if route_path not in {"/metrics", "/health"}:
        status_class = f"{response.status_code // 100}xx"
        strategy = getattr(request.state, "rag_strategy", "none")
        HTTP_REQUESTS_TOTAL.labels(
            route=route_path,
            method=request.method,
            status_class=status_class,
            strategy=strategy,
        ).inc()
        if response.status_code >= 400:
            HTTP_REQUEST_ERRORS_TOTAL.labels(
                route=route_path,
                method=request.method,
                status_class=status_class,
                strategy=strategy,
            ).inc()

    response.headers["X-Request-ID"] = req_id
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    request_id_var.reset(token)
    return response


app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-API-Key", "X-Request-ID"],
)

if settings.prometheus_enabled:
    app.mount("/metrics", make_asgi_app())

app.include_router(router)


@app.get("/", tags=["meta"])
async def root():
    return {"message": "RAGOps — Evaluation & Observability Platform", "docs": "/docs"}


@app.get("/health", response_model=LivenessResponse, tags=["probes"])
async def liveness():
    """Liveness probe — confirms the event loop is responsive without external I/O."""
    return LivenessResponse(status="ok")


@app.get("/ready", response_model=ReadinessResponse, tags=["probes"])
async def readiness():
    """Readiness probe — verifies PostgreSQL connectivity and required model load state."""
    current = get_settings()
    db_status = "ready"
    try:
        await check_db_ready()
    except Exception:
        db_status = "unavailable"

    emb_loaded = is_embedding_model_loaded()
    reranker_loaded = is_reranker_model_loaded() if current.reranker_enabled else True
    models_ready = (not current.preload_models) or (emb_loaded and reranker_loaded)

    is_ready = db_status == "ready" and models_ready
    payload = ReadinessResponse(
        status="ready" if is_ready else "not_ready",
        database=db_status,
        embedding_model_loaded=emb_loaded,
        reranker_model_loaded=reranker_loaded,
    )
    return JSONResponse(status_code=200 if is_ready else 503, content=payload.model_dump())
