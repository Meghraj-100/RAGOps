"""Document ingestion service — validate, extract off-loop, chunk, embed, store."""

import asyncio
import hashlib
import zipfile
from io import BytesIO
from pathlib import Path

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.exceptions import PayloadTooLargeError, ValidationAppError
from app.db.database import get_session_factory
from app.models.models import Chunk, Document
from app.observability.metrics import DOCUMENTS_INGESTED
from app.rag.cache import query_cache
from app.rag.embeddings import embed_texts_async, get_ml_semaphore

logger = structlog.get_logger()

ALLOWED_EXTENSIONS = {"pdf", "txt", "docx"}


def _validate_file_magic(content: bytes, file_type: str) -> None:
    """Verify file magic bytes match the declared extension to reject spoofed uploads."""
    if file_type == "pdf":
        if not content.startswith(b"%PDF-"):
            raise ValidationAppError("Uploaded file is not a valid PDF document.")
    elif file_type == "docx":
        if not content.startswith(b"PK\x03\x04"):
            raise ValidationAppError("Uploaded file is not a valid DOCX archive.")
        settings = get_settings()
        max_uncompressed = settings.max_docx_uncompressed_mb * 1024 * 1024
        try:
            with zipfile.ZipFile(BytesIO(content)) as zf:
                infos = zf.infolist()
                if len(infos) > settings.max_docx_entries:
                    raise PayloadTooLargeError("DOCX archive contains too many entries.")
                total_uncompressed = sum(info.file_size for info in infos)
                if total_uncompressed > max_uncompressed:
                    raise PayloadTooLargeError("DOCX uncompressed content exceeds safety limit.")
                for info in infos:
                    if info.filename.startswith("/") or ".." in Path(info.filename).parts:
                        raise ValidationAppError("Unsafe archive path detected inside DOCX.")
                if "word/document.xml" not in zf.namelist():
                    raise ValidationAppError("Uploaded ZIP archive is not a valid DOCX document.")
        except zipfile.BadZipFile as exc:
            raise ValidationAppError("Uploaded DOCX file is corrupted.") from exc
    elif file_type == "txt":
        if b"\x00" in content[:4096]:
            raise ValidationAppError("Binary content is not allowed for TXT uploads.")


def _extract_text_pdf(content: bytes) -> str:
    """Extract text from a PDF file (sync, called via threadpool)."""
    from pypdf import PdfReader

    reader = PdfReader(BytesIO(content))
    pages = []
    for page in reader.pages:
        text = page.extract_text()
        if text:
            pages.append(text)
    return "\n\n".join(pages)


def _extract_text_docx(content: bytes) -> str:
    """Extract text from a DOCX file (sync, called via threadpool)."""
    from docx import Document as DocxDocument

    doc = DocxDocument(BytesIO(content))
    return "\n\n".join(p.text for p in doc.paragraphs if p.text.strip())


def _extract_text_txt(content: bytes) -> str:
    """Extract text from a plain text file."""
    return content.decode("utf-8", errors="replace")


def extract_text(content: bytes, file_type: str) -> str:
    """Route to the appropriate synchronous text extractor."""
    extractors = {
        "pdf": _extract_text_pdf,
        "txt": _extract_text_txt,
        "docx": _extract_text_docx,
    }
    extractor = extractors.get(file_type)
    if not extractor:
        raise ValueError(f"Unsupported file type: {file_type}")
    return extractor(content)


async def extract_text_async(content: bytes, file_type: str) -> str:
    """Run CPU/IO-bound document parsing off the event loop behind the ML semaphore."""
    async with get_ml_semaphore():
        return await asyncio.to_thread(extract_text, content, file_type)


def chunk_text(
    text: str,
    chunk_size: int | None = None,
    overlap: int | None = None,
) -> list[str]:
    """Split text into overlapping chunks of roughly chunk_size characters with strict bounds."""
    settings = get_settings()
    cs = chunk_size if chunk_size is not None else settings.chunk_size
    ov = overlap if overlap is not None else settings.chunk_overlap

    if cs <= 0:
        raise ValueError("chunk_size must be greater than 0")
    if ov < 0 or ov >= cs:
        raise ValueError(f"overlap must be non-negative and strictly less than chunk_size ({cs})")

    text = " ".join(text.split())
    if not text:
        return []

    chunks = []
    start = 0
    step = cs - ov
    while start < len(text):
        end = start + cs
        chunk = text[start:end].strip()
        if chunk:
            chunks.append(chunk)
        start += step

    return chunks


