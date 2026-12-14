"""Historical backfill reuses committed source versions and never calls live recrawl."""

from types import SimpleNamespace
import pytest
from pipelines.tripmind_de import ingestion_job as job


def test_backfill_requires_ordered_range_before_network(monkeypatch):
    monkeypatch.setattr(job, "ingest_osm", lambda **k: pytest.fail("live recrawl"))
    with pytest.raises(ValueError, match="date"):
        job.run_bronze_job(None, None, {"mode": "backfill", "source_name": "OSM_OVERPASS_GEOFABRIK"})


def test_backfill_selects_historical_versions_and_preserves_empty_range(monkeypatch):
    rows = [
        {
            "ingestion_id": "january-version",
            "source_name": "OSM_OVERPASS_GEOFABRIK",
            "source_record_id": "node/1",
            "province_code": "48",
            "raw_name": "old",
            "source_updated_at": "2026-01-01T00:00:00Z",
            "raw_payload_json": "{}",
        },
        {
            "ingestion_id": "february-version",
            "source_name": "OSM_OVERPASS_GEOFABRIK",
            "source_record_id": "node/1",
            "province_code": "48",
            "raw_name": "new",
            "source_updated_at": "2026-02-01T00:00:00Z",
            "raw_payload_json": "{}",
        },
    ]
    rows.extend([
        {**rows[0], "ingestion_id": "other-source", "source_name": "WIKIDATA_WIKIPEDIA"},
        {**rows[0], "ingestion_id": "other-province", "province_code": "01"},
    ])
    monkeypatch.setattr(job, "read_table_rows", lambda *a, **k: rows)
    monkeypatch.setattr(
        job,
        "get_iceberg_catalog",
        lambda *a: SimpleNamespace(
            load_table=lambda _: SimpleNamespace(current_snapshot=lambda: SimpleNamespace(snapshot_id=7))
        ),
    )
    monkeypatch.setattr(job, "enforce_tos_gate", lambda *a: {})
    monkeypatch.setattr(job, "ingest_osm", lambda **k: pytest.fail("live recrawl"))
    calls = []
    monkeypatch.setattr(job, "ingest_bronze_batch", lambda **k: calls.append(k) or {"records_inserted_iceberg": 0})
    result = job.run_bronze_job(
        None,
        SimpleNamespace(),
        {
            "mode": "backfill",
            "source_name": "OSM_OVERPASS_GEOFABRIK",
            "province_code": "48",
            "date_from": "2026-01-01",
            "date_to": "2026-02-01",
        },
    )
    assert result["records_selected"] == 1 and calls[0]["records"][0]["raw_name"] == "old"
    assert calls[0]["replay"] is True
    assert result["source_snapshot_id"] == 7 and result["source_snapshots"] == {"bronze.raw_poi_events": 7}
    assert result["source_filter"] == {
        "source_name": "OSM_OVERPASS_GEOFABRIK",
        "province_code": "48",
        "start_date": "2026-01-01T00:00:00+00:00",
        "end_date": "2026-02-01T00:00:00+00:00",
        "source_snapshot_id": 7,
        "ingestion_ids": ["january-version"],
    }
    empty = job.run_bronze_job(
        None, SimpleNamespace(),
        {"mode": "backfill", "source_name": "OSM_OVERPASS_GEOFABRIK", "province_code": "48",
         "start_date": "2026-03-01", "end_date": "2026-04-01"},
    )
    assert empty["records_selected"] == 0 and empty["source_filter"]["ingestion_ids"] == []
    assert empty["source_filter"]["source_snapshot_id"] == 7
