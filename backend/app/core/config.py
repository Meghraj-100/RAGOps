"""Central typed configuration powered by pydantic-settings."""

from functools import lru_cache
from pathlib import Path
from dotenv import load_dotenv
from pydantic import Field, field_validator
from pydantic_settings import BaseSettings

ROOT_DIR = Path(__file__).resolve().parent.parent.parent.parent
ENV_FILE = ROOT_DIR / ".env"

if ENV_FILE.exists():
    load_dotenv(ENV_FILE)
else:
    load_dotenv()


class Settings(BaseSettings):
    """Central application configuration. Every tunable value comes from env vars."""

    # Database & Pooling
    database_url: str = "postgresql+asyncpg://raguser:ragpass@localhost:5432/ragdb"
    database_url_sync: str = "postgresql://raguser:ragpass@localhost:5432/ragdb"
    db_pool_size: int = Field(default=5, ge=1, le=100)
    db_max_overflow: int = Field(default=10, ge=0, le=100)
    db_pool_timeout: int = Field(default=30, ge=1, le=300)
    db_pool_recycle: int = Field(default=1800, ge=60, le=86400)
    db_pool_pre_ping: bool = True

    @field_validator("database_url", mode="before")
    @classmethod
    def clean_database_url(cls, v: str) -> str:
        if isinstance(v, str):
            v = v.strip().strip("'\"")
            if v.startswith("postgres://"):
                v = "postgresql+asyncpg://" + v[len("postgres://"):]
            elif v.startswith("postgresql://") and not v.startswith("postgresql+"):
                v = "postgresql+asyncpg://" + v[len("postgresql://"):]
        return v

    @field_validator("database_url_sync", mode="before")
    @classmethod
    def clean_database_url_sync(cls, v: str) -> str:
        if isinstance(v, str):
            v = v.strip().strip("'\"")
            if v.startswith("postgres://"):
                v = "postgresql://" + v[len("postgres://"):]
            elif v.startswith("postgresql+asyncpg://"):
                v = "postgresql://" + v[len("postgresql+asyncpg://"):]
        return v

    # LLM — Groq OpenAI-compatible API
    groq_api_key: str = ""
    llm_model: str = "qwen/qwen3.8-27b"
    llm_base_url: str = "https://api.groq.com/openai/v1"
    llm_temperature: float = Field(default=0.1, ge=0.0, le=2.0)
    llm_max_tokens: int = Field(default=1024, ge=1, le=16384)
    llm_timeout_seconds: float = Field(default=30.0, gt=0.0, le=300.0)
    llm_max_retries: int = Field(default=2, ge=0, le=6)
    llm_retry_base_delay_seconds: float = Field(default=0.5, gt=0.0, le=30.0)
    llm_retry_max_delay_seconds: float = Field(default=4.0, gt=0.0, le=60.0)

    # Embeddings & Reranker (local CPU/GPU models)
    embedding_model: str = "all-MiniLM-L6-v2"
    embedding_dimensions: int = Field(default=384, ge=1, le=4096)
    embedding_batch_size: int = Field(default=32, ge=1, le=512)
    reranker_model: str = "cross-encoder/ms-marco-MiniLM-L-6-v2"
    reranker_enabled: bool = True
    rerank_candidates: int = Field(default=20, ge=1, le=200)
    ml_concurrency_limit: int = Field(default=2, ge=1, le=32)
    preload_models: bool = True

    # RAG & Retrieval
    chunk_size: int = 512
    chunk_overlap: int = 50
    top_k: int = Field(default=5, ge=1, le=50)
    max_top_k: int = Field(default=20, ge=1, le=100)
    max_query_length: int = Field(default=2000, ge=1, le=20000)
    hybrid_candidate_multiplier: int = Field(default=4, ge=1, le=20)
    rrf_k: int = Field(default=60, ge=1, le=1000)
    hybrid_vector_weight: float = Field(default=1.0, ge=0.0, le=10.0)
    hybrid_fts_weight: float = Field(default=1.0, ge=0.0, le=10.0)
    multi_query_variants: int = Field(default=3, ge=1, le=10)
    multi_query_temperature: float = Field(default=0.7, ge=0.0, le=2.0)
    multi_query_max_tokens: int = Field(default=256, ge=16, le=2048)

    # pgvector HNSW index parameters
    vector_index_m: int = Field(default=16, ge=4, le=128)
    vector_index_ef_construction: int = Field(default=64, ge=8, le=512)
    hnsw_ef_search: int = Field(default=40, ge=1, le=1000)

    # Ingestion & Upload Safety
    max_upload_size_mb: int = Field(default=50, ge=1, le=500)
    max_extracted_chars: int = Field(default=5_000_000, ge=1000, le=50_000_000)
    max_chunks_per_doc: int = Field(default=5000, ge=1, le=100_000)
    max_docx_uncompressed_mb: int = Field(default=100, ge=1, le=500)
    max_docx_entries: int = Field(default=1000, ge=1, le=50_000)

    # Environment, Auth, CORS & Rate Limiting
    environment: str = "development"
    api_key: str = ""
    cors_origins: str = "http://localhost:3000,http://localhost:3002"
    rate_limit_enabled: bool = True
    rate_limit_default: str = "60/minute"
    rate_limit_query: str = "30/minute"
    rate_limit_ingest: str = "10/minute"
    rate_limit_eval: str = "10/minute"

    # Query Cache (Phase 2)
    query_cache_enabled: bool = True
    query_cache_max_size: int = Field(default=256, ge=1, le=10000)
    query_cache_ttl_seconds: int = Field(default=300, ge=1, le=86400)

    # Observability & Logging
    otel_enabled: bool = True
    otel_exporter_otlp_endpoint: str = "http://otel-collector:4317"
    otel_exporter_otlp_headers: str = ""
    otel_service_name: str = "rag-platform"
    otel_sample_ratio: float = Field(default=1.0, ge=0.0, le=1.0)
    prometheus_enabled: bool = True
    log_level: str = "INFO"
    log_format: str = "json"
    query_latency_buckets: list[float] = [0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0, 30.0]
    retrieval_latency_buckets: list[float] = [0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5]
    embedding_latency_buckets: list[float] = [0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0]
    generation_latency_buckets: list[float] = [0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0, 30.0]
    reranking_latency_buckets: list[float] = [0.01, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5]
    retrieved_docs_buckets: list[float] = [1, 3, 5, 10, 20, 50]

    # Evaluation
    eval_regression_threshold: float = Field(default=0.02, ge=0.0, le=1.0)

    model_config = {
        "env_file": [str(ENV_FILE), ".env"],
        "env_file_encoding": "utf-8",
        "extra": "ignore",
    }

    @field_validator("chunk_size")
    @classmethod
    def validate_chunk_size(cls, v: int) -> int:
        if v <= 0:
            raise ValueError("chunk_size must be positive")
        return v

    @field_validator("chunk_overlap")
    @classmethod
    def validate_chunk_overlap(cls, v: int, info) -> int:
        if v < 0:
            raise ValueError("chunk_overlap must be non-negative")
        chunk_size = info.data.get("chunk_size", 512)
        if chunk_size is not None and v >= chunk_size:
            raise ValueError("chunk_overlap must be strictly less than chunk_size")
        return v

    @field_validator("cors_origins")
    @classmethod
    def validate_cors_origins(cls, v: str) -> str:
        origins = [o.strip() for o in v.split(",") if o.strip()]
        if "*" in origins:
            raise ValueError("Wildcard '*' is prohibited in cors_origins when credentials are allowed")
        return v

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    def validate_required_config(self) -> None:
        """Fail fast at startup when mandatory configuration is missing."""
        missing = []
        if not self.database_url.strip():
            missing.append("DATABASE_URL")
        if not self.api_key.strip():
            missing.append("API_KEY")
        if missing:
            raise ValueError(
                f"Missing required configuration: {', '.join(missing)}. "
                "Set them in environment variables or .env (see .env.example)."
            )

    def validate_production_security(self) -> None:
        """Validate critical security configurations for production environments."""
        if self.environment.lower() == "production":
            insecure_keys = {"", "your-api-key-here", "dev-api-key"}
            if not self.api_key or self.api_key in insecure_keys or len(self.api_key) < 16:
                raise ValueError(
                    "Production security violation: A strong API_KEY (at least 16 characters) must be configured."
                )
            if "ragpass" in self.database_url or "ragpass" in self.database_url_sync:
                raise ValueError(
                    "Production security violation: Default database password 'ragpass' is prohibited in production."
                )
            insecure_groq = {"", "your-groq-api-key-here"}
            if not self.groq_api_key or self.groq_api_key in insecure_groq:
                raise ValueError(
                    "Production security violation: GROQ_API_KEY must be configured in production."
                )
            if not self.cors_origin_list:
                raise ValueError(
                    "Production security violation: CORS_ORIGINS must specify at least one explicit origin."
                )


@lru_cache()
def get_settings() -> Settings:
    return Settings()
