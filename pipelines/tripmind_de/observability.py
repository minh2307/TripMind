"""Safe JSON lifecycle events for synchronous data-processing entrypoints."""

from __future__ import annotations

import json
import logging
import math
import sys
import threading
import time
import uuid
from contextvars import ContextVar
from datetime import datetime, timezone
from functools import wraps

_context: ContextVar[tuple[str, str] | None] = ContextVar("tripmind_pipeline_context", default=None)
_logger = logging.getLogger("tripmind.pipeline")
_configuration_lock = threading.Lock()
_counter_fields = frozenset(
    {
        "records_in",
        "records_out",
        "records_filtered_by_watermark",
        "records_inserted_iceberg",
        "provinces_count",
        "communes_count",
        "upserted_units",
        "upserted_aliases",
        "iceberg_inserted",
        "feedback_ingested",
        "telemetry_ingested",
        "affiliate_ingested",
        "dlq_routed",
        "triggers_ingested",
        "consumer_lag",
        "polls",
        "silver_destinations",
        "aliases_count",
        "source_mappings_count",
        "quarantined_count",
        "gold_destinations_count",
        "gold_provinces_coverage_count",
        "synced_destinations",
        "rag_chunks_upserted",
        "chunks_upserted",
        "skipped_unchanged",
    }
)


class _JSONHandler(logging.Handler):
    def emit(self, record):
        event = getattr(record, "pipeline_event", None)
        if event is None:
            return
        try:
            # Keep CLI stdout machine-readable; Airflow captures stderr as well.
            print(json.dumps(event, ensure_ascii=False, allow_nan=False), file=sys.stderr, flush=True)
        except Exception:
            self.handleError(record)


def configure_pipeline_logging() -> None:
    """Configure only our logger; leave root and Airflow handlers intact."""
    with _configuration_lock:
        if not any(handler.name == "tripmind-json" for handler in _logger.handlers):
            handler = _JSONHandler()
            handler.name = "tripmind-json"
            _logger.addHandler(handler)
        _logger.setLevel(logging.INFO)
        _logger.disabled = False
        _logger.propagate = False


def pipeline_run_id() -> str:
    """Reuse the active job's ID for its existing persisted PipelineRun row."""
    context = _context.get()
    return context[0] if context else str(uuid.uuid4())


def _emit(job, event, context, started=None, result=None, error_type=None):
    level = logging.ERROR if error_type else logging.INFO
    payload = {
        "timestamp": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "level": logging.getLevelName(level),
        "event": event,
        "job": job,
        "pipeline_run_id": context[0],
        "trace_id": context[1],
    }
    if started is not None:
        payload["duration_ms"] = round((time.perf_counter_ns() - started) / 1_000_000, 3)
        payload["metrics"] = {
            key: value
            for key, value in (result.items() if isinstance(result, dict) else [])
            if key in _counter_fields and type(value) in (int, float) and math.isfinite(value)
        }
    if error_type:
        payload["error_type"] = error_type
    _logger.log(level, event, extra={"pipeline_event": payload})


def observed_pipeline(job: str):
    """Preserve job behavior while correlating nested invocations and metrics."""

    def decorate(function):
        @wraps(function)
        def observed(*args, **kwargs):
            configure_pipeline_logging()
            parent = _context.get()
            context = (str(uuid.uuid4()), parent[1] if parent else str(uuid.uuid4()))
            token = _context.set(context)
            started = time.perf_counter_ns()
            try:
                _emit(job, "pipeline_started", context)
                try:
                    result = function(*args, **kwargs)
                except BaseException as error:
                    # Exception text/tracebacks can contain credentials or raw input.
                    _emit(job, "pipeline_failed", context, started, error_type=type(error).__name__)
                    raise
                _emit(job, "pipeline_completed", context, started, result=result)
                return result
            finally:
                _context.reset(token)

        return observed

    return decorate
