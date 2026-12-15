"""Bounded CC0 Wikidata entity batches; Wikipedia article text is excluded."""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import time
from datetime import datetime, timezone

import httpx

from pipelines.tripmind_de.bronze_ingestion import ingest_bronze_batch
from pipelines.tripmind_de.contracts import enforce_tos_gate
from pipelines.tripmind_de.osm_connector import record_request, validate_province
from pipelines.tripmind_de.source_control import source_lock

SOURCE_NAME = "WIKIDATA_WIKIPEDIA"  # Existing registry identity; only CC0 entity data is collected.


def parse_entity(entity, province_code, snapshot_at):
    qid = entity.get("id", "")
    if not re.fullmatch(r"Q[1-9]\d*", qid) or not entity.get("modified") or not entity.get("lastrevid"):
        raise ValueError("Wikidata identity/revision metadata missing")
    stamp = datetime.fromisoformat(entity["modified"].replace("Z", "+00:00"))
    if stamp.tzinfo is None:
        raise ValueError("Wikidata modified timestamp requires timezone")
    coords = [
        x.get("mainsnak", {}).get("datavalue", {}).get("value")
        for x in entity.get("claims", {}).get("P625", [])
        if x.get("rank") != "deprecated"
    ]
    coords = [
        x for x in coords if isinstance(x, dict) and x.get("globe", "http://www.wikidata.org/entity/Q2").endswith("/Q2")
    ]
    if not coords:
        raise ValueError("Wikidata coordinates missing")
    point = coords[0]
    lat, lon = point.get("latitude"), point.get("longitude")
    if any(type(v) not in (int, float) or not math.isfinite(v) for v in (lat, lon)) or not (
        -90 <= lat <= 90 and -180 <= lon <= 180
    ):
        raise ValueError("Invalid Wikidata coordinates")
    labels = entity.get("labels", {})
    name = labels.get("vi", {}).get("value") or labels.get("en", {}).get("value")
    if not name:
        raise ValueError("Wikidata label missing")
    raw = {
        "entity": entity,
        "license": "CC0-1.0",
        "source_url": f"https://www.wikidata.org/wiki/{qid}",
        "snapshot_at": snapshot_at,
        "description": entity.get("descriptions", {}).get("vi", {}).get("value")
        or entity.get("descriptions", {}).get("en", {}).get("value"),
        "aliases": [a["value"] for lang in ("vi", "en") for a in entity.get("aliases", {}).get(lang, [])],
    }
    return {
        "source_name": SOURCE_NAME,
        "source_record_id": qid,
        "province_code": province_code,
        "raw_name": name,
        "latitude": lat,
        "longitude": lon,
        "source_updated_at": entity["modified"],
        "raw_payload": raw,
    }


