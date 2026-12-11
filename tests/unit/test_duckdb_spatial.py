"""Offline boundary tests; native geometry and S3 scans run in the opt-in suite."""

from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from pipelines.tripmind_de.settings import get_pipeline_settings


def test_rejects_endpoint_credentials_before_opening_duckdb(monkeypatch):
    from pipelines.tripmind_de import duckdb_spatial

    connect = Mock()
    monkeypatch.setattr(duckdb_spatial.duckdb, "connect", connect)
    settings = replace(get_pipeline_settings(), minio_endpoint="https://user:password@localhost:9000")
    with pytest.raises(ValueError, match="endpoint"):
        duckdb_spatial.connect_spatial(settings)
    connect.assert_not_called()


@pytest.mark.parametrize("endpoint", ["localhost:9000", "ftp://localhost:9000", "http://localhost:9000/path"])
def test_rejects_unsupported_endpoint_shapes(endpoint):
    from pipelines.tripmind_de.duckdb_spatial import connect_spatial

    with pytest.raises(ValueError, match="endpoint"):
        connect_spatial(replace(get_pipeline_settings(), minio_endpoint=endpoint))


def test_s3_credentials_are_bound_values_and_connection_closed_on_failure(monkeypatch):
    from pipelines.tripmind_de import duckdb_spatial

    connection = Mock()
    monkeypatch.setattr(duckdb_spatial.duckdb, "connect", lambda **kwargs: connection)
    password = "private' ; DROP TABLE x; --"
    settings = replace(get_pipeline_settings(), minio_root_password=password)
    duckdb_spatial.connect_spatial(settings)
    statements = [call.args[0] for call in connection.execute.call_args_list]
    assert all(password not in statement for statement in statements)
    assert any(call.args == ("SET s3_secret_access_key = ?", [password]) for call in connection.execute.call_args_list)

    def fail_s3_configuration(statement, *parameters):
        if statement.startswith("SET s3_"):
            raise RuntimeError(f"failed with {password}")

    connection.execute.side_effect = fail_s3_configuration
    with pytest.raises(RuntimeError) as error:
        duckdb_spatial.connect_spatial(settings)
    assert password not in str(error.value)
    connection.close.assert_called_once()


def test_missing_extensions_are_not_silently_ignored(monkeypatch):
    from pipelines.tripmind_de import duckdb_spatial

    connection = Mock()
    connection.execute.side_effect = RuntimeError("spatial is unavailable")
    monkeypatch.setattr(duckdb_spatial.duckdb, "connect", lambda **kwargs: connection)
    with pytest.raises(RuntimeError, match="extensions"):
        duckdb_spatial.connect_spatial(get_pipeline_settings())
    connection.close.assert_called_once()


def test_read_resolves_catalog_metadata_each_time_without_pyiceberg_scan():
    from pipelines.tripmind_de.duckdb_spatial import read_bronze_rows

    catalog = Mock()
    table = Mock()
    table.current_snapshot.return_value = SimpleNamespace(snapshot_id=17)
    catalog.load_table.return_value = table
    connection = Mock()
    connection.execute.return_value.fetch_arrow_table.return_value.to_pylist.return_value = [{"ingestion_id": "a"}]
    for location in ["s3://bucket/first.metadata.json", "s3://bucket/second.metadata.json"]:
        table.metadata_location = location
        assert read_bronze_rows(connection, catalog) == [{"ingestion_id": "a"}]
        connection.execute.assert_called_with("SELECT * FROM iceberg_scan(?)", [location])
    table.scan.assert_not_called()


def test_empty_uncommitted_table_does_not_scan_unavailable_snapshot():
    from pipelines.tripmind_de.duckdb_spatial import read_bronze_rows

    catalog = Mock()
    catalog.load_table.return_value.current_snapshot.return_value = None
    connection = Mock()
    assert read_bronze_rows(connection, catalog) == []
    connection.execute.assert_not_called()


@pytest.mark.parametrize("longitude,latitude", [(181, 16), (108, 91), (float("nan"), 16), (108, float("inf"))])
def test_invalid_coordinates_fail_before_sql(longitude, latitude):
    from pipelines.tripmind_de.duckdb_spatial import point_in_geometry

    connection = Mock()
    with pytest.raises(ValueError, match="coordinates"):
        point_in_geometry(connection, longitude, latitude, "{}")
    connection.execute.assert_not_called()
