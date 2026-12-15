"""Daily free direct-source research and guarded publication, without an agent."""
from __future__ import annotations

import os
from datetime import timedelta
from pathlib import Path

import pendulum
from airflow import DAG
from airflow.hooks.base import BaseHook
from airflow.operators.python import PythonOperator
from airflow.utils.log.secrets_masker import mask_secret

from pipelines.tripmind_de.pipeline_control import execute_pipeline_attempt
from pipelines.tripmind_de.scheduled_research import run_research_job
from pipelines.tripmind_de.settings import get_pipeline_settings


def _run_destination_research(**context):
    settings = get_pipeline_settings()
    def operation(conn, metadata):
        provider = os.getenv('TRIPMIND_RESEARCH_PROVIDER', 'direct').strip().lower()
        key = None
        if provider == 'brave':
            key = os.getenv('BRAVE_SEARCH_API_KEY', '').strip()
            if not key:
                try:
                    key = (BaseHook.get_connection('tripmind_brave_search').password or '').strip()
                except Exception:
                    raise ValueError('Configure tripmind_brave_search only when opting into Brave mode') from None
            if not key:
                raise ValueError('Search API key is required for Brave mode')
            mask_secret(key)
        root = Path(os.getenv('TRIPMIND_RESEARCH_ROOT', str(settings.repo_root / '.data/destination-research')))
        return run_research_job(conn, settings, root, metadata['run_id'], key, provider=provider)
    return execute_pipeline_attempt(context, 'dag_destination_research', settings, operation)


with DAG(
    dag_id='dag_destination_research',
    description='Free public-source discovery, durable review queue and evidence-gated publication',
    start_date=pendulum.datetime(2026, 12, 15, tz='Asia/Ho_Chi_Minh'),
    schedule='0 3 * * *',
    catchup=False,
    max_active_runs=1,
    max_active_tasks=1,
    dagrun_timeout=timedelta(hours=3),
    is_paused_upon_creation=True,
    default_args={'owner': 'tripmind', 'retries': 2, 'retry_delay': timedelta(minutes=2),
                  'retry_exponential_backoff': True, 'max_retry_delay': timedelta(minutes=10),
                  'execution_timeout': timedelta(minutes=90)},
    tags=['tripmind', 'research', 'destination'],
) as dag:
    PythonOperator(task_id='research_validate_publish', python_callable=_run_destination_research,
                   show_return_value_in_logs=False)
