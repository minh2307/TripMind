"""The DAG's processing entrypoint handles live and explicit seed modes."""

import json
from types import SimpleNamespace

import pytest

from pipelines.tripmind_de import ingestion_job as job


def test_default_live_mode_requires_bbox_before_ingestion():
    with pytest.raises(ValueError, match="bbox"):
        job.run_bronze_job(None, None, {})


def test_live_mode_calls_osm_connector(monkeypatch):
    calls = []
    monkeypatch.setattr(job, "ingest_osm", lambda **kwargs: calls.append(kwargs) or {"records_inserted_iceberg": 2})
    result = job.run_bronze_job(None, None, {"mode": "osm", "province_code": "48", "bbox": [16, 108, 16.1, 108.3]})
    assert result["records_inserted_iceberg"] == 2
    assert calls[0]["province_code"] == "48"
    assert calls[0]["bbox"] == [16, 108, 16.1, 108.3]


def test_seed_mode_groups_sources_correctly(tmp_path, monkeypatch):
    seed = tmp_path / "pipelines/data/seed_bronze_pois.json"
    seed.parent.mkdir(parents=True)
    seed.write_text(
        json.dumps(
            [
                {"source_name": "OSM_OVERPASS_GEOFABRIK", "province_code": "48", "source_record_id": "node/1"},
                {"source_name": "WIKIDATA_WIKIPEDIA", "province_code": "48", "source_record_id": "Q1"},
            ]
        )
    )
    calls = []
    monkeypatch.setattr(
        job, "ingest_bronze_batch", lambda **kwargs: calls.append(kwargs) or {"records_inserted_iceberg": 1}
    )
    result = job.run_bronze_job(None, SimpleNamespace(repo_root=tmp_path), {"mode": "seed", "source_name": "ALL"})
    assert result["records_inserted_iceberg"] == 2
    assert [call["source_name"] for call in calls] == ["OSM_OVERPASS_GEOFABRIK", "WIKIDATA_WIKIPEDIA"]
    assert calls[1]["records"][0]["source_record_id"] == "Q1"


def test_missing_seed_is_an_error(tmp_path):
    with pytest.raises(FileNotFoundError):
        job.run_bronze_job(None, SimpleNamespace(repo_root=tmp_path), {"mode": "seed"})
