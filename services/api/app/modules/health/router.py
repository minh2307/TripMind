"""Liveness and readiness probes."""

from __future__ import annotations

from fastapi import APIRouter, Request

from app.core.errors import ProblemException

router = APIRouter(tags=["Health"])


@router.get("/health")
def health() -> dict[str, str]:
    """Liveness probe."""
    return {"status": "ok"}


@router.get("/ready")
def ready(request: Request) -> dict[str, object]:
    """Readiness probe verifying PostGIS, Redis, Kafka, and Iceberg REST."""
    checks = {
        "postgres": bool(getattr(request.app.state, "db", None) and request.app.state.db.ping()),
        "redis": bool(getattr(request.app.state, "redis", None) and request.app.state.redis.ping()),
        "kafka": bool(getattr(request.app.state, "kafka", None) and request.app.state.kafka.ping()),
        "iceberg": bool(getattr(request.app.state, "iceberg", None) and request.app.state.iceberg.ping()),
    }
    if not all(checks.values()):
        failing = [name for name, ok in checks.items() if not ok]
        raise ProblemException(
            status=503,
            title="Service Unavailable",
            error_code="DEPENDENCY_UNAVAILABLE",
            detail=f"Dependencies unavailable: {', '.join(failing)}",
        )
    return {"status": "ready", "dependencies": checks}
