"""Airflow DAG 5: dbt Gold Star Schema Marts & Iceberg Snapshot (FR-TRN-003)."""

from __future__ import annotations

import os
from datetime import datetime, timedelta
from airflow import DAG
from airflow.operators.python import PythonOperator

from pipelines.tripmind_de.gold_dbt_runner import refresh_gold_analytics, run_dbt_gold_marts
from pipelines.tripmind_de.pipeline_control import execute_pipeline_attempt, trigger_followup
from pipelines.tripmind_de.settings import get_pipeline_settings


def _run_dbt(**context) -> dict[str, object]:
    settings = get_pipeline_settings()
    def build(conn, meta):
        kwargs = {"dbt_bin": os.getenv("TRIPMIND_DBT_EXECUTABLE", "dbt"), "run_id": meta["run_id"],
                  "processing_date": meta["processing_date"]}
        if meta.get("mode") == "analytics_refresh":
            return refresh_gold_analytics(conn, settings, **kwargs)
        return run_dbt_gold_marts(conn, settings, **kwargs,
            source_snapshots=meta.get("source_snapshots"), silver_snapshots=meta.get("silver_snapshots"),
            dq_evidence=meta.get("dq_evidence"), schema_evidence=meta.get("schema_evidence"),
            source_filter=meta.get("source_filter"))
    return execute_pipeline_attempt(context, "dag_dbt_gold_marts", settings, build)


def _trigger_serving(**context):
    return trigger_followup(context=context, upstream_task="run_dbt_gold_marts", target_dag="dag_gold_serving_sync")


with DAG(
    dag_id="dag_dbt_gold_marts",
    description="Run dbt Gold Star Schema models and dbt tests, then snapshot to Gold Iceberg",
    start_date=datetime(2026, 12, 1),
    schedule=None,
    catchup=False,
    max_active_runs=1,
    max_active_tasks=1,
    dagrun_timeout=timedelta(hours=1),
    default_args={"retries": 1, "retry_delay": timedelta(minutes=2), "retry_exponential_backoff": True,
                  "max_retry_delay": timedelta(minutes=5), "execution_timeout": timedelta(minutes=30)},
    tags=["tripmind", "gold", "dbt"],
) as dag:
    dbt_task = PythonOperator(task_id="run_dbt_gold_marts", python_callable=_run_dbt)
    trigger_sync = PythonOperator(
        task_id="trigger_gold_serving_sync",
        python_callable=_trigger_serving,
    )
    dbt_task >> trigger_sync
