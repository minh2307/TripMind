"""Bounded OSM Overpass extraction into the existing idempotent Bronze writer."""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import time
import uuid
from contextlib import contextmanager, nullcontext
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any

import httpx

from pipelines.tripmind_de.bronze_ingestion import get_watermark, ingest_bronze_batch
from pipelines.tripmind_de.contracts import enforce_tos_gate
from pipelines.tripmind_de.observability import observed_pipeline
from pipelines.tripmind_de.settings import PipelineSettings

SOURCE_NAME = "OSM_OVERPASS_GEOFABRIK"


def validate_province(db_conn, province_code: str) -> None:
    with db_conn.cursor() as cur:
        cur.execute(
            "SELECT 1 FROM administrative_units WHERE unit_code = %s AND is_current = TRUE AND level_type = 'PROVINCE_CITY'",
            (province_code,),
        )
        if cur.fetchone() is None:
            raise ValueError("province_code does not identify a current province")


@contextmanager
def source_lock(db_conn, source_id):
    """Serialize OSM batches across CLI and Airflow processes using PostgreSQL."""
    with db_conn.cursor() as cur:
        cur.execute("SELECT pg_advisory_lock(hashtextextended(%s, 0))", (source_id,))
    db_conn.commit()
    try:
        yield
    finally:
        db_conn.rollback()
        with db_conn.cursor() as cur:
            cur.execute("SELECT pg_advisory_unlock(hashtextextended(%s, 0))", (source_id,))
        db_conn.commit()


@contextmanager
def record_request(db_conn, source_id, rate_limit_rpm, sleep):
    """Persist request timing even on failed fetches; caller holds source_lock."""
    run_id = str(uuid.uuid4())
    with db_conn.cursor() as cur:
        cur.execute(
            "SELECT EXTRACT(EPOCH FROM (clock_timestamp() - MAX(started_at))) FROM pipeline_runs WHERE source_id = %s::uuid AND dag_id = 'osm_overpass_request'",
            (source_id,),
        )
        elapsed = cur.fetchone()[0]
        if elapsed is not None:
            sleep(max(0, 60 / rate_limit_rpm - float(elapsed)))
        cur.execute(
            "INSERT INTO pipeline_runs (id, dag_id, layer, source_id, status, started_at) VALUES (%s::uuid, 'osm_overpass_request', 'INGEST', %s::uuid, 'RUNNING', clock_timestamp())",
            (run_id, source_id),
        )
    db_conn.commit()
    status = "FAILED"
    try:
        yield
        status = "SUCCESS"
    finally:
        db_conn.rollback()
        with db_conn.cursor() as cur:
            cur.execute(
                "UPDATE pipeline_runs SET status = %s, finished_at = clock_timestamp() WHERE id = %s::uuid",
                (status, run_id),
            )
        db_conn.commit()


def validate_bbox(bbox) -> tuple[float, float, float, float]:
    if len(bbox) != 4:
        raise ValueError("bbox requires south,west,north,east")
    south, west, north, east = (float(v) for v in bbox)
    if not all(math.isfinite(v) for v in (south, west, north, east)):
        raise ValueError("bbox coordinates must be finite")
    if not (8 <= south < north <= 23.5 and 102 <= west < east <= 110):
        raise ValueError("bbox must be ordered and inside Vietnam bounds")
    if north - south > 1 or east - west > 1:
        raise ValueError("Request at most one degree per axis; harvest smaller areas separately")
    return south, west, north, east


def watermark_scope(province_code: str, bbox) -> str:
    if not re.fullmatch(r"\d{2}", province_code):
        raise ValueError("province_code must be a two-digit province code")
    key = json.dumps(validate_bbox(bbox), separators=(",", ":"))
    return f"{province_code}:osm:{hashlib.sha256(key.encode()).hexdigest()[:12]}"


def build_overpass_query(bbox, newer: datetime | None = None) -> str:
    bounds = ",".join(format(v, ".8g") for v in validate_bbox(bbox))
    delta = ""
    if newer is not None:
        if newer.tzinfo is None:
            newer = newer.replace(tzinfo=timezone.utc)
        timestamp = newer.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
        delta = f'(newer:"{timestamp}")'
    selectors = (
        '[tourism~"^(attraction|museum|gallery|viewpoint|zoo|aquarium|theme_park|camp_site)$"]',
        '[amenity~"^(restaurant|cafe|food_court)$"]',
        '[natural~"^(beach|peak|ridge)$"]',
        "[historic]",
    )
    body = "".join(f"nwr{selector}({bounds}){delta};" for selector in selectors)
    return f"[out:json][timeout:25][maxsize:33554432];({body});out meta center;"


