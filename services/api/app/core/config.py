"""Application settings loaded from environment variables."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from urllib.parse import unquote, urlsplit

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_DEV_DATABASE_URL = "postgresql://tripmind:tripmind_dev_pw@localhost:5432/tripmind_gold"
_DEV_MINIO_USER = "tripmind_minio"
_DEV_MINIO_PASSWORD = "tripmind_minio_pw"
_DEV_JWT_SECRET = "tripmind_local_dev_jwt_secret_change_me"
_CREDENTIAL_FIELDS = {
    "database_url", "redis_url", "minio_root_user", "minio_root_password", "jwt_secret_key", "llm_api_key",
}


class Settings(BaseSettings):
    """Typed runtime configuration for the TripMind FastAPI Modular Monolith."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        hide_input_in_errors=True,
    )

    app_name: str = "TripMind Gold Data & Observability API"
    app_version: str = "1.0.0"
    environment: str = "development"

    database_url: str = Field(default=_DEV_DATABASE_URL, repr=False)
    redis_url: str = Field(default="redis://localhost:6379/0", repr=False)

    minio_endpoint: str = "http://localhost:9000"
    minio_root_user: str = Field(default=_DEV_MINIO_USER, repr=False)
    minio_root_password: str = Field(default=_DEV_MINIO_PASSWORD, repr=False)
    minio_bucket: str = "tripmind-lakehouse"
    iceberg_rest_uri: str = "http://localhost:8181"

    kafka_bootstrap_servers: str = "localhost:9092"
    kafka_schema_dir: str = str(Path(__file__).resolve().parents[3] / "specs" / "kafka")

    jwt_secret_key: str = Field(default=_DEV_JWT_SECRET, repr=False)
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = Field(default=60, gt=0)
    login_rate_limit_rpm: int = Field(default=10, gt=0)
    signup_rate_limit_rpm: int = Field(default=5, gt=0)
    feedback_rate_limit_rpm: int = Field(default=30, gt=0)
    public_rate_limit_rpm: int = Field(default=120, gt=0)
    bearer_rate_limit_rpm: int = Field(default=180, gt=0)

    valhalla_url: str = "http://localhost:8002"
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"
    llm_provider: str = "mock"
    llm_model: str = "gpt-4o-mini"
    llm_base_url: str = "https://api.openai.com/v1"
    llm_api_key: str = Field(default="", repr=False)
    llm_timeout_seconds: float = Field(default=60.0, gt=0.0, le=120.0)
    llm_daily_spend_cap_usd: float = 5.0
    llm_max_tool_loops: int = 8

    embedding_provider: str = "mock"
    embedding_model: str = "semantic-768-v2"
    embedding_dimension: int = 768

    data_freshness_sla_days: int = 30
    volume_anomaly_drop_threshold: float = 0.20

    @model_validator(mode="after")
    def _validate_embedding_dimension(self) -> Settings:
        if self.embedding_dimension not in {768, 1536}:
            raise ValueError("embedding_dimension must be 768 or 1536 per D02.")
        return self

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls,
        init_settings,
        env_settings,
        dotenv_settings,
        file_secret_settings,
    ):
        for source in (init_settings, env_settings, dotenv_settings, file_secret_settings):
            values = source()
            if "environment" in values:
                if cls._is_production(str(values["environment"])):
                    def dotenv_without_credentials():
                        return {key: value for key, value in dotenv_settings().items() if key not in _CREDENTIAL_FIELDS}

                    return init_settings, env_settings, dotenv_without_credentials, file_secret_settings
                break
        return init_settings, env_settings, dotenv_settings, file_secret_settings

    @staticmethod
    def _is_production(environment: str) -> bool:
        return environment.strip().lower() in {"production", "prod"}

    @model_validator(mode="after")
    def _validate_production_credentials(self) -> Settings:
        if not self._is_production(self.environment):
            return self

        invalid = []
        secret = self.jwt_secret_key.strip()
        if len(secret.encode("utf-8")) < 32 or secret in {_DEV_JWT_SECRET, "replace_with_strong_random_secret_in_prod"}:
            invalid.append("JWT_SECRET_KEY")
        try:
            database = urlsplit(self.database_url)
            username = unquote(database.username or "").strip()
            password = unquote(database.password or "").strip()
            if not username or not password or password == urlsplit(_DEV_DATABASE_URL).password:
                invalid.append("DATABASE_URL")
        except ValueError:
            invalid.append("DATABASE_URL")
        if self.minio_root_user.strip() in {"", _DEV_MINIO_USER, "minioadmin"}:
            invalid.append("MINIO_ROOT_USER")
        if self.minio_root_password.strip() in {"", _DEV_MINIO_PASSWORD, "minioadmin"}:
            invalid.append("MINIO_ROOT_PASSWORD")
        if invalid:
            raise ValueError(f"Production requires explicit credentials for {', '.join(invalid)}.")
        return self


@lru_cache
def get_settings() -> Settings:
    """Return cached settings instance."""
    return Settings()
