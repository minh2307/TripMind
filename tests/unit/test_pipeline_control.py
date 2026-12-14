"""Run metadata and followup IDs must stay stable across retries and distinct across runs."""

from types import SimpleNamespace

import pytest

from pipelines.tripmind_de import pipeline_control as control


def context(run="manual-A", attempt=1):
    return {"dag_run": SimpleNamespace(run_id=run, conf={"processing_date": "2026-12-12", "source_name": "OSM"}),
            "ti": SimpleNamespace(task_id="process", try_number=attempt)}


def test_retry_keeps_build_identity_but_new_run_gets_isolated_paths(tmp_path):
    first = control.run_metadata(context(), "dag_gold")
    retry = control.run_metadata(context(attempt=2), "dag_gold")
    other = control.run_metadata(context("manual-B"), "dag_gold")
    assert first["run_id"] == retry["run_id"]
    assert first["run_id"] != other["run_id"]
    assert first["processing_date"] == "2026-12-12"
    assert first["attempt"] == 1 and retry["attempt"] == 2
    assert control.run_directory(tmp_path, first) != control.run_directory(tmp_path, other)


def test_invalid_date_and_mutable_snapshot_alias_fail_before_processing():
    invalid = context()
    invalid["dag_run"].conf["processing_date"] = "bad-date"
    with pytest.raises(ValueError):
        control.run_metadata(invalid, "dag_gold")
    invalid["dag_run"].conf = {"source_snapshots": {"bronze.raw_poi_events": "latest"}}
    with pytest.raises(ValueError):
        control.run_metadata(invalid, "dag_gold")
