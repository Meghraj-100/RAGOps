"""Initial schema with pgvector HNSW and PostgreSQL GIN full-text indexes.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-11-28
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects import postgresql

from app.core.config import get_settings

revision: str = "0001_initial_schema"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    settings = get_settings()
    dim = int(settings.embedding_dimensions)
    hnsw_m = int(settings.vector_index_m)
    hnsw_ef = int(settings.vector_index_ef_construction)

    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_tables = set(inspector.get_table_names())

    op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    if "documents" not in existing_tables:
        op.create_table(
            "documents",
            sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
            sa.Column("filename", sa.String(length=512), nullable=False),
            sa.Column("file_type", sa.String(length=50), nullable=False),
            sa.Column("file_size", sa.Integer(), nullable=True, server_default="0"),
            sa.Column("content_hash", sa.String(length=64), nullable=True),
            sa.Column("status", sa.String(length=50), nullable=True, server_default="pending"),
            sa.Column("chunk_count", sa.Integer(), nullable=True, server_default="0"),
            sa.Column("error_message", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        )
    else:
        doc_cols = {c["name"] for c in inspector.get_columns("documents")}
        if "content_hash" not in doc_cols:
            op.add_column("documents", sa.Column("content_hash", sa.String(length=64), nullable=True))

    op.execute("CREATE INDEX IF NOT EXISTS ix_documents_content_hash ON documents (content_hash)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_documents_status ON documents (status)")
    op.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_documents_completed_content_hash "
        "ON documents (content_hash) WHERE status = 'completed' AND content_hash IS NOT NULL"
    )

    if "chunks" not in existing_tables:
        op.create_table(
            "chunks",
            sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
            sa.Column(
                "document_id",
                postgresql.UUID(as_uuid=True),
                sa.ForeignKey("documents.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("content", sa.Text(), nullable=False),
            sa.Column("chunk_index", sa.Integer(), nullable=False),
            sa.Column("embedding", Vector(dim), nullable=True),
            sa.Column("metadata", sa.JSON(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
        )

    op.execute("CREATE INDEX IF NOT EXISTS ix_chunks_document_id ON chunks (document_id)")
    op.execute(
        f"CREATE INDEX IF NOT EXISTS idx_chunks_embedding_hnsw ON chunks "
        f"USING hnsw (embedding vector_cosine_ops) "
        f"WITH (m = {hnsw_m}, ef_construction = {hnsw_ef})"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_chunks_content_fts ON chunks "
        "USING gin (to_tsvector('english', content))"
    )

    if "query_logs" not in existing_tables:
        op.create_table(
            "query_logs",
            sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
            sa.Column("question", sa.Text(), nullable=False),
            sa.Column("answer", sa.Text(), nullable=True),
            sa.Column("retrieval_strategy", sa.String(length=100), nullable=False),
            sa.Column("retrieved_chunk_ids", sa.JSON(), nullable=True),
            sa.Column("num_chunks_retrieved", sa.Integer(), nullable=True, server_default="0"),
            sa.Column("latency_ms", sa.Float(), nullable=True, server_default="0"),
            sa.Column("embedding_latency_ms", sa.Float(), nullable=True, server_default="0"),
            sa.Column("retrieval_latency_ms", sa.Float(), nullable=True, server_default="0"),
            sa.Column("generation_latency_ms", sa.Float(), nullable=True, server_default="0"),
            sa.Column("token_usage", sa.JSON(), nullable=True),
            sa.Column("error", sa.Text(), nullable=True),
            sa.Column("trace_id", sa.String(length=64), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
        )
    op.execute("CREATE INDEX IF NOT EXISTS idx_query_logs_created_at ON query_logs (created_at)")

    if "evaluation_runs" not in existing_tables:
        op.create_table(
            "evaluation_runs",
            sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
            sa.Column("strategy", sa.String(length=100), nullable=False),
            sa.Column("dataset_name", sa.String(length=256), nullable=True, server_default="default"),
            sa.Column("llm_model", sa.String(length=256), nullable=True),
            sa.Column("embedding_model", sa.String(length=256), nullable=True),
            sa.Column("reranker_model", sa.String(length=256), nullable=True),
            sa.Column("top_k", sa.Integer(), nullable=True, server_default="5"),
            sa.Column("total_cases", sa.Integer(), nullable=True, server_default="0"),
            sa.Column("hit_at_1", sa.Float(), nullable=True, server_default="0"),
            sa.Column("hit_at_3", sa.Float(), nullable=True, server_default="0"),
            sa.Column("hit_at_5", sa.Float(), nullable=True, server_default="0"),
            sa.Column("mrr", sa.Float(), nullable=True, server_default="0"),
            sa.Column("avg_latency_ms", sa.Float(), nullable=True, server_default="0"),
            sa.Column("p50_latency_ms", sa.Float(), nullable=True, server_default="0"),
            sa.Column("p95_latency_ms", sa.Float(), nullable=True, server_default="0"),
            sa.Column("case_results", sa.JSON(), nullable=True),
            sa.Column("regression_detected", sa.Boolean(), nullable=True, server_default=sa.text("false")),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
        )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_evaluation_runs_strategy_created "
        "ON evaluation_runs (strategy, created_at)"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS idx_evaluation_runs_strategy_created")
    op.drop_table("evaluation_runs")
    op.execute("DROP INDEX IF EXISTS idx_query_logs_created_at")
    op.drop_table("query_logs")
    op.execute("DROP INDEX IF EXISTS idx_chunks_content_fts")
    op.execute("DROP INDEX IF EXISTS idx_chunks_embedding_hnsw")
    op.execute("DROP INDEX IF EXISTS ix_chunks_document_id")
    op.drop_table("chunks")
    op.execute("DROP INDEX IF EXISTS uq_documents_completed_content_hash")
    op.execute("DROP INDEX IF EXISTS ix_documents_status")
    op.execute("DROP INDEX IF EXISTS ix_documents_content_hash")
    op.drop_table("documents")
