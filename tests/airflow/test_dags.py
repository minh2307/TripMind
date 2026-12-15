"""Run in the Airflow image; ordinary Python CI does not install Airflow."""

from pathlib import Path

import pytest

pytest.importorskip("airflow")
from airflow.models import DagBag
from airflow.utils.dag_cycle_tester import check_cycle

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def bag():
    return DagBag(dag_folder=str(ROOT / "pipelines/dags"), include_examples=False)


def test_all_dags_import_and_have_bounded_retries(bag):
    assert bag.import_errors == {}
    assert set(bag.dags) == {
        "dag_destination_research",
        "dag_admin_units_sync",
        "dag_bronze_ingestion_incremental",
        "dag_kafka_feedback_microbatch",
        "dag_silver_transform_dq",
        "dag_dbt_gold_marts",
        "dag_gold_serving_sync",
    }
    for dag in bag.dags.values():
        check_cycle(dag)
        assert dag.catchup is False
        assert dag.max_active_runs == 1
        assert dag.max_active_tasks == 1
        assert dag.dagrun_timeout is not None
        for task in dag.tasks:
            assert 0 <= task.retries <= 3
            assert task.execution_timeout is not None
            assert task.retry_exponential_backoff is True


def test_publish_triggers_follow_successful_processing(bag):
    links = {
        "dag_bronze_ingestion_incremental": ("ingest_bronze_incremental", "trigger_silver_transform"),
        "dag_silver_transform_dq": ("silver_transform_and_dq", "trigger_dbt_gold_marts"),
        "dag_dbt_gold_marts": ("run_dbt_gold_marts", "trigger_gold_serving_sync"),
    }
    for dag_id, (processing, publishing) in links.items():
        trigger = bag.dags[dag_id].get_task(publishing)
        assert trigger.upstream_task_ids == {processing}
        assert trigger.trigger_rule == "all_success"


def test_live_osm_requires_explicit_region_and_seed_is_opt_in(bag):
    params = bag.dags["dag_bronze_ingestion_incremental"].params
    assert params["mode"] == "osm"
    assert params["bbox"] is None


def test_streaming_is_continuous_bounded_and_manual_sources_are_paused(bag):
    from airflow.timetables.simple import ContinuousTimetable
    stream = bag.dags["dag_kafka_feedback_microbatch"]
    assert isinstance(stream.timetable, ContinuousTimetable)
    assert stream.params["drain_seconds"] == 300
    assert stream.params["max_records"] == 500
    assert stream.is_paused_upon_creation is True
    assert bag.dags["dag_bronze_ingestion_incremental"].schedule_interval is None


def test_destination_research_is_daily_vietnam_time_and_paused_for_initial_activation(bag):
    dag = bag.dags["dag_destination_research"]
    assert dag.schedule_interval == "0 3 * * *"
    assert str(dag.timezone) == "Asia/Ho_Chi_Minh"
    assert dag.is_paused_upon_creation is True
    assert set(dag.task_ids) == {"research_validate_publish"}
    assert dag.get_task("research_validate_publish").show_return_value_in_logs is False


def test_direct_default_never_reads_a_search_api_credential(bag, monkeypatch):
    task = bag.dags['dag_destination_research'].get_task('research_validate_publish')
    namespace = task.python_callable.__globals__
    monkeypatch.delenv('TRIPMIND_RESEARCH_PROVIDER', raising=False)
    monkeypatch.delenv('BRAVE_SEARCH_API_KEY', raising=False)
    monkeypatch.setattr(namespace['BaseHook'], 'get_connection', lambda *a: pytest.fail('Free mode requested an API credential'))
    monkeypatch.setitem(namespace, 'execute_pipeline_attempt', lambda context, dag, settings, operation: operation(None, {'run_id': 'free-default'}))
    monkeypatch.setitem(namespace, 'run_research_job', lambda conn, settings, root, run_id, key, **kwargs: {'provider': kwargs.get('provider'), 'key_used': key is not None})
    assert task.python_callable() == {'provider': 'direct', 'key_used': False}
