"""Opt-in native extensions and snapshot scans against disposable MinIO/Iceberg."""

from __future__ import annotations

import json
import os
import uuid
from datetime import datetime

import pyarrow as pa
import pytest

from pipelines.tripmind_de.duckdb_spatial import connect_spatial, point_in_geometry, read_bronze_rows
from pipelines.tripmind_de.lakehouse import TABLE_DEFINITIONS, ensure_minio_bucket, get_iceberg_catalog
from pipelines.tripmind_de.settings import get_pipeline_settings


@pytest.fixture
def spatial_connection():
    if os.getenv("RUN_DUCKDB_EXTENSION_TESTS") != "1" and os.getenv("RUN_INTEGRATION_TESTS") != "1":
        pytest.skip("Set RUN_DUCKDB_EXTENSION_TESTS=1 after installing pinned DuckDB extensions")
    with connect_spatial(get_pipeline_settings()) as connection:
        yield connection


def test_native_predicates_axis_order_boundary_hole_and_multipolygon(spatial_connection):
    connection = spatial_connection
    loaded = dict(
        connection.execute(
            "SELECT extension_name, loaded FROM duckdb_extensions() WHERE extension_name IN ('httpfs', 'spatial', 'iceberg')"
        ).fetchall()
    )
    assert loaded == {"httpfs": True, "spatial": True, "iceberg": True}
    # Synthetic geometry is a predicate fixture, never an administrative dataset.
    polygon = json.dumps(
        {
            "type": "Polygon",
            "coordinates": [
                [[108, 16], [109, 16], [109, 17], [108, 17], [108, 16]],
                [[108.4, 16.4], [108.6, 16.4], [108.6, 16.6], [108.4, 16.6], [108.4, 16.4]],
            ],
        }
    )
    assert point_in_geometry(connection, 108.2, 16.2, polygon)
    assert not point_in_geometry(connection, 108.5, 16.5, polygon)  # hole
    assert not point_in_geometry(connection, 107.9, 16.2, polygon)
    assert point_in_geometry(connection, 108, 16.2, polygon)
    assert not point_in_geometry(connection, 108, 16.2, polygon, include_boundary=False)
    assert point_in_geometry(connection, 108, 16, polygon)  # vertex
    assert not point_in_geometry(connection, 108, 16, polygon, include_boundary=False)
    assert point_in_geometry(connection, 108.4, 16.5, polygon)  # hole boundary
    assert not point_in_geometry(connection, 108.4, 16.5, polygon, include_boundary=False)
    # Both axis orders valid, so validation cannot hide a swapped ST_Point bug.
    equatorial = '{"type":"Polygon","coordinates":[[[40,10],[41,10],[41,11],[40,11],[40,10]]]}'
    assert point_in_geometry(connection, 40.5, 10.5, equatorial)
    assert not point_in_geometry(connection, 10.5, 40.5, equatorial)
    multipolygon = json.dumps({"type": "MultiPolygon", "coordinates": [json.loads(polygon)["coordinates"]]})
    assert point_in_geometry(connection, 108.2, 16.2, multipolygon)
    with pytest.raises(Exception):
        point_in_geometry(connection, 108.2, 16.2, "invalid GeoJSON")


@pytest.mark.skipif(os.getenv("RUN_INTEGRATION_TESTS") != "1", reason="Requires disposable MinIO and REST catalog")
def test_native_iceberg_scan_tracks_pyiceberg_commits_not_stale_parquet(spatial_connection):
    settings = get_pipeline_settings()
    ensure_minio_bucket(settings)
    catalog = get_iceberg_catalog(settings)
    namespace = f"duckdb_spatial_test_{uuid.uuid4().hex}"
    catalog.create_namespace(namespace)
    table_id = f"{namespace}.raw_poi_events"
    schema, partitions = TABLE_DEFINITIONS["bronze.raw_poi_events"]
    table = catalog.create_table(table_id, schema=schema, partition_spec=partitions)
    connection = spatial_connection
    try:
        assert read_bronze_rows(connection, catalog, table_id) == []
        row = {
            "ingestion_id": "spatial-first",
            "pipeline_run_id": "native-spatial-test",
            "source_name": "OSM_OVERPASS_GEOFABRIK",
            "source_record_id": "node/1",
            "province_code": "48",
            "raw_name": "Synthetic predicate fixture",
            "latitude": 16.2,
            "longitude": 108.2,
            "raw_payload_json": "{}",
            "source_updated_at": None,
            "collected_at": datetime(2026, 12, 11),
            "payload_checksum": "native-first",
        }
        table.append(pa.Table.from_pylist([row], schema=schema.as_arrow()))
        first_metadata = catalog.load_table(table_id).metadata_location
        assert first_metadata.startswith(f"s3://{settings.minio_bucket}/")
        assert read_bronze_rows(connection, catalog, table_id) == [row]
        row2 = {**row, "ingestion_id": "spatial-second", "payload_checksum": "native-second"}
        # overwrite leaves old data objects in place: a Parquet glob would return stale rows.
        table.overwrite(pa.Table.from_pylist([row2], schema=schema.as_arrow()))
        assert catalog.load_table(table_id).metadata_location != first_metadata
        assert read_bronze_rows(connection, catalog, table_id) == [row2]
    finally:
        catalog.drop_table(table_id)
        catalog.drop_namespace(namespace)
