"""Tests for the FastAPI API endpoints (mocked external deps)."""

from unittest.mock import AsyncMock, MagicMock, patch
import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def client():
    """Create a test client with mocked database, tracing, and model preloading."""
    import app.main
    from app.core.config import get_settings

    settings = get_settings()
    orig_api_key = settings.api_key
    orig_preload = settings.preload_models
    settings.api_key = settings.api_key or "test-api-key-1234567890"
    settings.preload_models = False

    mock_engine = MagicMock()
    mock_conn = AsyncMock()
    mock_engine.begin.return_value.__aenter__.return_value = mock_conn
    mock_engine.dispose = AsyncMock()

    with patch("app.db.database.get_engine", return_value=mock_engine), \
         patch("app.main.get_engine", return_value=mock_engine), \
         patch("app.main.check_db_ready", new=AsyncMock(return_value=True)), \
         patch("app.main.setup_tracing"), \
         patch("app.main.shutdown_tracing"):
        with TestClient(app.main.app) as c:
            yield c

    settings.api_key = orig_api_key
    settings.preload_models = orig_preload


def test_root(client):
    response = client.get("/")
    assert response.status_code == 200
    assert "RAG" in response.json()["message"]


def test_liveness_health_public(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_readiness_endpoint(client):
    with patch("app.main.check_db_ready", new=AsyncMock(return_value=True)):
        response = client.get("/ready")
        assert response.status_code == 200
        assert response.json()["status"] == "ready"

    with patch("app.main.check_db_ready", new=AsyncMock(side_effect=RuntimeError("db down"))):
        response = client.get("/ready")
        assert response.status_code == 503
        assert response.json()["status"] == "not_ready"


def test_openapi_docs(client):
    response = client.get("/openapi.json")
    assert response.status_code == 200
    data = response.json()
    assert "paths" in data
    assert "/api/v1/health" in data["paths"]
    assert "/health" in data["paths"]
    assert "/ready" in data["paths"]


def test_security_headers_present(client):
    response = client.get("/")
    assert response.status_code == 200
    assert response.headers.get("X-Content-Type-Options") == "nosniff"
    assert response.headers.get("X-Frame-Options") == "DENY"
    assert response.headers.get("Referrer-Policy") == "strict-origin-when-cross-origin"
    assert response.headers.get("Permissions-Policy") == "camera=(), microphone=(), geolocation=()"
    assert response.headers.get("X-Request-ID")


def test_health_check_public_and_returns_503_when_db_down(client):
    """Health check endpoint must be public and return 503 when database is down."""
    with patch("app.api.routes.check_db_ready", new=AsyncMock(return_value=True)):
        response = client.get("/api/v1/health")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "healthy"
        assert "llm_model" in data

    with patch("app.api.routes.check_db_ready", new=AsyncMock(side_effect=RuntimeError("down"))):
        response = client.get("/api/v1/health")
        assert response.status_code == 503
        assert response.json()["status"] == "unhealthy"


def test_api_key_enforcement(client):
    """Protected endpoints reject unauthorized requests and enforce consistent ErrorResponse."""
    from app.core.config import get_settings
    from app.db.database import get_db
    import app.main

    settings = get_settings()
    original_key = settings.api_key

    try:
        settings.api_key = "secure-production-test-key-12345"

        res_no_key = client.get("/api/v1/queries")
        assert res_no_key.status_code == 401
        err_body = res_no_key.json()
        assert err_body["error"]["code"] == "unauthorized"
        assert err_body["error"]["request_id"]

        res_wrong_key = client.get("/api/v1/queries", headers={"X-API-Key": "wrong-key"})
        assert res_wrong_key.status_code == 401

        async def mock_get_db():
            mock_session = AsyncMock()
            mock_res = MagicMock()
            mock_res.scalars.return_value.all.return_value = []
            mock_session.execute = AsyncMock(return_value=mock_res)
            yield mock_session

        app.main.app.dependency_overrides[get_db] = mock_get_db
        try:
            res_valid_header = client.get(
                "/api/v1/queries",
                headers={"X-API-Key": "secure-production-test-key-12345"},
            )
            assert res_valid_header.status_code == 200

            res_valid_bearer = client.get(
                "/api/v1/queries",
                headers={"Authorization": "Bearer secure-production-test-key-12345"},
            )
            assert res_valid_bearer.status_code == 200
        finally:
            app.main.app.dependency_overrides.pop(get_db, None)
    finally:
        settings.api_key = original_key


def test_query_validation_errors(client):
    """Invalid strategy enum or empty/oversized query returns 422."""
    from app.core.config import get_settings

    headers = {"X-API-Key": get_settings().api_key}

    bad_strategy = client.post(
        "/api/v1/query",
        headers=headers,
        json={"question": "What is HNSW?", "strategy": "invalid-strategy", "top_k": 5},
    )
    assert bad_strategy.status_code == 422
    assert bad_strategy.json()["error"]["code"] == "validation_error"

    empty_question = client.post(
        "/api/v1/query",
        headers=headers,
        json={"question": "   ", "strategy": "vector-similarity", "top_k": 5},
    )
    assert empty_question.status_code == 422

    bad_topk = client.post(
        "/api/v1/query",
        headers=headers,
        json={"question": "What is HNSW?", "strategy": "vector-similarity", "top_k": 999},
    )
    assert bad_topk.status_code == 422


def test_error_mapping_and_no_leak(client):
    """Domain and unexpected exceptions map to 504/429/502/500 with request_id and no raw details."""
    from app.core.config import get_settings
    from app.core.exceptions import (
        UpstreamRateLimitError,
        UpstreamServiceError,
        UpstreamTimeoutError,
    )
    from app.db.database import get_db
    import app.main

    async def mock_get_db():
        mock_session = AsyncMock()
        yield mock_session

    app.main.app.dependency_overrides[get_db] = mock_get_db
    headers = {"X-API-Key": get_settings().api_key}
    try:
        cases = [
            (UpstreamTimeoutError(), 504, "upstream_timeout"),
            (UpstreamRateLimitError(), 429, "upstream_rate_limit"),
            (UpstreamServiceError(), 502, "upstream_error"),
        ]
        for exc, expected_status, expected_code in cases:
            with patch("app.api.routes.run_rag_pipeline", new=AsyncMock(side_effect=exc)):
                res = client.post(
                    "/api/v1/query",
                    headers=headers,
                    json={"question": "What is HNSW?", "strategy": "vector-similarity", "top_k": 5},
                )
            assert res.status_code == expected_status
            body = res.json()
            assert body["error"]["code"] == expected_code
            assert body["error"]["request_id"]
            assert "secret internal" not in body["error"]["message"]

        with TestClient(app.main.app, raise_server_exceptions=False) as err_client:
            with patch(
                "app.api.routes.run_rag_pipeline",
                new=AsyncMock(side_effect=RuntimeError("secret internal database password")),
            ):
                res_500 = err_client.post(
                    "/api/v1/query",
                    headers=headers,
                    json={"question": "What is HNSW?", "strategy": "vector-similarity", "top_k": 5},
                )
            assert res_500.status_code == 500
            err_body = res_500.json()
            assert err_body["error"]["code"] == "internal_error"
            assert "secret internal" not in err_body["error"]["message"]
    finally:
        app.main.app.dependency_overrides.pop(get_db, None)


def test_retrieve_and_stream_endpoints(client):
    """POST /api/v1/retrieve and POST /api/v1/query/stream work across all 4 strategies."""
    from app.core.config import get_settings
    from app.db.database import get_db
    from app.rag.retriever import RetrievedChunk
    import app.main

    async def mock_get_db():
        mock_session = AsyncMock()
        yield mock_session

    fake_chunks = [
        RetrievedChunk(
            chunk_id="11111111-1111-1111-1111-111111111111",
            document_id="22222222-2222-2222-2222-222222222222",
            content="HNSW builds a multilayer navigable small-world graph.",
            chunk_index=0,
            score=0.91,
            document_filename="pgvector.txt",
        )
    ]

    class FakeRetriever:
        async def retrieve(self, query, db, top_k=5):
            return fake_chunks, 2.5, 4.0

    app.main.app.dependency_overrides[get_db] = mock_get_db
    headers = {"X-API-Key": get_settings().api_key}
    try:
        for strategy in ["vector-similarity", "hybrid-search", "reranking", "multi-query"]:
            with patch("app.api.routes.get_retriever", return_value=FakeRetriever()):
                res = client.post(
                    "/api/v1/retrieve",
                    headers=headers,
                    json={"question": "What is HNSW?", "strategy": strategy, "top_k": 5},
                )
            assert res.status_code == 200
            data = res.json()
            assert data["strategy"] == strategy
            assert len(data["sources"]) == 1
            assert data["sources"][0]["document_filename"] == "pgvector.txt"

        async def fake_stream(question, strategy, top_k, db):
            yield 'event: metadata\ndata: {"query_log_id": "q1", "strategy": "vector-similarity", "num_chunks_retrieved": 1, "sources": [], "embedding_latency_ms": 1.0, "retrieval_latency_ms": 2.0, "trace_id": "t1"}\n\n'
            yield 'event: token\ndata: {"text": "HNSW "}\n\n'
            yield 'event: done\ndata: {"latency_ms": 10.0, "embedding_latency_ms": 1.0, "retrieval_latency_ms": 2.0, "generation_latency_ms": 7.0, "ttft_ms": 5.0, "trace_id": "t1"}\n\n'

        with patch("app.api.routes.run_rag_pipeline_stream", side_effect=fake_stream):
            res = client.post(
                "/api/v1/query/stream",
                headers=headers,
                json={"question": "What is HNSW?", "strategy": "vector-similarity", "top_k": 5},
            )
            assert res.status_code == 200
            assert "event: metadata" in res.text
            assert "event: token" in res.text
            assert "event: done" in res.text
    finally:
        app.main.app.dependency_overrides.pop(get_db, None)
