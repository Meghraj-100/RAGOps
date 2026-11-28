"""Unit tests for RRF fusion, cache, LLM error mapping/retries, retrieval strategies, and idempotent ingestion."""

import asyncio
import time
import uuid
from io import BytesIO
from unittest.mock import AsyncMock, MagicMock, patch
import zipfile

import httpx
import pytest
from openai import APIConnectionError, APIStatusError, APITimeoutError, RateLimitError

from app.core.config import Settings
from app.core.exceptions import (
    PayloadTooLargeError,
    ServiceUnavailableError,
    UpstreamRateLimitError,
    UpstreamServiceError,
    UpstreamTimeoutError,
    ValidationAppError,
)
from app.models.models import Document
from app.rag.cache import TTLLRUCache
from app.rag.llm import generate
from app.rag.retriever import (
    HybridRetriever,
    MultiQueryRetriever,
    RerankingRetriever,
    RetrievedChunk,
    reciprocal_rank_fusion,
)
from app.services.ingestion import compute_content_hash, ingest_document


def _chunk(cid: str, doc: str = "doc.txt", idx: int = 0, score: float = 0.5) -> RetrievedChunk:
    return RetrievedChunk(
        chunk_id=cid,
        document_id=str(uuid.uuid4()),
        document_filename=doc,
        content=f"content for {cid}",
        chunk_index=idx,
        score=score,
    )


class TestReciprocalRankFusion:
    def test_consensus_chunk_ranks_first(self):
        list_vec = [_chunk("a"), _chunk("b"), _chunk("c")]
        list_fts = [_chunk("b"), _chunk("d"), _chunk("a")]
        fused = reciprocal_rank_fusion([list_vec, list_fts], rrf_k=60, top_k=3)
        ids = [c.chunk_id for c in fused]
        # 'b' is rank 1+0 (1/62 + 1/61) and 'a' is rank 0+2 (1/61 + 1/63); 'b' wins.
        assert ids[0] == "b"
        assert ids[1] == "a"
        assert len(ids) == 3

    def test_weighted_fusion_respects_weights(self):
        list_vec = [_chunk("v1"), _chunk("f1")]
        list_fts = [_chunk("f1"), _chunk("v1")]
        fused = reciprocal_rank_fusion([list_vec, list_fts], rrf_k=20, weights=[3.0, 1.0], top_k=2)
        assert fused[0].chunk_id == "v1"


class TestTTLLRUCache:
    def test_hit_miss_eviction_and_ttl(self):
        cache = TTLLRUCache()
        cache.invalidate_all()
        with patch("app.rag.cache.get_settings") as mock_gs:
            mock_gs.return_value = Settings(
                query_cache_enabled=True,
                query_cache_max_size=2,
                query_cache_ttl_seconds=1,
            )
            assert cache.get("What is RAG?", "vector-similarity", 5) is None
            cache.set("What is RAG?", "vector-similarity", 5, {"answer": "A1", "sources": []})
            # Normalized whitespace/case hits
            hit = cache.get("  what  is rag? ", "vector-similarity", 5)
            assert hit is not None and hit["answer"] == "A1"

            cache.set("Q2", "vector-similarity", 5, {"answer": "A2", "sources": []})
            cache.set("Q3", "vector-similarity", 5, {"answer": "A3", "sources": []})
            # Max size = 2 evicted Q1 (LRU)
            assert cache.size() == 2
            assert cache.get("What is RAG?", "vector-similarity", 5) is None

            # TTL expiry
            time.sleep(1.05)
            assert cache.get("Q2", "vector-similarity", 5) is None


class TestLLMRetriesAndErrorMapping:
    async def test_timeout_retries_then_maps_504(self):
        req = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
        mock_client = MagicMock()
        mock_client.chat.completions.create = AsyncMock(side_effect=APITimeoutError(request=req))

        with patch("app.rag.llm.get_settings") as mock_gs, \
             patch("app.rag.llm._get_client", return_value=mock_client), \
             patch("app.rag.llm.asyncio.sleep", new=AsyncMock()):
            mock_gs.return_value = Settings(
                groq_api_key="gsk_test_key_1234567890",
                llm_max_retries=2,
            )
            with pytest.raises(UpstreamTimeoutError) as exc_info:
                await generate("sys", "user")
            assert exc_info.value.status_code == 504
            assert mock_client.chat.completions.create.await_count == 3

    async def test_rate_limit_maps_429(self):
        req = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
        resp = httpx.Response(429, request=req)
        mock_client = MagicMock()
        mock_client.chat.completions.create = AsyncMock(
            side_effect=RateLimitError("rate limited", response=resp, body=None)
        )

        with patch("app.rag.llm.get_settings") as mock_gs, \
             patch("app.rag.llm._get_client", return_value=mock_client), \
             patch("app.rag.llm.asyncio.sleep", new=AsyncMock()):
            mock_gs.return_value = Settings(
                groq_api_key="gsk_test_key_1234567890",
                llm_max_retries=1,
            )
            with pytest.raises(UpstreamRateLimitError) as exc_info:
                await generate("sys", "user")
            assert exc_info.value.status_code == 429
            assert mock_client.chat.completions.create.await_count == 2

    async def test_non_transient_400_does_not_retry(self):
        req = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
        resp = httpx.Response(400, request=req)
        mock_client = MagicMock()
        mock_client.chat.completions.create = AsyncMock(
            side_effect=APIStatusError("bad request", response=resp, body=None)
        )

        with patch("app.rag.llm.get_settings") as mock_gs, \
             patch("app.rag.llm._get_client", return_value=mock_client):
            mock_gs.return_value = Settings(
                groq_api_key="gsk_test_key_1234567890",
                llm_max_retries=2,
            )
            with pytest.raises(UpstreamServiceError) as exc_info:
                await generate("sys", "user")
            assert exc_info.value.status_code == 502
            assert mock_client.chat.completions.create.await_count == 1

    async def test_missing_groq_key_maps_503(self):
        with patch("app.rag.llm.get_settings") as mock_gs:
            mock_gs.return_value = Settings(groq_api_key="")
            with pytest.raises(ServiceUnavailableError) as exc_info:
                await generate("sys", "user")
            assert exc_info.value.status_code == 503