def parse_overpass_response(data: dict, province_code: str, max_elements: int = 10_000) -> list[dict[str, Any]]:
    if not isinstance(data, dict) or data.get("remark"):
        raise ValueError("Overpass returned an error or partial result; batch rejected")
    elements = data.get("elements")
    if not isinstance(elements, list) or len(elements) > max_elements:
        raise ValueError("Overpass elements missing, malformed or above the batch limit")
    records = []
    for element in elements:
        if not isinstance(element, dict) or element.get("type") not in {"node", "way", "relation"}:
            raise ValueError("Invalid OSM element type")
        identifier = element.get("id")
        timestamp = element.get("timestamp")
        if type(identifier) is not int or identifier <= 0 or not isinstance(timestamp, str):
            raise ValueError("OSM identity/timestamp metadata missing")
        parsed_ts = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
        if parsed_ts.tzinfo is None:
            raise ValueError("OSM timestamp requires a timezone")
        point = element if element["type"] == "node" else element.get("center", {})
        lat, lon = point.get("lat"), point.get("lon")
        if any(type(v) not in (int, float) or not math.isfinite(v) for v in (lat, lon)):
            raise ValueError("OSM element lacks usable coordinates; batch rejected")
        tags = element.get("tags", {})
        if not isinstance(tags, dict):
            raise ValueError("OSM tags must be an object")
        records.append(
            {
                "source_name": SOURCE_NAME,
                "source_record_id": f"{element['type']}/{identifier}",
                "province_code": province_code,
                "raw_name": tags.get("name") or tags.get("name:vi"),
                "latitude": float(lat),
                "longitude": float(lon),
                "source_updated_at": timestamp,
                "raw_payload": element,
            }
        )
    return records


class OSMConnector:
    def __init__(self, client: httpx.Client | None = None, sleep=time.sleep, max_attempts: int = 3):
        if max_attempts < 1 or max_attempts > 5:
            raise ValueError("max_attempts must be between 1 and 5")
        self.client = client
        self.sleep = sleep
        self.max_attempts = max_attempts
        self._last_request: float | None = None

    def fetch(
        self, bbox, province_code: str, newer: datetime | None = None, rate_limit_rpm: int = 30, request_guard=None
    ):
        watermark_scope(province_code, bbox)
        if rate_limit_rpm <= 0:
            raise ValueError("rate_limit_rpm must be positive")
        query = build_overpass_query(bbox, newer)
        endpoint = os.getenv("OSM_OVERPASS_URL", "https://overpass-api.de/api/interpreter")
        owns_client = self.client is None
        client = self.client or httpx.Client(timeout=40, headers={"User-Agent": "TripMind/1.0 OSM ingestion"})
        retry_after = 0.0
        try:
            for attempt in range(self.max_attempts):
                if self._last_request is not None:
                    wait = 60 / rate_limit_rpm - (time.monotonic() - self._last_request)
                    self.sleep(max(wait, 2 ** (attempt - 1) if attempt else 0, retry_after, 0))
                self._last_request = time.monotonic()
                try:
                    with request_guard() if request_guard else nullcontext():
                        response = client.post(endpoint, data={"data": query})
                        response.raise_for_status()
                        records = parse_overpass_response(response.json(), province_code)
                except (httpx.TimeoutException, httpx.NetworkError, httpx.HTTPStatusError) as exc:
                    retryable = not isinstance(exc, httpx.HTTPStatusError) or exc.response.status_code in {
                        429,
                        502,
                        503,
                        504,
                    }
                    if not retryable or attempt + 1 == self.max_attempts:
                        raise
                    retry_after = 0.0
                    if isinstance(exc, httpx.HTTPStatusError) and (delay := exc.response.headers.get("Retry-After")):
                        try:
                            retry_after = float(delay)
                        except ValueError:
                            try:
                                retry_after = (
                                    parsedate_to_datetime(delay) - datetime.now(timezone.utc)
                                ).total_seconds()
                            except (ValueError, TypeError):
                                pass
                        if not math.isfinite(retry_after) or retry_after > 300:
                            raise ValueError("Overpass retry delay exceeds the bounded job window") from None
                    continue
                return records
        finally:
            if owns_client:
                client.close()


@observed_pipeline("ingest_osm")
def ingest_osm(
    db_conn: Any,
    settings: PipelineSettings,
    bbox,
    province_code: str,
    replay: bool = False,
    connector: OSMConnector | None = None,
) -> dict[str, Any]:
    source = enforce_tos_gate(db_conn, SOURCE_NAME)
    scope = watermark_scope(province_code, bbox)
    validate_province(db_conn, province_code)
    extractor = connector or OSMConnector()
    with source_lock(db_conn, source["id"]):
        newer = None if replay else get_watermark(db_conn, source["id"], scope)

        def guard():
            return record_request(db_conn, source["id"], source["rate_limit_rpm"], extractor.sleep)

        records = extractor.fetch(bbox, province_code, newer, source["rate_limit_rpm"], request_guard=guard)
        return ingest_bronze_batch(
            db_conn=db_conn,
            settings=settings,
            source_name=SOURCE_NAME,
            records=records,
            province_code=province_code,
            replay=replay,
            watermark_scope=scope,
        )
