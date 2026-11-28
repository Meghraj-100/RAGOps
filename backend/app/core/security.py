"""Security utilities — fail-closed API key verification with constant-time comparison."""

import secrets
from fastapi import HTTPException, Security, status
from fastapi.security import APIKeyHeader, HTTPAuthorizationCredentials, HTTPBearer

from app.core.config import get_settings

api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)
bearer_auth = HTTPBearer(auto_error=False)


def verify_api_key(
    x_api_key: str | None = Security(api_key_header),
    bearer: HTTPAuthorizationCredentials | None = Security(bearer_auth),
) -> bool:
    """
    Verify API key from X-API-Key header or Authorization: Bearer <key>.
    Always fails closed when API_KEY is empty or mismatched, using constant-time comparison.
    """
    settings = get_settings()
    configured_key = settings.api_key.strip()

    if not configured_key:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="API authentication is not configured",
            headers={"WWW-Authenticate": "Bearer"},
        )

    provided_key = None
    if x_api_key:
        provided_key = x_api_key.strip()
    elif bearer and bearer.credentials:
        provided_key = bearer.credentials.strip()

    if not provided_key or not secrets.compare_digest(provided_key, configured_key):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing API key",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return True
