"""Application settings loaded from environment variables."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Typed runtime configuration for the TripMind FastAPI Modular Monolith."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "TripMind Gold Data & Observability API"
    app_version: str = "1.0.0"
    environment: str = "development"

    database_url: str = "postgresql://tripmind:tripmind_dev_pw@localhost:5432/tripmind_gold"
    redis_url: str = "redis://localhost:6379/0"

    minio_endpoint: str = "http://localhost:9000"
    minio_root_user: str = "tripmind_minio"
    minio_root_password: str = "tripmind_minio_pw"
    minio_bucket: str = "tripmind-lakehouse"
    iceberg_rest_uri: str = "http://localhost:8181"

    kafka_bootstrap_servers: str = "localhost:9092"
    kafka_schema_dir: str = str(Path(__file__).resolve().parents[3] / "specs" / "kafka")

    jwt_secret_key: str = "tripmind_local_dev_jwt_secret_change_me"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 60

    valhalla_url: str = "http://localhost:8002"
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"
    llm_provider: str = "mock"
    llm_api_key: str = ""
    llm_daily_spend_cap_usd: float = 5.0
    llm_max_tool_loops: int = 8

    data_freshness_sla_days: int = 30
    volume_anomaly_drop_threshold: float = 0.20


@lru_cache
def get_settings() -> Settings:
    """Return cached settings instance."""
    return Settings()
