"""Shared settings for Data Engineering pipelines and Airflow DAGs."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def _find_repo_root() -> Path:
    here = Path(__file__).resolve()
    for parent in here.parents:
        if (parent / "contracts").exists() and (parent / "specs").exists():
            return parent
    return Path("/opt/tripmind")


@dataclass(frozen=True)
class PipelineSettings:
    repo_root: Path
    database_url: str
    redis_url: str
    minio_endpoint: str
    minio_root_user: str
    minio_root_password: str
    minio_bucket: str
    iceberg_rest_uri: str
    kafka_bootstrap_servers: str
    freshness_sla_days: int
    volume_anomaly_drop_threshold: float
    embedding_provider: str = "mock"
    embedding_model: str = "semantic-768-v2"
    embedding_dimension: int = 768


def get_pipeline_settings() -> PipelineSettings:
    root = _find_repo_root()
    dim = int(os.getenv("EMBEDDING_DIMENSION", "768"))
    if dim not in {768, 1536}:
        raise ValueError("EMBEDDING_DIMENSION must be 768 or 1536 per D02.")
    return PipelineSettings(
        repo_root=root,
        database_url=os.getenv("DATABASE_URL", "postgresql://tripmind:tripmind_dev_pw@localhost:5432/tripmind_gold"),
        redis_url=os.getenv("REDIS_URL", "redis://localhost:6379/0"),
        minio_endpoint=os.getenv("MINIO_ENDPOINT", "http://localhost:9000"),
        minio_root_user=os.getenv("MINIO_ROOT_USER", "tripmind_minio"),
        minio_root_password=os.getenv("MINIO_ROOT_PASSWORD", "tripmind_minio_pw"),
        minio_bucket=os.getenv("MINIO_BUCKET", "tripmind-lakehouse"),
        iceberg_rest_uri=os.getenv("ICEBERG_REST_URI", "http://localhost:8181"),
        kafka_bootstrap_servers=os.getenv("KAFKA_BOOTSTRAP_SERVERS", "localhost:9092"),
        freshness_sla_days=int(os.getenv("DATA_FRESHNESS_SLA_DAYS", "30")),
        volume_anomaly_drop_threshold=float(os.getenv("VOLUME_ANOMALY_DROP_THRESHOLD", "0.20")),
        embedding_provider=os.getenv("EMBEDDING_PROVIDER", "mock"),
        embedding_model=os.getenv("EMBEDDING_MODEL", "semantic-768-v2"),
        embedding_dimension=dim,
    )
