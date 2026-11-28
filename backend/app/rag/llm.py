"""LLM client — Groq via OpenAI-compatible AsyncOpenAI with timeouts, jittered retries, and error mapping."""

import asyncio
import random
from collections.abc import AsyncIterator

from openai import (
    APIConnectionError,
    APIStatusError,
    APITimeoutError,
    AsyncOpenAI,
    RateLimitError,
)
import structlog

from app.core.config import get_settings
from app.core.exceptions import (
    ServiceUnavailableError,
    UpstreamRateLimitError,
    UpstreamServiceError,
    UpstreamTimeoutError,
)

logger = structlog.get_logger()

_client: AsyncOpenAI | None = None
_client_key: str | None = None
_client_base_url: str | None = None


def _get_client() -> AsyncOpenAI:
    global _client, _client_key, _client_base_url
    settings = get_settings()
    if (
        _client is None
        or _client_key != settings.groq_api_key
        or _client_base_url != settings.llm_base_url
    ):
        _client = AsyncOpenAI(
            api_key=settings.groq_api_key,
            base_url=settings.llm_base_url,
            timeout=settings.llm_timeout_seconds,
            max_retries=0,
        )
        _client_key = settings.groq_api_key
        _client_base_url = settings.llm_base_url
    return _client


def _ensure_llm_configured() -> None:
    settings = get_settings()
    if not settings.groq_api_key or settings.groq_api_key in {"", "your-groq-api-key-here"}:
        raise ServiceUnavailableError("LLM generation is unavailable: API key is not configured.")


def _is_transient_status(status_code: int) -> bool:
    return status_code == 429 or status_code >= 500


def _map_openai_error(exc: Exception) -> Exception:
    """Map OpenAI/Groq SDK errors to safe domain errors without exposing provider internals."""
    if isinstance(exc, APITimeoutError):
        return UpstreamTimeoutError()
    if isinstance(exc, RateLimitError):
        return UpstreamRateLimitError()
    if isinstance(exc, APIConnectionError):
        return UpstreamServiceError("Upstream LLM provider is unreachable.", status_code=503)
    if isinstance(exc, APIStatusError):
        if exc.status_code == 429:
            return UpstreamRateLimitError()
        if exc.status_code >= 500:
            return UpstreamServiceError("Upstream LLM service returned an error.", status_code=502)
        return UpstreamServiceError("Upstream LLM request was rejected.", status_code=502)
    return UpstreamServiceError("Upstream LLM call failed.", status_code=502)


def _compute_backoff(attempt: int) -> float:
    settings = get_settings()
    cap = min(
        settings.llm_retry_max_delay_seconds,
        settings.llm_retry_base_delay_seconds * (2 ** attempt),
    )
    return random.uniform(0.0, cap)


async def generate(
    system_prompt: str,
    user_prompt: str,
    temperature: float | None = None,
    max_tokens: int | None = None,
) -> tuple[str, dict]:
    """Generate a response from the LLM with bounded exponential backoff + jitter on transient errors."""
    _ensure_llm_configured()
    settings = get_settings()
    client = _get_client()
    temp = temperature if temperature is not None else settings.llm_temperature
    max_tok = max_tokens if max_tokens is not None else settings.llm_max_tokens

    last_exc: Exception | None = None
    for attempt in range(settings.llm_max_retries + 1):
        try:
            response = await client.chat.completions.create(
                model=settings.llm_model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                temperature=temp,
                max_tokens=max_tok,
            )
            text = response.choices[0].message.content or ""
            usage = {}
            if response.usage:
                usage = {
                    "prompt_tokens": response.usage.prompt_tokens,
                    "completion_tokens": response.usage.completion_tokens,
                    "total_tokens": response.usage.total_tokens,
                }
            return text, usage
        except (APITimeoutError, APIConnectionError, RateLimitError) as exc:
            last_exc = exc
        except APIStatusError as exc:
            last_exc = exc
            if not _is_transient_status(exc.status_code):
                logger.error("llm_non_transient_error", status_code=exc.status_code)
                raise _map_openai_error(exc) from exc

        if attempt < settings.llm_max_retries:
            delay = _compute_backoff(attempt)
            logger.warning(
                "llm_transient_retry",
                attempt=attempt + 1,
                max_retries=settings.llm_max_retries,
                delay_seconds=round(delay, 3),
                error_type=type(last_exc).__name__,
            )
            await asyncio.sleep(delay)

    logger.error("llm_generation_failed", error_type=type(last_exc).__name__)
    raise _map_openai_error(last_exc) from last_exc


async def generate_stream(
    system_prompt: str,
    user_prompt: str,
    temperature: float | None = None,
    max_tokens: int | None = None,
) -> AsyncIterator[tuple[str, dict | None]]:
    """Stream LLM tokens as (text_delta, optional_usage_dict) with transient pre-stream retries."""
    _ensure_llm_configured()
    settings = get_settings()
    client = _get_client()
    temp = temperature if temperature is not None else settings.llm_temperature
    max_tok = max_tokens if max_tokens is not None else settings.llm_max_tokens

    stream = None
    last_exc: Exception | None = None
    for attempt in range(settings.llm_max_retries + 1):
        try:
            stream = await client.chat.completions.create(
                model=settings.llm_model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                temperature=temp,
                max_tokens=max_tok,
                stream=True,
                stream_options={"include_usage": True},
            )
            break
        except (APITimeoutError, APIConnectionError, RateLimitError) as exc:
            last_exc = exc
        except APIStatusError as exc:
            last_exc = exc
            if not _is_transient_status(exc.status_code):
                raise _map_openai_error(exc) from exc

        if attempt < settings.llm_max_retries:
            await asyncio.sleep(_compute_backoff(attempt))
    else:
        raise _map_openai_error(last_exc) from last_exc

    try:
        async for chunk in stream:
            delta = ""
            if chunk.choices and chunk.choices[0].delta and chunk.choices[0].delta.content:
                delta = chunk.choices[0].delta.content
            usage = None
            if getattr(chunk, "usage", None):
                usage = {
                    "prompt_tokens": chunk.usage.prompt_tokens,
                    "completion_tokens": chunk.usage.completion_tokens,
                    "total_tokens": chunk.usage.total_tokens,
                }
            if delta or usage is not None:
                yield delta, usage
    except (APITimeoutError, APIConnectionError, RateLimitError, APIStatusError) as exc:
        logger.error("llm_stream_failed", error_type=type(exc).__name__)
        raise _map_openai_error(exc) from exc
