"""Integration test against a real PostgreSQL + pgvector database."""

import os
import subprocess
import sys
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import get_settings
from app.rag.embeddings import embed_text_async, preload_embedding_model
from app.rag.retriever import HybridRetriever, VectorRetriever
from app.services.ingestion import ingest_document

BACKEND_DIR = Path(__file__).resolve().parent.parent


def _get_test_db_urls() -> tuple[str, str] | None:
    async_url = os.environ.get("TEST_DATABASE_URL", "").strip()
    if not async_url:
        return None
    sync_url = async_url.replace("postgresql+asyncpg://", "postgresql://")
    return async_url, sync_url


@pytest.mark.asyncio
async def test_pgvector_ingest_retrieve_and_index_explain(tmp_path):
    urls = _get_test_db_urls()
    if urls is None:
        pytest.skip("TEST_DATABASE_URL not set; skipping live pgvector integration test.")

    async_url, sync_url = urls

    # Run Alembic migrations cleanly against the integration database
    env = dict(os.environ)
    env["DATABASE_URL_SYNC"] = sync_url
    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=str(BACKEND_DIR),
        env=env,
        check=True,
    )

    os.environ["DATABASE_URL"] = async_url
    get_settings.cache_clear()
    preload_embedding_model()

    engine = create_async_engine(async_url, echo=False)
    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    doc_a = (
        b"pgvector HNSW indexes create a multilayer graph with m and ef_construction parameters. "
        b"They support cosine distance via the <=> operator."
    )
    doc_b = (
        b"Docker Compose services communicate across isolated bridge networks using service names "
        b"and persist state in named volumes."
    )

    try:
        async with session_factory() as db:
            # Reset tables for deterministic test run
            await db.execute(text("TRUNCATE TABLE chunks, documents CASCADE"))
            await db.commit()

        async with session_factory() as db:
            d1 = await ingest_document("pgvector_note.txt", doc_a, "text/plain", db)
            d1_dup = await ingest_document("pgvector_note_copy.txt", doc_a, "text/plain", db)
            d2 = await ingest_document("docker_note.txt", doc_b, "text/plain", db)
            await db.commit()
            assert d1.id == d1_dup.id
            assert d1.id != d2.id

        async with session_factory() as db:
            vec_chunks, _, _ = await VectorRetriever().retrieve(
                "What parameters configure pgvector HNSW graph indexes?", db, top_k=2
            )
            assert vec_chunks
            assert vec_chunks[0].document_filename == "pgvector_note.txt"

            hyb_chunks, _, _ = await HybridRetriever().retrieve(
                "Docker Compose named volumes", db, top_k=2
            )
            assert hyb_chunks
            assert hyb_chunks[0].document_filename == "docker_note.txt"

            # Verify HNSW index exists and is used when seqscan is disabled
            q_emb = await embed_text_async("pgvector HNSW")
            await db.execute(text("SET LOCAL enable_seqscan = off"))
            plan_res = await db.execute(
                text(
                    """
                    EXPLAIN (ANALYZE)
                    SELECT tc.id FROM (
                        SELECT c.id, c.document_id, (c.embedding <=> CAST(:emb AS vector)) AS distance
                        FROM chunks c
                        ORDER BY c.embedding <=> CAST(:emb AS vector)
                        LIMIT 10
                    ) tc
                    JOIN documents d ON d.id = tc.document_id
                    WHERE d.status = 'completed'
                    ORDER BY tc.distance ASC
                    LIMIT 2
                    """
                ),
                {"emb": str(q_emb)},
            )
            plan_text = "\n".join(r[0] for r in plan_res.fetchall())
            assert "idx_chunks_embedding_hnsw" in plan_text
    finally:
        await engine.dispose()
