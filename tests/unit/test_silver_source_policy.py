"""Retained Bronze from a blocked source must not stop approved contributors."""

import pytest

from pipelines.tripmind_de import silver_transform_dq as job
from pipelines.tripmind_de.lakehouse import TABLE_DEFINITIONS, append_idempotent, read_table_rows
from pipelines.tripmind_de.settings import get_pipeline_settings
from test_silver_current_state import MetadataConnection, OSM, bronze, silver  # noqa: F401

PORTAL = "PUBLIC_TOURISM_PORTALS"


class RegistryConnection(MetadataConnection):
    def __init__(self, approved=True, active=True):
        self.approved = approved
        self.active = active

    def fetchall(self):
        rows = super().fetchall()
        if "FROM data_sources" in self.sql:
            rows.append((PORTAL, "TEST_LICENSE", self.approved, self.active))
        return rows


@pytest.mark.parametrize("approved,active", [(False, True), (True, False)])
def test_mixed_bronze_excludes_blocked_contributors_and_historical_aliases(silver, approved, active):  # noqa: F811
    osm = bronze()
    portal = bronze(name="Chùa Biển Cũ", source=PORTAL, record="portal:1",
                    estimated_ticket_price_vnd=50000, opening_hours_raw="24/7",
                    description="Blocked description")
    # Establish historical alias/mapping while the source is still approved.
    job.run_silver_transform_and_dq(RegistryConnection(), get_pipeline_settings(), bronze_override=[osm, portal])
    [original] = read_table_rows(silver, "silver.destinations")
    assert original["estimated_ticket_price_vnd"] == 50000
    assert "Chùa Biển Cũ" in {row["alias_name"] for row in read_table_rows(silver, "silver.destination_aliases")}
    portal_only = bronze(name="Portal only", source=PORTAL, record="portal:2", lat=17.0)
    rows = [osm, portal, portal_only]
    silver.create_namespace("bronze")
    schema, spec = TABLE_DEFINITIONS["bronze.raw_poi_events"]
    silver.create_table("bronze.raw_poi_events", schema=schema, partition_spec=spec)
    append_idempotent(silver, "bronze.raw_poi_events", rows, ("ingestion_id",))
    before = silver.load_table("bronze.raw_poi_events").current_snapshot().snapshot_id

    result = job.run_silver_transform_and_dq(
        RegistryConnection(approved, active), get_pipeline_settings(), bronze_override=rows,
    )

    [destination] = read_table_rows(silver, "silver.destinations")
    assert destination["destination_id"] == original["destination_id"]
    assert destination["canonical_name"] == "Chùa Biển"
    assert destination["primary_source"] == OSM
    assert destination["estimated_ticket_price_vnd"] is None
    assert destination["opening_hours_json"] is None
    assert destination["description"] is None
    assert {row["source_name"] for row in read_table_rows(silver, "silver.destination_source_mappings")} == {OSM}
    assert {row["alias_name"] for row in read_table_rows(silver, "silver.destination_aliases")} == {"Chùa Biển"}
    assert silver.load_table("bronze.raw_poi_events").current_snapshot().snapshot_id == before
    assert len(read_table_rows(silver, "bronze.raw_poi_events")) == 3
    assert result["records_excluded_source_policy"] == 2
    assert result["records_in"] == 3
    assert result["dq_evidence"]["metrics"]["source_policy_excluded_count"] == 2
    assert result["dq_evidence"]["metrics"]["evaluated_count"] == 1


@pytest.mark.parametrize("source", [PORTAL, "UNKNOWN_SOURCE"])
def test_no_approved_contributors_preserves_previous_silver(silver, source):  # noqa: F811
    db = RegistryConnection(approved=False)
    job.run_silver_transform_and_dq(db, get_pipeline_settings(), bronze_override=[bronze()])
    tables = ("silver.destinations", "silver.destination_aliases", "silver.destination_source_mappings")
    before = {name: silver.load_table(name).current_snapshot().snapshot_id for name in tables}

    rows = [bronze(source=source)]
    if source == "UNKNOWN_SOURCE":
        rows.append(bronze())
    with pytest.raises(ValueError, match="approved active source metadata"):
        job.run_silver_transform_and_dq(db, get_pipeline_settings(), bronze_override=rows)

    assert {name: silver.load_table(name).current_snapshot().snapshot_id for name in tables} == before
