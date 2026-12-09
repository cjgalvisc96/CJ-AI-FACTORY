"""OpenTelemetry wiring. Optional: active only when the `observability` dependency group is
installed and OTEL_EXPORTER_OTLP_ENDPOINT points at a collector."""

import logging
from typing import Any

log = logging.getLogger(__name__)


def configure(service: str, endpoint: str, app: Any | None = None) -> None:
    if not endpoint:
        return
    try:
        from opentelemetry import trace
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
        from opentelemetry.instrumentation.botocore import BotocoreInstrumentor
        from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor
    except ImportError:
        log.warning("OTLP endpoint is set but the observability extras are not installed")
        return
    provider = TracerProvider(resource=Resource.create({"service.name": service}))
    provider.add_span_processor(
        BatchSpanProcessor(OTLPSpanExporter(endpoint=f"{endpoint.rstrip('/')}/v1/traces"))
    )
    trace.set_tracer_provider(provider)
    BotocoreInstrumentor().instrument()
    if app is not None:
        FastAPIInstrumentor.instrument_app(app)
