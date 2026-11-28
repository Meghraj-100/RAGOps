"""Prometheus metrics for the RAG platform with config-driven buckets and low cardinality."""

from prometheus_client import Counter, Gauge, Histogram

from app.core.config import get_settings

# Use prometheus_client directly with config-driven histogram buckets so /metrics exposes low-cardinality RAG and HTTP metrics without OTel metric-bridge duplication.
_settings = get_settings()

# ── Counters ────────────────────────────────────────────────────
HTTP_REQUESTS_TOTAL = Counter(
    "rag_http_requests_total",
    "Total HTTP requests by route, method, status class, and strategy",
    ["route", "method", "status_class", "strategy"],
)

HTTP_REQUEST_ERRORS_TOTAL = Counter(
    "rag_http_request_errors_total",
    "Total failed HTTP requests by route, method, status class, and strategy",
    ["route", "method", "status_class", "strategy"],
)

RAG_QUERIES_TOTAL = Counter(
    "rag_queries_total",
    "Total number of RAG queries",
    ["strategy"],
)

RAG_QUERY_ERRORS_TOTAL = Counter(
    "rag_query_errors_total",
    "Total number of failed RAG queries",
    ["strategy", "status_class"],
)

DOCUMENTS_INGESTED = Counter(
    "documents_ingested_total",
    "Total number of documents successfully ingested",
)

EVALUATION_RUNS_TOTAL = Counter(
    "evaluation_runs_total",
    "Total number of evaluation runs",
    ["strategy"],
)

LLM_TOKENS_TOTAL = Counter(
    "rag_llm_tokens_total",
    "Total LLM tokens consumed by token type",
    ["token_type"],
)

QUERY_CACHE_EVENTS_TOTAL = Counter(
    "rag_query_cache_events_total",
    "Query cache hit/miss events",
    ["outcome"],
)

# ── Histograms ──────────────────────────────────────────────────
RAG_QUERY_LATENCY = Histogram(
    "rag_query_latency_seconds",
    "End-to-end RAG query latency",
    ["strategy"],
    buckets=_settings.query_latency_buckets,
)

RAG_RETRIEVAL_LATENCY = Histogram(
    "rag_retrieval_latency_seconds",
    "Retrieval stage latency",
    ["strategy"],
    buckets=_settings.retrieval_latency_buckets,
)

RAG_EMBEDDING_LATENCY = Histogram(
    "rag_embedding_latency_seconds",
    "Embedding generation latency",
    buckets=_settings.embedding_latency_buckets,
)

RAG_GENERATION_LATENCY = Histogram(
    "rag_generation_latency_seconds",
    "LLM generation latency",
    buckets=_settings.generation_latency_buckets,
)

RAG_RERANKING_LATENCY = Histogram(
    "rag_reranking_latency_seconds",
    "Reranking stage latency",
    buckets=_settings.reranking_latency_buckets,
)

EVALUATION_DURATION = Histogram(
    "evaluation_duration_seconds",
    "Time taken to run a full evaluation",
    ["strategy"],
    buckets=[1.0, 5.0, 15.0, 30.0, 60.0, 120.0, 300.0],
)

RAG_RETRIEVED_DOCUMENTS = Histogram(
    "rag_retrieved_documents_count",
    "Number of chunks retrieved per query",
    ["strategy"],
    buckets=_settings.retrieved_docs_buckets,
)

# ── Gauges ──────────────────────────────────────────────────────
ACTIVE_QUERIES = Gauge(
    "rag_active_queries",
    "Number of currently active RAG queries",
)
