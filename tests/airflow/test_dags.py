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


def test_all_six_dags_import_and_have_bounded_retries(bag):
    assert bag.import_errors == {}
    assert set(bag.dags) == {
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
        for task in dag.tasks:
            assert 0 <= task.retries <= 3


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
