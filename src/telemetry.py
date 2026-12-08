"""OpenTelemetry tracing for voice sessions (optional).

On when OTEL_EXPORTER_OTLP_ENDPOINT is set and the extras are installed:

    uv sync --extra tracing
    OTEL_EXPORTER_OTLP_ENDPOINT=http://localhost:4318 uv run uvicorn src.main:app

Pipecat then emits a trace per conversation, with a span per turn and per
STT/LLM/TTS call (latency, model, token usage). Standard OTEL_* variables apply.
"""

from __future__ import annotations

import os

from loguru import logger


def setup_tracing(service_name: str = "dhvanios") -> bool:
    if not os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT"):
        return False
    try:
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter  # pyright: ignore[reportMissingImports]
        from pipecat.utils.tracing.setup import setup_tracing as pipecat_setup_tracing
    except ImportError:
        logger.warning("OTEL_EXPORTER_OTLP_ENDPOINT is set but tracing extras are missing: uv sync --extra tracing")
        return False
    enabled = pipecat_setup_tracing(service_name=os.getenv("OTEL_SERVICE_NAME", service_name), exporter=OTLPSpanExporter())
    logger.info(f"OpenTelemetry tracing {'on' if enabled else 'failed to start'}")
    return enabled