def get_file_extension(filename: str) -> str:
    """Get the lowercase file extension without the dot."""
    return Path(filename).suffix.lstrip(".").lower()


def compute_content_hash(content: bytes) -> str:
    """Compute SHA-256 hex digest of raw document content."""
    return hashlib.sha256(content).hexdigest()


async def _record_failed_document(doc_id, error_message: str) -> None:
    """Persist failed document status independently so caller rollback cannot erase it."""
    try:
        session_factory = get_session_factory()
        async with session_factory() as err_db:
            res = await err_db.execute(select(Document).where(Document.id == doc_id))
            doc = res.scalar_one_or_none()
            if doc is not None:
                doc.status = "failed"
                doc.error_message = error_message[:500]
                await err_db.commit()
    except Exception:
        logger.warning("failed_to_persist_doc_error", doc_id=str(doc_id))


async def ingest_document(
    filename: str,
    content: bytes,
    _content_type: str,
    db: AsyncSession,
) -> Document:
    """Full ingestion pipeline: validate -> extract -> chunk -> embed -> store."""
    settings = get_settings()
    clean_filename = Path(filename).name.strip()
    if not clean_filename or clean_filename.startswith("."):
        raise ValidationAppError("Invalid or unsafe filename provided.")

    file_type = get_file_extension(clean_filename)
    if file_type not in ALLOWED_EXTENSIONS:
        raise ValidationAppError(f"Unsupported file type: {file_type}.")

    _validate_file_magic(content, file_type)

    content_hash = compute_content_hash(content)
    existing_result = await db.execute(
        select(Document).where(
            Document.content_hash == content_hash,
            Document.status == "completed",
        )
    )
    existing_doc = existing_result.scalar_one_or_none()
    if existing_doc is not None:
        logger.info(
            "ingestion_deduplicated",
            filename=clean_filename,
            existing_document_id=str(existing_doc.id),
            content_hash=content_hash,
        )
        return existing_doc

    doc = Document(
        filename=clean_filename,
        file_type=file_type,
        file_size=len(content),
        content_hash=content_hash,
        status="processing",
    )
    db.add(doc)
    await db.flush()

    try:
        logger.info("extracting_text", filename=clean_filename, file_type=file_type)
        text = await extract_text_async(content, file_type)
        if not text.strip():
            raise ValidationAppError("Document is empty — no text could be extracted.")
        if len(text) > settings.max_extracted_chars:
            raise PayloadTooLargeError("Extracted text exceeds configured safety limit.")

        logger.info("chunking_text", filename=clean_filename)
        text_chunks = chunk_text(text)
        if not text_chunks:
            raise ValidationAppError("No chunks produced from document.")
        if len(text_chunks) > settings.max_chunks_per_doc:
            raise PayloadTooLargeError("Document produced more chunks than allowed maximum.")

        logger.info("embedding_chunks", filename=clean_filename, count=len(text_chunks))
        embeddings = await embed_texts_async(text_chunks)

        for i, (chunk_text_val, embedding) in enumerate(zip(text_chunks, embeddings)):
            chunk = Chunk(
                document_id=doc.id,
                content=chunk_text_val,
                chunk_index=i,
                embedding=embedding,
                metadata_={"source": clean_filename, "chunk_index": i},
            )
            db.add(chunk)

        doc.status = "completed"
        doc.chunk_count = len(text_chunks)
        await db.flush()
        query_cache.invalidate_all()

        DOCUMENTS_INGESTED.inc()
        logger.info("ingestion_complete", filename=clean_filename, chunks=len(text_chunks))
        return doc

    except Exception as exc:
        doc.status = "failed"
        doc.error_message = str(exc)[:500]
        await _record_failed_document(doc.id, str(exc))
        logger.error("ingestion_failed", filename=clean_filename, error_type=type(exc).__name__)
        raise
