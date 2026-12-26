"""Airflow DAG 6: Volume Anomaly Gate & Atomic Gold -> PostGIS Sync (FR-OBS-003, FR-API-001)."""

from __future__ import annotations

from datetime import datetime, timedelta
from airflow import DAG
from airflow.operators.python import PythonOperator

from pipelines.tripmind_de.gold_serving_sync import (
    refresh_destination_freshness, retry_cache_invalidations, sync_gold_to_postgis,
)
from pipelines.tripmind_de.pipeline_control import execute_pipeline_attempt
from pipelines.tripmind_de.rag_embeddings_sync import sync_rag_embeddings
from pipelines.tripmind_de.settings import get_pipeline_settings


def _run_sync(**context) -> dict[str, object]:
    settings = get_pipeline_settings()
    def sync(conn, meta):
        if meta.get("mode") == "rag_sync":
            return sync_rag_embeddings(conn, settings=settings)
        if meta.get("mode") == "freshness" or not meta.get("release_id"):
            freshness = refresh_destination_freshness(conn, settings)
            return {**freshness, "cache_retries": retry_cache_invalidations(conn, settings)}
        return sync_gold_to_postgis(conn, settings, release_id=meta["release_id"])
    return execute_pipeline_attempt(context, "dag_gold_serving_sync", settings, sync)


with DAG(
    dag_id="dag_gold_serving_sync",
    description="Check Volume Anomaly Gate (<= 20% drop) and atomically sync Gold to PostGIS + flush Redis",
    start_date=datetime(2026, 12, 1),
    schedule="@hourly",
    catchup=False,
    max_active_runs=1,
    max_active_tasks=1,
    dagrun_timeout=timedelta(hours=1),
    is_paused_upon_creation=True,
    default_args={"retries": 1, "retry_delay": timedelta(minutes=2), "retry_exponential_backoff": True,
                  "max_retry_delay": timedelta(minutes=5), "execution_timeout": timedelta(minutes=30)},
    tags=["tripmind", "gold", "serving"],
) as dag:
    PythonOperator(task_id="sync_gold_postgis", python_callable=_run_sync)