class TestRetrievalStrategies:
    async def test_reranking_respects_disabled_flag(self):
        candidates = [_chunk("c1", score=0.9), _chunk("c2", score=0.8), _chunk("c3", score=0.7)]
        with patch("app.rag.retriever.get_settings") as mock_gs, \
             patch("app.rag.retriever.embed_text_timed_async", new=AsyncMock(return_value=([0.1] * 384, 5.0))), \
             patch("app.rag.retriever._vector_search_by_embedding", new=AsyncMock(return_value=candidates)), \
             patch.object(RerankingRetriever, "_predict_sync") as mock_predict:
            mock_gs.return_value = Settings(reranker_enabled=False, rerank_candidates=20)
            res, emb_lat, _ = await RerankingRetriever().retrieve("q", AsyncMock(), top_k=2)
            assert [c.chunk_id for c in res] == ["c1", "c2"]
            assert emb_lat == 5.0
            mock_predict.assert_not_called()

    async def test_reranking_reorders_by_cross_encoder_score(self):
        candidates = [_chunk("c1", score=0.9), _chunk("c2", score=0.8), _chunk("c3", score=0.7)]
        with patch("app.rag.retriever.get_settings") as mock_gs, \
             patch("app.rag.retriever.embed_text_timed_async", new=AsyncMock(return_value=([0.1] * 384, 5.0))), \
             patch("app.rag.retriever._vector_search_by_embedding", new=AsyncMock(return_value=candidates)), \
             patch.object(RerankingRetriever, "_predict_sync", return_value=[0.1, 0.95, 0.4]):
            mock_gs.return_value = Settings(reranker_enabled=True, rerank_candidates=20)
            res, _, _ = await RerankingRetriever().retrieve("q", AsyncMock(), top_k=2)
            assert [c.chunk_id for c in res] == ["c2", "c3"]

    async def test_multi_query_deduplicates_and_fuses_with_rrf(self):
        l1 = [_chunk("a"), _chunk("b")]
        l2 = [_chunk("b"), _chunk("c")]
        with patch("app.rag.retriever.get_settings") as mock_gs, \
             patch("app.rag.llm.generate", new=AsyncMock(return_value=("alt query", {}))), \
             patch("app.rag.retriever.embed_texts_async", new=AsyncMock(return_value=[[0.1] * 384, [0.2] * 384])), \
             patch("app.rag.retriever._vector_search_by_embedding", new=AsyncMock(side_effect=[l1, l2])):
            mock_gs.return_value = Settings(multi_query_variants=1, rrf_k=20)
            mock_db = MagicMock()
            mock_db.bind = None
            res, _, _ = await MultiQueryRetriever().retrieve("orig", mock_db, top_k=2)
            assert res[0].chunk_id == "b"


class TestIdempotentAndSafeIngestion:
    async def test_reingest_same_content_returns_existing_doc(self):
        content = b"PostgreSQL HNSW index test document content."
        existing = Document(
            id=uuid.uuid4(),
            filename="doc.txt",
            file_type="txt",
            file_size=len(content),
            content_hash=compute_content_hash(content),
            status="completed",
            chunk_count=1,
        )
        mock_db = AsyncMock()
        mock_res = MagicMock()
        mock_res.scalar_one_or_none.return_value = existing
        mock_db.execute = AsyncMock(return_value=mock_res)

        with patch("app.services.ingestion.embed_texts_async", new=AsyncMock()) as mock_embed:
            doc = await ingest_document("doc_copy.txt", content, "text/plain", mock_db)
            assert doc.id == existing.id
            mock_embed.assert_not_called()

    async def test_rejects_spoofed_pdf_magic_bytes(self):
        with pytest.raises(ValidationAppError, match="not a valid PDF"):
            await ingest_document("fake.pdf", b"not a pdf at all", "application/pdf", AsyncMock())

    async def test_rejects_docx_zip_slip(self):
        buf = BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr("../../evil.txt", "bad")
            zf.writestr("word/document.xml", "<w:document/>")
        with pytest.raises(ValidationAppError, match="Unsafe archive path"):
            await ingest_document("bad.docx", buf.getvalue(), "", AsyncMock())
