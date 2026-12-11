"""Airflow DAG 4: Silver Normalization, Spatial Dedup & DQ Gate (FR-TRN-001, FR-TRN-002)."""

from __future__ import annotations

from datetime import datetime, timedelta
import psycopg
from airflow import DAG
from airflow.operators.python import PythonOperator
from airflow.operators.trigger_dagrun import TriggerDagRunOperator

from pipelines.tripmind_de.settings import get_pipeline_settings
from pipelines.tripmind_de.silver_transform_dq import run_silver_transform_and_dq


def _run_silver() -> dict[str, object]:
    settings = get_pipeline_settings()
    with psycopg.connect(settings.database_url) as conn:
        return run_silver_transform_and_dq(conn, settings)


with DAG(
    dag_id="dag_silver_transform_dq",
    description="Silver UTF-8/WGS84 normalization, spatial dedup, and DQ quarantine gate",
    start_date=datetime(2026, 12, 1),
    schedule=None,
    catchup=False,
    default_args={"retries": 1, "retry_delay": timedelta(minutes=2)},
    tags=["tripmind", "silver", "dq"],
) as dag:
    silver_task = PythonOperator(task_id="silver_transform_and_dq", python_callable=_run_silver)
    trigger_gold = TriggerDagRunOperator(
        task_id="trigger_dbt_gold_marts",
        trigger_dag_id="dag_dbt_gold_marts",
        wait_for_completion=False,
    )
    silver_task >> trigger_gold