class WikidataConnector:
    def __init__(self, client=None, user_agent=None, sleep=time.sleep, max_attempts=3):
        self.user_agent = user_agent or os.getenv("WIKIDATA_USER_AGENT", "")
        if "example.com" in self.user_agent or "<" in self.user_agent or not re.match(r"^\S+/\S+", self.user_agent) or not any(
            s in self.user_agent for s in ("mailto:", "https://", "http://")
        ):
            raise ValueError("Wikidata User-Agent requires app/version and contact URL or mailto")
        if not 1 <= max_attempts <= 3:
            raise ValueError("max_attempts must be between 1 and 3")
        self.client, self.sleep, self.max_attempts = client, sleep, max_attempts
        self.last_request = None

    def fetch(self, entity_ids, province_code, rate_limit_rpm=60, request_guard=None):
        snapshot = datetime.now(timezone.utc).isoformat()
        return [parse_entity(entity, province_code, snapshot) for entity in
                self.fetch_entities(entity_ids, rate_limit_rpm, request_guard)]

    def fetch_entities(self, entity_ids, rate_limit_rpm=60, request_guard=None):
        """Retain raw evidence, including non-place candidates rejected by reconciliation."""
        ids = sorted(set(entity_ids))
        if not ids or len(ids) > 1000 or any(not re.fullmatch(r"Q[1-9]\d*", x) for x in ids):
            raise ValueError("Provide 1–1000 explicit Wikidata Q IDs")
        if rate_limit_rpm <= 0:
            raise ValueError("Rate limit must be positive")
        rate = min(rate_limit_rpm, 240)
        client = self.client or httpx.Client(timeout=60)
        records = []
        retry_after = 0.0
        from contextlib import nullcontext

        try:
            for offset in range(0, len(ids), 50):
                chunk = ids[offset : offset + 50]
                for attempt in range(self.max_attempts):
                    if self.last_request is not None:
                        self.sleep(
                            max(
                                60 / rate - (time.monotonic() - self.last_request),
                                2 ** (attempt - 1) if attempt else 0,
                                retry_after,
                            )
                        )
                    self.last_request = time.monotonic()
                    try:
                        with request_guard() if request_guard else nullcontext():
                            response = client.get(
                                "https://www.wikidata.org/w/api.php",
                                params={
                                    "action": "wbgetentities",
                                    "format": "json",
                                    "ids": "|".join(chunk),
                                    "props": "labels|descriptions|aliases|claims|info",
                                    "languages": "vi|en",
                                    "maxlag": "5",
                                },
                                headers={"User-Agent": self.user_agent},
                                timeout=60,
                            )
                            response.raise_for_status()
                            data = response.json()
                            if data.get("error"):
                                if data["error"].get("code") == "maxlag" and attempt + 1 < self.max_attempts:
                                    retry_after = min(60.0, max(5.0, float(response.headers.get("Retry-After", "5"))))
                                    continue
                                raise ValueError("Wikidata API error; incomplete batch rejected")
                            entities = data.get("entities", {})
                            if set(entities) != set(chunk):
                                raise ValueError("Wikidata incomplete response")
                            records.extend(entities[qid] for qid in chunk)
                        break
                    except (httpx.TimeoutException, httpx.NetworkError, httpx.HTTPStatusError) as exc:
                        if isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code not in {
                            429,
                            500,
                            502,
                            503,
                            504,
                        }:
                            raise
                        if attempt + 1 == self.max_attempts:
                            raise
                        retry_after = 0.0
                        if isinstance(exc, httpx.HTTPStatusError) and (
                            delay := exc.response.headers.get("Retry-After")
                        ):
                            try:
                                retry_after = float(delay)
                            except ValueError:
                                raise ValueError("Wikidata Retry-After must be a bounded numeric delay") from None
                            if not math.isfinite(retry_after) or not 0 <= retry_after <= 300:
                                raise ValueError("Wikidata retry delay exceeds bounded window") from None

        finally:
            if self.client is None:
                client.close()
        return records


def ingest_wikidata(db_conn, settings, entity_ids, province_code, replay=False, connector=None):
    source = enforce_tos_gate(db_conn, SOURCE_NAME)
    if source["license_type"] not in {"CC0", "CC0-1.0"}:
        raise ValueError("Wikidata structured data registry must explicitly use CC0")
    validate_province(db_conn, province_code)
    extractor = connector or WikidataConnector()
    key = json.dumps(sorted(set(entity_ids)))
    scope = f"{province_code}:wiki:{hashlib.sha256(key.encode()).hexdigest()[:12]}"
    with source_lock(db_conn, source["id"]):

        def guard():
            return record_request(
                db_conn,
                source["id"],
                min(source["rate_limit_rpm"], 240),
                extractor.sleep,
                request_job="wikidata_entity_request",
            )

        records = extractor.fetch(entity_ids, province_code, source["rate_limit_rpm"], request_guard=guard)
        return ingest_bronze_batch(
            db_conn, settings, SOURCE_NAME, records, province_code, replay, watermark_scope=scope
        )
