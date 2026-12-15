"""Derived profiles pass through ordinary Silver while preserving original source facts."""

import json

import pytest

from pipelines.tripmind_de.destination_enrichment import build_enriched_record, reconcile
from pipelines.tripmind_de import silver_transform_dq as job
from pipelines.tripmind_de.lakehouse import read_table_rows
from pipelines.tripmind_de.settings import get_pipeline_settings
from test_silver_current_state import MetadataConnection, bronze, run, silver  # noqa: F401


def test_existing_identity_gains_only_description_and_quality_completeness(silver):  # noqa: F811
    original = bronze(tags={"tourism": "museum"}, opening_hours_raw="Mo-Fr 08:00-17:00", estimated_ticket_price_vnd=0)
    [before] = run(silver, [original])
    target = {
        "id": before["destination_id"],
        "canonical_name": before["canonical_name"],
        "category": "CULTURE",
        "latitude": 16.06,
        "longitude": 108.22,
        "locality": "Phường Hải Châu",
        "description": None,
    }
    new = build_enriched_record(target, original, reconcile(target, original, []), [])
    reviewed = {
        **original,
        "raw_payload_json": json.dumps(new["raw_payload"]),
        "payload_checksum": "new",
        "collected_at": original["collected_at"].replace(day=3),
    }
    [after] = run(silver, [original, reviewed])
    assert after["description"] and "Phường Hải Châu" in after["description"]
    assert after["data_quality_score"] == before["data_quality_score"] + 5
    ignored = {"description", "data_quality_score", "pipeline_run_id"}
    assert {k: v for k, v in after.items() if k not in ignored} == {k: v for k, v in before.items() if k not in ignored}
    [mapping] = read_table_rows(silver, "silver.destination_source_mappings")
    assert mapping["source_name"] == original["source_name"]  # Evidence is not a pretend second contributor.
    bad = {
        **reviewed,
        "raw_payload_json": reviewed["raw_payload_json"].replace('"tourism": "museum"', '"tourism": "zoo"'),
    }
    previous = silver.load_table("silver.destinations").current_snapshot().snapshot_id
    with pytest.raises(ValueError, match="checksum"):
        job.run_silver_transform_and_dq(MetadataConnection(), get_pipeline_settings(), bronze_override=[bad])
    assert silver.load_table("silver.destinations").current_snapshot().snapshot_id == previous


def test_embedded_wikidata_description_is_not_used_after_source_approval_is_revoked(silver):  # noqa: F811
    from test_destination_enrichment import entity

    original = bronze(tags={"tourism": "museum"})
    [before] = run(silver, [original])
    target = {
        "id": before["destination_id"],
        "canonical_name": "Chùa Biển",
        "category": "CULTURE",
        "latitude": 16.06,
        "longitude": 108.22,
        "locality": "Phường Hải Châu",
        "description": None,
    }
    linked = entity(name="Chùa Biển", description="bảo tàng do nguồn thứ hai ghi nhận")
    record = build_enriched_record(target, original, reconcile(target, original, [linked]), [linked])
    assert record["raw_payload"]["tripmind_enrichment"]["wikidata_entity"]
    reviewed = {
        **original,
        "raw_payload_json": json.dumps(record["raw_payload"]),
        "payload_checksum": "new",
        "collected_at": original["collected_at"].replace(day=3),
    }

    class Revoked(MetadataConnection):
        def fetchall(self):
            rows = super().fetchall()
            return (
                [(r[0], r[1], False, r[3]) if r[0] == "WIKIDATA_WIKIPEDIA" else r for r in rows]
                if "FROM data_sources" in self.sql
                else rows
            )

    job.run_silver_transform_and_dq(Revoked(), get_pipeline_settings(), bronze_override=[original, reviewed])
    [after] = read_table_rows(silver, "silver.destinations")
    assert after["description"] is None
    assert after["destination_id"] == before["destination_id"]
