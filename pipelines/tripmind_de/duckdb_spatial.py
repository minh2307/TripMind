"""Native DuckDB spatial predicates and snapshot-consistent Iceberg reads.

Install the pinned extensions with scripts/install_duckdb_extensions.py first.
PyIceberg owns all Iceberg commits: DuckDB 1.1.3 is a read-only consumer here.
"""

from __future__ import annotations

import math
import os
from typing import Any
from urllib.parse import urlsplit

import duckdb

from pipelines.tripmind_de.settings import PipelineSettings

DUCKDB_VERSION = "1.1.3"
EXTENSIONS = ("httpfs", "spatial", "iceberg")


def connect_spatial(settings: PipelineSettings) -> duckdb.DuckDBPyConnection:
    """Open an in-memory spatial reader with connection-local MinIO credentials.

    DUCKDB_EXTENSION_DIRECTORY can select a preinstalled extension cache. Missing
    extensions fail explicitly; ordinary pipeline startup never downloads code.
    """
    endpoint = urlsplit(settings.minio_endpoint)
    if (
        endpoint.scheme not in {"http", "https"}
        or not endpoint.hostname
        or endpoint.username is not None
        or endpoint.password is not None
        or endpoint.path not in {"", "/"}
        or endpoint.query
        or endpoint.fragment
    ):
        raise ValueError("MinIO endpoint must be an HTTP(S) origin without credentials or path")
    if duckdb.__version__ != DUCKDB_VERSION:
        raise RuntimeError(f"DuckDB {DUCKDB_VERSION} is required for the pinned extensions")

    config = {"threads": "2", "autoinstall_known_extensions": "false", "autoload_known_extensions": "false"}
    if directory := os.getenv("DUCKDB_EXTENSION_DIRECTORY"):
        config["extension_directory"] = directory
    connection = duckdb.connect(config=config)
    try:
        for extension in EXTENSIONS:
            connection.execute(f"LOAD {extension}")
    except Exception:
        connection.close()
        raise RuntimeError(
            "DuckDB extensions could not be loaded; run scripts/install_duckdb_extensions.py "
            "using the same DUCKDB_EXTENSION_DIRECTORY"
        ) from None

    try:
        for name, value in {
            "s3_endpoint": endpoint.netloc,
            "s3_access_key_id": settings.minio_root_user,
            "s3_secret_access_key": settings.minio_root_password,
            "s3_region": "us-east-1",
            "s3_url_style": "path",
            "s3_use_ssl": endpoint.scheme == "https",
        }.items():
            connection.execute(f"SET {name} = ?", [value])
    except Exception:
        connection.close()
        raise RuntimeError("Could not configure DuckDB S3 access") from None
    return connection


def read_bronze_rows(
    connection: duckdb.DuckDBPyConnection,
    catalog: Any,
    table_id: str = "bronze.raw_poi_events",
) -> list[dict[str, Any]]:
    """Resolve the catalog's committed metadata file and scan its current snapshot.

    An exact metadata URI avoids guessing a latest version or globbing obsolete
    Parquet files. Native scan errors (including unsupported features) propagate.
    """
    table = catalog.load_table(table_id)
    if table.current_snapshot() is None:
        return []
    return (
        connection.execute("SELECT * FROM iceberg_scan(?)", [table.metadata_location]).fetch_arrow_table().to_pylist()
    )


def point_in_geometry(
    connection: duckdb.DuckDBPyConnection,
    longitude: float,
    latitude: float,
    geometry_geojson: str,
    *,
    include_boundary: bool = True,
) -> bool:
    """Test a WGS84 lon/lat point against caller-supplied GeoJSON geometry.

    Boundaries count by default (ST_Covers); strict interiors use ST_Contains.
    No administrative geometry or national outline is inferred from a bbox.
    """
    if not (
        math.isfinite(longitude) and math.isfinite(latitude) and -180 <= longitude <= 180 and -90 <= latitude <= 90
    ):
        raise ValueError("Point coordinates must be finite longitude/latitude in WGS84 ranges")
    predicate = "ST_Covers" if include_boundary else "ST_Contains"
    return bool(
        connection.execute(
            f"SELECT {predicate}(ST_GeomFromGeoJSON(?), ST_Point(?, ?))",
            [geometry_geojson, longitude, latitude],
        ).fetchone()[0]
    )
