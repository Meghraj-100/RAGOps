"""OpenTelemetry tracing configuration and auto-instrumentation."""

from opentelemetry import trace
from opentelemetry.trace import Status, StatusCode
import structlog

from app.core.config import get_settings

logger = structlog.get_logger()

_tracer: trace.Tracer | None = None
_provider = None
_fastapi_instrumented = False
_sqlalchemy_instrumented = False
_httpx_instrumented = False


def setup_tracing(app=None, engine=None) -> None:
    """Initialize OpenTelemetry tracing with OTLP exporter and auto-instrumentation."""
    global _provider, _fastapi_instrumented, _sqlalchemy_instrumented, _httpx_instrumented
    settings = get_settings()

    if not settings.otel_enabled:
        logger.info("otel_tracing_disabled")
        return

    try:
        from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor
        from opentelemetry.sdk.trace.sampling import TraceIdRatioBased

        if _provider is None:
            resource = Resource.create(
                {
                    "service.name": settings.otel_service_name,
                    "deployment.environment": settings.environment,
                }
            )
            sampler = TraceIdRatioBased(settings.otel_sample_ratio)
            provider = TracerProvider(resource=resource, sampler=sampler)

            insecure = not settings.otel_exporter_otlp_endpoint.startswith("https")
            headers = None
            if settings.otel_exporter_otlp_headers:
                headers = {}
                for item in settings.otel_exporter_otlp_headers.split(","):
                    if "=" in item:
                        k, v = item.split("=", 1)
                        headers[k.strip()] = v.strip()

            exporter = OTLPSpanExporter(
                endpoint=settings.otel_exporter_otlp_endpoint,
                insecure=insecure,
                headers=headers if headers else None,
            )
            provider.add_span_processor(BatchSpanProcessor(exporter))
            trace.set_tracer_provider(provider)
            _provider = provider
            logger.info(
                "otel_tracing_configured",
                endpoint=settings.otel_exporter_otlp_endpoint,
                sample_ratio=settings.otel_sample_ratio,
                insecure=insecure,
            )

        if app is not None and not _fastapi_instrumented:
            from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor

            FastAPIInstrumentor.instrument_app(
                app,
                excluded_urls="/health,/ready,/metrics",
            )
            _fastapi_instrumented = True

        if engine is not None and not _sqlalchemy_instrumented:
            from opentelemetry.instrumentation.sqlalchemy import SQLAlchemyInstrumentor

            sync_eng = getattr(engine, "sync_engine", engine)
            SQLAlchemyInstrumentor().instrument(engine=sync_eng)
            _sqlalchemy_instrumented = True

        if not _httpx_instrumented:
            from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor

            HTTPXClientInstrumentor().instrument()
            _httpx_instrumented = True

    except Exception as exc:
        logger.warning("otel_tracing_setup_failed", error_type=type(exc).__name__)


def shutdown_tracing() -> None:
    """Flush and shut down the active OpenTelemetry TracerProvider."""
    global _provider
    if _provider is not None:
        try:
            _provider.force_flush(timeout_millis=5000)
            _provider.shutdown()
        except Exception as exc:
            logger.warning("otel_tracing_shutdown_failed", error_type=type(exc).__name__)
        finally:
            _provider = None


def record_span_error(span: trace.Span, exc: Exception) -> None:
    """Record exception details and error status on an OpenTelemetry span safely."""
    span.record_exception(exc)
    span.set_status(Status(StatusCode.ERROR, type(exc).__name__))


def get_active_trace_id() -> str | None:
    """Return the 32-char hex trace_id of the active span if valid."""
    span = trace.get_current_span()
    if span is None:
        return None
    ctx = span.get_span_context()
    if ctx and ctx.is_valid:
        return format(ctx.trace_id, "032x")
    return None


def get_tracer() -> trace.Tracer:
    """Get the application tracer dynamically from the active TracerProvider."""
    return trace.get_tracer(get_settings().otel_service_name)
