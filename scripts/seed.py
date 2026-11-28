"""Seed the RAGOps database with documents from data/corpus/ (or a custom directory)."""

import argparse
import asyncio
import os
import sys
import time
from pathlib import Path

import httpx

ROOT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_CORPUS_DIR = ROOT_DIR / "data" / "corpus"


def seed_via_api(corpus_dir: Path, base_url: str, api_key: str) -> None:
    files = sorted(
        p for p in corpus_dir.iterdir()
        if p.is_file() and p.suffix.lower() in {".txt", ".pdf", ".docx"} and p.name != "SOURCES.md"
    )
    if not files:
        raise RuntimeError(f"No ingestible files found in {corpus_dir}")

    headers = {"X-API-Key": api_key} if api_key else {}
    with httpx.Client(base_url=base_url, headers=headers, trust_env=False, timeout=120.0) as client:
        for path in files:
            for attempt in range(5):
                with path.open("rb") as fh:
                    resp = client.post(
                        "/api/v1/documents/ingest",
                        files={"file": (path.name, fh, "text/plain")},
                    )
                if resp.status_code == 429:
                    print(f"Rate limited on {path.name}, sleeping 15s...")
                    time.sleep(15)
                    continue
                if resp.status_code not in (200, 201):
                    raise RuntimeError(f"Failed to ingest {path.name}: {resp.status_code} {resp.text}")
                data = resp.json()
                print(f"Ingested {path.name}: id={data['id']} chunks={data['chunk_count']} status={data['status']}")
                break


async def seed_direct(corpus_dir: Path, db_url: str | None = None) -> None:
    backend_dir = ROOT_DIR / "backend"
    if str(backend_dir) not in sys.path:
        sys.path.insert(0, str(backend_dir))

    if db_url:
        os.environ["DATABASE_URL"] = db_url

    from app.core.config import get_settings
    from app.db.database import close_engine, get_session_factory
    from app.rag.embeddings import preload_embedding_model
    from app.services.ingestion import ingest_document

    get_settings.cache_clear()
    preload_embedding_model()

    files = sorted(
        p for p in corpus_dir.iterdir()
        if p.is_file() and p.suffix.lower() in {".txt", ".pdf", ".docx"} and p.name != "SOURCES.md"
    )
    if not files:
        raise RuntimeError(f"No ingestible files found in {corpus_dir}")

    session_factory = get_session_factory()
    for path in files:
        content = path.read_bytes()
        async with session_factory() as db:
            doc = await ingest_document(path.name, content, "text/plain", db)
            await db.commit()
            print(f"Seeded {path.name}: id={doc.id} chunks={doc.chunk_count} status={doc.status}")

    await close_engine()


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed RAGOps corpus documents")
    parser.add_argument("--corpus-dir", default=str(DEFAULT_CORPUS_DIR))
    parser.add_argument("--direct", action="store_true", help="Seed directly via SQLAlchemy instead of HTTP API")
    parser.add_argument("--base-url", default=os.environ.get("RAGOPS_BASE_URL", "http://localhost:8000"))
    parser.add_argument("--api-key", default=os.environ.get("API_KEY", ""))
    parser.add_argument("--db-url", default=None)
    args = parser.parse_args()

    corpus_dir = Path(args.corpus_dir)
    if args.direct:
        asyncio.run(seed_direct(corpus_dir, args.db_url))
    else:
        seed_via_api(corpus_dir, args.base_url, args.api_key)


if __name__ == "__main__":
    main()
