"""DE-3-03 roundtrip through real Bronze, native DuckDB and Silver Iceberg."""

import json
import os
import uuid
from datetime import datetime, timezone

import psycopg
import pytest

from pipelines.tripmind_de.bronze_ingestion import ingest_bronze_batch
from pipelines.tripmind_de.duckdb_spatial import connect_spatial, read_bronze_rows
from pipelines.tripmind_de.lakehouse import get_iceberg_catalog, overwrite_table_rows, read_table_rows
from pipelines.tripmind_de.settings import get_pipeline_settings
from pipelines.tripmind_de.silver_transform_dq import run_silver_transform_and_dq

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_INTEGRATION_TESTS") != "1", reason="Requires disposable PostGIS/MinIO/Iceberg"
)


def test_source_attributes_survive_bronze_silver_and_replay():
    settings = get_pipeline_settings()
    catalog = get_iceberg_catalog(settings)
    marker = uuid.uuid4().hex[:10]
    now = datetime.now(timezone.utc).isoformat()
    payloads = {
        "osm": {"tags": {"opening_hours": "Mo-Fr 08:00-17:00; Sa off", "charge": "50.000 VND"}},
        "missing": {"verified": True},
        "unknown": {"tags": {"opening_hours": "sunrise-sunset", "fee": "yes"}},
        "holiday": {"tags": {"opening_hours": "Mo-Su 08:00-17:00; PH off", "charge": "5 USD"}},
        "free": {"tags": {"opening_hours": "24/7", "fee": "no"}},
        "legacy": {"opening_hours_json": {"daily": "06:30-18:30"}, "ticket_price_vnd_raw": "65.000 đ"},
        "hours_only": {"verified": True, "opening_hours_raw": "08:00-17:00"},
        "bad_bool": {"estimated_ticket_price_vnd": True},
        "bad_overflow": {"estimated_ticket_price_vnd": 2**63},
    }
    records = [
        {
            "source_record_id": f"parser-{marker}-{key}",
            "province_code": "48",
            "raw_name": f"Parser fixture {key} {marker}",
            "latitude": 16.01 + index * 0.01,
            "longitude": 108.22,
            "source_updated_at": now,
            "raw_payload": payload,
        }
        for index, (key, payload) in enumerate(payloads.items())
    ]
    tables = ("silver.destinations", "silver.destination_aliases", "silver.destination_source_mappings")
    snapshots = {table: read_table_rows(catalog, table) for table in tables}
    with psycopg.connect(settings.database_url) as conn:
        try:
            ingest = ingest_bronze_batch(
                conn,
                settings,
                "OSM_OVERPASS_GEOFABRIK",
                records,
                province_code="48",
                watermark_scope=f"48:parser:{marker}",
            )
            assert ingest["records_inserted_iceberg"] == len(records)
            with connect_spatial(settings) as reader:
                bronze = [row for row in read_bronze_rows(reader, catalog) if marker in row["source_record_id"]]
            assert len(bronze) == len(records)
            assert (
                json.loads(next(row for row in bronze if row["source_record_id"].endswith("-osm"))["raw_payload_json"])
                == payloads["osm"]
            )
            previous_ids = None
            quarantine_ids: list[str] = []
            for iteration in range(2):
                result = run_silver_transform_and_dq(conn, settings, bronze_override=bronze)
                assert result["silver_destinations"] == 7
                assert result["quarantined_count"] == 2
                rows = {
                    row["primary_source_record_id"].removeprefix(f"parser-{marker}-"): row
                    for row in read_table_rows(catalog, "silver.destinations")
                }
                assert set(rows) == set(payloads) - {"bad_bool", "bad_overflow"}
                assert rows["osm"]["estimated_ticket_price_vnd"] == 50000
                assert json.loads(rows["osm"]["opening_hours_json"])["rules"][1] == {
                    "days": ["Sa"],
                    "state": "closed",
                    "intervals": [],
                }
                for key in ("missing", "unknown", "holiday"):
                    assert rows[key]["opening_hours_json"] is None
                    assert rows[key]["estimated_ticket_price_vnd"] is None
                    assert rows[key]["verification_status"] == "UNVERIFIED"
                assert rows["hours_only"]["estimated_ticket_price_vnd"] is None
                assert rows["hours_only"]["verification_status"] == "UNVERIFIED"
                assert rows["free"]["estimated_ticket_price_vnd"] == 0
                assert rows["free"]["verification_status"] == "VERIFIED"
                assert json.loads(rows["free"]["opening_hours_json"])["rules"][0]["intervals"][0]["end"] == "24:00"
                assert rows["legacy"]["estimated_ticket_price_vnd"] == 65000
                ids = {row["destination_id"] for row in rows.values()}
                if previous_ids is not None:
                    assert ids == previous_ids
                previous_ids = ids
                quarantined = [
                    row
                    for row in read_table_rows(catalog, "quarantine.poi_quarantine")
                    if row["pipeline_run_id"] == result["pipeline_run_id"]
                ]
                if iteration == 0:
                    assert len(quarantined) == 2
                    assert all(row["failure_reason"] == "INVALID_TICKET_PRICE" for row in quarantined)
                    quarantine_ids = sorted(row["quarantine_id"] for row in quarantined)
                else:
                    # Quarantine identity is deterministic, so re-detecting the same
                    # rejects on replay must not duplicate steward queue records.
                    assert quarantined == []
                    persisted = sorted(
                        row["quarantine_id"]
                        for row in read_table_rows(catalog, "quarantine.poi_quarantine")
                        if row["source_record_id"]
                        in {f"parser-{marker}-bad_bool", f"parser-{marker}-bad_overflow"}
                    )
                    assert persisted == quarantine_ids
                with conn.cursor() as cur:
                    cur.execute(
                        "SELECT status, records_out, records_quarantined FROM pipeline_runs WHERE id = %s::uuid",
                        (result["pipeline_run_id"],),
                    )
                    assert cur.fetchone() == ("SUCCESS", 7, 2)
        finally:
            for table, rows in snapshots.items():
                overwrite_table_rows(catalog, table, rows)
