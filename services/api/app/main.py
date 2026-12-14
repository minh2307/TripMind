"""TripMind Gold Data & Observability API — FastAPI Modular Monolith entrypoint."""

from __future__ import annotations

import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from starlette.concurrency import run_in_threadpool

from app.core.config import get_settings
from app.core.errors import ProblemException, build_problem_response, register_exception_handlers
from app.core.security import enforce_api_rate_limit
from app.db.iceberg_reader import IcebergReader
from app.db.kafka_bus import KafkaEventBus
from app.db.postgres import PostgresStore
from app.db.redis_store import RedisStore
from app.modules.admin_units.router import router as admin_units_router
from app.modules.analytics.router import router as analytics_router
from app.modules.auth.router import router as auth_router
from app.modules.demo_ai.router import router as demo_ai_router
from app.modules.destinations.router import router as destinations_router
from app.modules.finance.router import router as finance_router
from app.modules.guide_affiliate.router import router as guide_affiliate_router
from app.modules.health.router import router as health_router
from app.modules.rag.router import router as rag_router
from app.modules.trips.router import router as trips_router
from app.modules.weather.router import router as weather_router


def create_app() -> FastAPI:
    """Application factory enabling clean dependency injection in tests and production."""
    settings = get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if not hasattr(app.state, "db"):
            db = PostgresStore(settings.database_url)
            db.open()
            app.state.db = db
        if not hasattr(app.state, "redis"):
            app.state.redis = RedisStore(settings.redis_url)
        if not hasattr(app.state, "kafka"):
            app.state.kafka = KafkaEventBus(settings.kafka_bootstrap_servers, settings.kafka_schema_dir)
        if not hasattr(app.state, "iceberg"):
            app.state.iceberg = IcebergReader(
                rest_uri=settings.iceberg_rest_uri,
                s3_endpoint=settings.minio_endpoint,
                s3_access_key=settings.minio_root_user,
                s3_secret_key=settings.minio_root_password,
            )
        yield
        if hasattr(app.state, "kafka") and hasattr(app.state.kafka, "close"):
            app.state.kafka.close()
        if hasattr(app.state, "redis") and hasattr(app.state.redis, "close"):
            app.state.redis.close()
        if hasattr(app.state, "db") and hasattr(app.state.db, "close"):
            app.state.db.close()

    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        lifespan=lifespan,
    )

    allow_origins = [origin.strip() for origin in settings.cors_origins.split(",") if origin.strip()]


    @app.middleware("http")
    async def attach_trace_id(request: Request, call_next):
        request.state.trace_id = request.headers.get("X-Trace-Id") or str(uuid.uuid4())
        try:
            await run_in_threadpool(enforce_api_rate_limit, request, settings)
            response = await call_next(request)
        except ProblemException as exc:
            response = build_problem_response(request, exc.status, exc.title, exc.error_code, exc.detail, exc.type_uri)
        response.headers["X-Trace-Id"] = request.state.trace_id
        return response

    app.add_middleware(
        CORSMiddleware,
        allow_origins=allow_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-Trace-Id"],
    )

    register_exception_handlers(app)
    app.include_router(health_router)
    app.include_router(auth_router)
    app.include_router(admin_units_router)
    app.include_router(destinations_router)
    app.include_router(analytics_router)
    app.include_router(demo_ai_router)
    app.include_router(finance_router)
    app.include_router(guide_affiliate_router)
    app.include_router(rag_router)
    app.include_router(trips_router)
    app.include_router(weather_router)
    return app


app = create_app()
