"""Domain exceptions mapped to deterministic HTTP status codes."""


class AppError(Exception):
    """Base application exception carrying an HTTP status code and safe client message."""

    def __init__(self, status_code: int, code: str, message: str):
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message


class ValidationAppError(AppError):
    """Raised when input or document validation fails (HTTP 422)."""

    def __init__(self, message: str, code: str = "validation_error"):
        super().__init__(status_code=422, code=code, message=message)


class PayloadTooLargeError(AppError):
    """Raised when an uploaded payload or expanded archive exceeds limits (HTTP 413)."""

    def __init__(self, message: str, code: str = "payload_too_large"):
        super().__init__(status_code=413, code=code, message=message)


class NotFoundAppError(AppError):
    """Raised when a requested resource does not exist (HTTP 404)."""

    def __init__(self, message: str, code: str = "not_found"):
        super().__init__(status_code=404, code=code, message=message)


class UpstreamRateLimitError(AppError):
    """Raised when an upstream provider rate-limits requests (HTTP 429)."""

    def __init__(self, message: str = "Upstream LLM provider rate limit exceeded. Please retry shortly."):
        super().__init__(status_code=429, code="upstream_rate_limit", message=message)


class UpstreamTimeoutError(AppError):
    """Raised when an upstream provider call times out (HTTP 504)."""

    def __init__(self, message: str = "Upstream LLM provider timed out."):
        super().__init__(status_code=504, code="upstream_timeout", message=message)


class UpstreamServiceError(AppError):
    """Raised when an upstream provider returns a bad response or is unreachable (HTTP 502/503)."""

    def __init__(
        self,
        message: str = "Upstream LLM service error.",
        status_code: int = 502,
        code: str = "upstream_error",
    ):
        super().__init__(status_code=status_code, code=code, message=message)


class ServiceUnavailableError(AppError):
    """Raised when required server configuration or dependencies are unavailable (HTTP 503)."""

    def __init__(self, message: str, code: str = "service_unavailable"):
        super().__init__(status_code=503, code=code, message=message)
