"""Airflow DAG 4: Silver Normalization, Spatial Dedup & DQ Gate (FR-TRN-001, FR-TRN-002)."""

from __future__ import annotations

from datetime import datetime, timedelta
from airflow import DAG
from airflow.operators.python import PythonOperator

from pipelines.tripmind_de.settings import get_pipeline_settings
from pipelines.tripmind_de.silver_transform_dq import run_silver_transform_and_dq
from pipelines.tripmind_de.pipeline_control import execute_pipeline_attempt, trigger_followup


def _run_silver(**context) -> dict[str, object]:
    settings = get_pipeline_settings()
    return execute_pipeline_attempt(context, "dag_silver_transform_dq", settings,
        lambda conn, meta: run_silver_transform_and_dq(conn, settings, source_snapshots=meta.get("source_snapshots"),
                                                     source_filter=meta.get("source_filter")))


def _trigger_gold(**context):
    return trigger_followup(context=context, upstream_task="silver_transform_and_dq", target_dag="dag_dbt_gold_marts")


with DAG(
    dag_id="dag_silver_transform_dq",
    description="Silver UTF-8/WGS84 normalization, spatial dedup, and DQ quarantine gate",
    start_date=datetime(2026, 12, 1),
    schedule=None,
    catchup=False,
    max_active_runs=1,
    max_active_tasks=1,
    dagrun_timeout=timedelta(hours=1),
    default_args={"retries": 1, "retry_delay": timedelta(minutes=2), "retry_exponential_backoff": True,
                  "max_retry_delay": timedelta(minutes=5), "execution_timeout": timedelta(minutes=30)},
    tags=["tripmind", "silver", "dq"],
) as dag:
    silver_task = PythonOperator(task_id="silver_transform_and_dq", python_callable=_run_silver)
    trigger_gold = PythonOperator(
        task_id="trigger_dbt_gold_marts",
        python_callable=_trigger_gold,
    )
    silver_task >> trigger_gold
