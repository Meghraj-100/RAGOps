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
