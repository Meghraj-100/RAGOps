"""Local embedding service using sentence-transformers offloaded to a bounded threadpool."""

import asyncio
import threading
import time
from typing import Any

import structlog

from app.core.config import get_settings
from app.observability.tracing import get_tracer

logger = structlog.get_logger()

_model: Any | None = None
_model_lock = threading.Lock()
_ml_semaphore: asyncio.Semaphore | None = None
_ml_semaphore_loop: asyncio.AbstractEventLoop | None = None


def get_ml_semaphore() -> asyncio.Semaphore:
    """Return a per-event-loop bounded semaphore for CPU-bound ML & parser work."""
    global _ml_semaphore, _ml_semaphore_loop
    loop = asyncio.get_running_loop()
    if _ml_semaphore is None or _ml_semaphore_loop is not loop:
        _ml_semaphore = asyncio.Semaphore(get_settings().ml_concurrency_limit)
        _ml_semaphore_loop = loop
    return _ml_semaphore


def _get_model():
    """Thread-safe lazy fallback loader for the embedding model."""
    global _model
    if _model is None:
        with _model_lock:
            if _model is None:
                from sentence_transformers import SentenceTransformer

                settings = get_settings()
                logger.info("loading_embedding_model", model=settings.embedding_model)
                _model = SentenceTransformer(settings.embedding_model)
                logger.info("embedding_model_loaded", model=settings.embedding_model)
    return _model


def preload_embedding_model() -> None:
    """Eagerly load the embedding model during application startup."""
    _get_model()


def is_embedding_model_loaded() -> bool:
    """Report whether the embedding model is loaded in memory."""
    return _model is not None


def embed_text(text: str) -> list[float]:
    """Generate L2-normalized embedding for a single text string (sync)."""
    model = _get_model()
    embedding = model.encode(text, normalize_embeddings=True)
    return embedding.tolist()


def embed_texts(texts: list[str]) -> list[list[float]]:
    """Generate L2-normalized embeddings for a batch of texts (sync)."""
    if not texts:
        return []
    settings = get_settings()
    model = _get_model()
    embeddings = model.encode(
        texts,
        normalize_embeddings=True,
        batch_size=settings.embedding_batch_size,
    )
    return embeddings.tolist()


async def embed_text_async(text: str) -> list[float]:
    """Offload single-text embedding via asyncio.to_thread behind a bounded semaphore."""
    # We keep asyncpg/AsyncOpenAI for non-blocking I/O and offload CPU-bound ML work to a bounded threadpool so the event loop stays responsive.
    async with get_ml_semaphore():
        return await asyncio.to_thread(embed_text, text)


async def embed_texts_async(texts: list[str]) -> list[list[float]]:
    """Offload batch text embedding via asyncio.to_thread behind a bounded semaphore."""
    async with get_ml_semaphore():
        return await asyncio.to_thread(embed_texts, texts)


async def embed_text_timed_async(text: str) -> tuple[list[float], float]:
    """Generate embedding off the event loop and return (embedding, latency_ms)."""
    settings = get_settings()
    tracer = get_tracer()
    start = time.perf_counter()
    with tracer.start_as_current_span("embed_query") as span:
        span.set_attribute("embedding.model", settings.embedding_model)
        span.set_attribute("embedding.dimensions", settings.embedding_dimensions)
        emb = await embed_text_async(text)
    latency_ms = (time.perf_counter() - start) * 1000
    return emb, latency_ms


def embed_text_timed(text: str) -> tuple[list[float], float]:
    """Synchronous timed helper kept for sync callers/tests."""
    settings = get_settings()
    tracer = get_tracer()
    start = time.perf_counter()
    with tracer.start_as_current_span("embed_query") as span:
        span.set_attribute("embedding.model", settings.embedding_model)
        emb = embed_text(text)
    latency_ms = (time.perf_counter() - start) * 1000
    return emb, latency_ms
