"""Iceberg REST Catalog / MinIO reader for Quarantine & Lakehouse health checks."""

from __future__ import annotations

import logging
from typing import Any

import httpx
from pyiceberg.catalog.rest import RestCatalog

logger = logging.getLogger(__name__)


class IcebergReader:
    """Read-only Iceberg REST Catalog client for API observability endpoints."""

    def __init__(
        self,
        rest_uri: str,
        s3_endpoint: str,
        s3_access_key: str,
        s3_secret_key: str,
    ) -> None:
        self._rest_uri = rest_uri
        self._s3_endpoint = s3_endpoint
        self._s3_access_key = s3_access_key
        self._s3_secret_key = s3_secret_key
        self._catalog: RestCatalog | None = None

    def ping(self) -> bool:
        try:
            resp = httpx.get(f"{self._rest_uri.rstrip('/')}/v1/config", timeout=2.0)
            return resp.status_code == 200
        except Exception:
            return False

    def _get_catalog(self) -> RestCatalog:
        if self._catalog is None:
            self._catalog = RestCatalog(
                name="tripmind_lakehouse",
                **{
                    "uri": self._rest_uri,
                    "s3.endpoint": self._s3_endpoint,
                    "s3.access-key-id": self._s3_access_key,
                    "s3.secret-access-key": self._s3_secret_key,
                    "s3.path-style-access": "true",
                    "s3.region": "us-east-1",
                },
            )
        return self._catalog

    def list_quarantine_records(self, limit: int = 50) -> list[dict[str, Any]]:
        """Read quarantined POI rows from Iceberg quarantine.poi_quarantine."""
        try:
            table = self._get_catalog().load_table("quarantine.poi_quarantine")
            arrow_table = table.scan(limit=limit).to_arrow()
            rows = arrow_table.to_pylist()
            rows.sort(key=lambda r: str(r.get("failed_at", "")), reverse=True)
            return rows[:limit]
        except Exception as exc:
            logger.info("Iceberg quarantine read skipped/unavailable: %s", exc)
            return []
