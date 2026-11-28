"""Configurable API rate limiter powered by slowapi."""

from slowapi import Limiter
from slowapi.util import get_remote_address

from app.core.config import get_settings


def _rate_limit_enabled() -> bool:
    return get_settings().rate_limit_enabled


limiter = Limiter(
    key_func=get_remote_address,
    default_limits=[lambda: get_settings().rate_limit_default],
    enabled=_rate_limit_enabled(),
)
