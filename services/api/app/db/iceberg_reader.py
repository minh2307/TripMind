"""Iceberg REST Catalog / MinIO reader for Quarantine & Lakehouse health checks."""

from __future__ import annotations

from functools import partial
import os
from typing import Any

import httpx
from pyiceberg.catalog.rest import RestCatalog

from pipelines.tripmind_de.gold_release import load_release, read_release_table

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
            if self._s3_endpoint:
                # PyArrow S3 probes AWS EC2 IMDS (~2-6s timeout per scan) against custom endpoints like MinIO.
                os.environ.setdefault("AWS_EC2_METADATA_DISABLED", "true")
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

    def list_quarantine_records(self, limit: int | None = 50) -> list[dict[str, Any]]:
        """Read quarantined POI rows from Iceberg quarantine.poi_quarantine."""
        table = self._get_catalog().load_table("quarantine.poi_quarantine")
        rows = table.scan().to_arrow().to_pylist()
        rows.extend(self._feedback_review_records())
        return rows[:limit] if limit is None else sorted(
            rows, key=lambda row: str(row.get("failed_at", "")), reverse=True
        )[:limit]

    def open_gold_release(self, release_id: str):
        catalog = self._get_catalog()
        release = load_release(catalog, release_id)
        return release, partial(read_release_table, catalog, release)

    def get_quarantine_record(self, quarantine_id: str) -> dict[str, Any] | None:
        """Exact lookup; storage failure must not masquerade as a missing record."""
        from pyiceberg.expressions import EqualTo
        rows = self._get_catalog().load_table('quarantine.poi_quarantine').scan(
            row_filter=EqualTo('quarantine_id', quarantine_id), limit=1).to_arrow().to_pylist()
        if rows:
            return rows[0]
        return next((r for r in self._feedback_review_records() if r['quarantine_id'] == quarantine_id), None)

    def get_quarantine_bronze_row(self, record: dict[str, Any]) -> dict[str, Any] | None:
        """Resolve the actual failed source version rather than a later source value."""
        import uuid
        from pyiceberg.expressions import And, EqualTo
        if record.get('failure_stage') == 'USER_FEEDBACK_REVIEW':
            destination_id = record['destination_id']
            destinations = self._get_catalog().load_table('silver.destinations').scan(
                row_filter=EqualTo('destination_id', destination_id), limit=1).to_arrow().to_pylist()
            if not destinations:
                return None
            destination = destinations[0]
            mappings = self._get_catalog().load_table('silver.destination_source_mappings').scan(
                row_filter=EqualTo('destination_id', destination_id)).to_arrow().to_pylist()
            mapping = next((m for m in mappings if m['source_name'] == destination['primary_source']
                            and m['source_record_id'] == destination['primary_source_record_id']), None)
            if mapping is None or not mapping.get('ingestion_id'):
                return None
            rows = self._get_catalog().load_table('bronze.raw_poi_events').scan(
                row_filter=EqualTo('ingestion_id', mapping['ingestion_id']), limit=1).to_arrow().to_pylist()
            return rows[0] if rows else None
        rows = self._get_catalog().load_table('bronze.raw_poi_events').scan(row_filter=And(
            EqualTo('source_name', record['source_name']),
            EqualTo('source_record_id', record['source_record_id']))).to_arrow().to_pylist()
        for row in rows:
            identity = str(uuid.uuid5(uuid.NAMESPACE_URL,
                f"quarantine:{row['source_name']}:{row['source_record_id']}:{row['payload_checksum']}"))
            if identity == record['quarantine_id']:
                return row
        return None

    def _feedback_review_records(self) -> list[dict[str, Any]]:
        """Present ingested feedback in the same durable steward queue, keyed by event ID."""
        from pyiceberg.exceptions import NoSuchTableError
        try:
            rows = self._get_catalog().load_table('bronze.stream_poi_feedback').scan().to_arrow().to_pylist()
        except NoSuchTableError:
            return []
        return [{"quarantine_id": row['event_id'], "destination_id": row['destination_id'],
                 "pipeline_run_id": None, "source_name": "USER_FEEDBACK", "source_record_id": row['event_id'],
                 "failure_stage": "USER_FEEDBACK_REVIEW", "failure_reason": row['issue_type'],
                 "raw_payload_json": row['suggested_fields'], "resolution_status": "OPEN",
                 "failed_at": row['event_time']} for row in rows]
