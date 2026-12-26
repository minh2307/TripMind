"""Unit tests for T024: bbox/combined spatial filters, redistribution policy enforcement, and cache isolation."""

from __future__ import annotations

import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
API_DIR = ROOT / "services" / "api"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(API_DIR) not in sys.path:
    sys.path.insert(0, str(API_DIR))

from app.core.errors import ProblemException, register_exception_handlers
from app.core.security import AuthContext, require_authenticated_or_b2b, resolve_caller_context
from app.modules.destinations import router as dest_router
from app.modules.destinations.router import (
    get_destination_detail,
    get_destination_lineage,
    nearby_destinations,
    search_destinations,
)
from pipelines.tripmind_de import gold_serving_sync as serving


class _FakeRedis:
    def __init__(self) -> None:
        self.store: dict[str, Any] = {}

    def get_json(self, key: str) -> Any | None:
        return self.store.get(key)

    def set_json(self, key: str, value: Any, ttl_seconds: int = 60) -> None:
        self.store[key] = value


class _RecordingDB:
    """In-memory mock DB that records SQL + params and filters sample rows by policy."""

    def __init__(self) -> None:
        self.queries: list[tuple[str, tuple[Any, ...]]] = []
        self.rows: list[dict[str, Any]] = [
            {
                "destination_id": "00000000-0000-4000-8000-000000000001",
                "canonical_name": "Public Dragon Bridge",
                "category": "CULTURE",
                "latitude": 16.061,
                "longitude": 108.227,
                "province_code": "48",
                "administrative_unit_id": None,
                "description": "Public POI",
                "opening_hours_json": None,
                "estimated_ticket_price_vnd": None,
                "verification_status": "VERIFIED",
                "data_quality_score": 90,
                "primary_source": "OSM",
                "primary_source_record_id": "osm:1",
                "is_stale": False,
                "collected_at": "2026-12-15T00:00:00Z",
                "updated_at": "2026-12-15T00:00:00Z",
                "redistribution_policy": "PUBLIC_OK",
            },
            {
                "destination_id": "00000000-0000-4000-8000-000000000002",
                "canonical_name": "Internal Restricted Site",
                "category": "CULTURE",
                "latitude": 16.062,
                "longitude": 108.228,
                "province_code": "48",
                "administrative_unit_id": None,
                "description": "Internal POI",
                "opening_hours_json": None,
                "estimated_ticket_price_vnd": None,
                "verification_status": "VERIFIED",
                "data_quality_score": 95,
                "primary_source": "INTERNAL_AUDIT",
                "primary_source_record_id": "int:1",
                "is_stale": False,
                "collected_at": "2026-12-15T00:00:00Z",
                "updated_at": "2026-12-15T00:00:00Z",
                "redistribution_policy": "INTERNAL_ONLY",
            },
        ]

    def _filtered_rows(self, sql: str, params: tuple[Any, ...]) -> list[dict[str, Any]]:
        rows = list(self.rows)
        if "<> 'INTERNAL_ONLY'" in sql or "!= 'INTERNAL_ONLY'" in sql:
            rows = [r for r in rows if r["redistribution_policy"] != "INTERNAL_ONLY"]
        if "WHERE d.id = %s::uuid" in sql and params:
            target_id = str(params[0])
            rows = [r for r in rows if r["destination_id"] == target_id]
        return rows

    def fetch_one(self, sql: str, params: tuple[Any, ...] = ()) -> dict[str, Any] | None:
        self.queries.append((sql, params))
        if "SELECT COUNT(*) AS cnt FROM destinations d" in sql:
            return {"cnt": len(self._filtered_rows(sql, params))}
        if "FROM destinations d" in sql:
            rows = self._filtered_rows(sql, params)
            if not rows:
                return None
            first = dict(rows[0])
            first["id"] = first["destination_id"]
            return first
        return None

    def fetch_all(self, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        self.queries.append((sql, params))
        if "FROM destinations d" in sql:
            rows = self._filtered_rows(sql, params)
            if "ST_Distance(" in sql:
                return [{**r, "distance_meters": 120.0} for r in rows]
            return rows
        return []


def _make_request(db: Any, redis_store: Any = None) -> SimpleNamespace:
    return SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(db=db, redis=redis_store, kafka=None)))


def test_bbox_spatial_predicate_and_validation() -> None:
    db = _RecordingDB()
    req = _make_request(db)
    res = search_destinations(
        req,
        bbox="108.1,15.9,108.3,16.1",
        _caller=AuthContext("PUBLIC"),
    )
    assert res["total"] == 1
    data_sql, data_params = next((s, p) for s, p in db.queries if "ORDER BY d.data_quality_score" in s)
    assert "ST_Intersects(d.location::geometry, ST_MakeEnvelope(%s, %s, %s, %s, 4326))" in data_sql
    assert (108.1, 15.9, 108.3, 16.1) == data_params[:4]

    for bad_bbox in ("bad", "108.3,15.9,108.1,16.1", "108,15,109", "181,15,182,16", "108,-95,109,16"):
        with pytest.raises(ProblemException) as exc_info:
            search_destinations(req, bbox=bad_bbox, _caller=AuthContext("PUBLIC"))
        assert exc_info.value.status == 400
        assert exc_info.value.error_code == "INVALID_BBOX"


def test_combined_spatial_and_attribute_filters() -> None:
    db = _RecordingDB()
    req = _make_request(db)
    search_destinations(
        req,
        q="Dragon",
        category="CULTURE",
        min_dq_score=80,
        bbox="108.1,15.9,108.3,16.1",
        lat=16.06,
        lng=108.22,
        radius_km=3.5,
        _caller=AuthContext("USER", str(uuid.uuid4()), "TRAVELER"),
    )
    data_sql, data_params = next((s, p) for s, p in db.queries if "ORDER BY d.data_quality_score" in s)
    assert "d.normalized_name ILIKE %s" in data_sql
    assert "d.category = %s" in data_sql
    assert "d.data_quality_score >= %s" in data_sql
    assert "ST_Intersects(d.location::geometry, ST_MakeEnvelope(%s, %s, %s, %s, 4326))" in data_sql
    assert "ST_DWithin(" in data_sql
    assert "COALESCE(d.redistribution_policy, 'PUBLIC_OK') <> 'INTERNAL_ONLY'" in data_sql
    assert 3500.0 in data_params

    with pytest.raises(ProblemException) as exc_info:
        search_destinations(req, lat=16.06, _caller=AuthContext("PUBLIC"))
    assert exc_info.value.status == 400
    assert exc_info.value.error_code == "INVALID_SPATIAL_QUERY"


def test_nearby_supports_bbox_only_radius_only_and_combined() -> None:
    db = _RecordingDB()
    req = _make_request(db)

    bbox_only = nearby_destinations(req, bbox="108.1,15.9,108.3,16.1", _caller=AuthContext("PUBLIC"))
    assert bbox_only["total"] == 1
    sql_bbox, _ = db.queries[-1]
    assert "ST_Intersects(d.location::geometry, ST_MakeEnvelope(%s, %s, %s, %s, 4326))" in sql_bbox
    assert "ST_DWithin(" not in sql_bbox

    both = nearby_destinations(
        req,
        lat=16.06,
        lng=108.22,
        radius_km=2.0,
        bbox="108.1,15.9,108.3,16.1",
        category="CULTURE",
        _caller=AuthContext("PUBLIC"),
    )
    assert both["total"] == 1
    sql_both, _ = db.queries[-1]
    assert "ST_DWithin(" in sql_both
    assert "ST_Intersects(d.location::geometry, ST_MakeEnvelope(%s, %s, %s, %s, 4326))" in sql_both
    assert "d.category = %s" in sql_both

    with pytest.raises(ProblemException) as exc_info:
        nearby_destinations(req, _caller=AuthContext("PUBLIC"))
    assert exc_info.value.status == 400
    assert exc_info.value.error_code == "INVALID_SPATIAL_QUERY"


@pytest.mark.parametrize(
    "caller",
    [
        None,
        AuthContext("PUBLIC"),
        AuthContext("USER", str(uuid.uuid4()), "TRAVELER"),
        AuthContext("USER", str(uuid.uuid4()), "TOUR_GUIDE"),
        AuthContext("B2B_CLIENT", client_id=str(uuid.uuid4()), tier="FREE"),
    ],
)
def test_non_admin_callers_never_receive_internal_only_pois(caller: AuthContext | None) -> None:
    db = _RecordingDB()
    req = _make_request(db)

    search_res = search_destinations(req, _caller=caller)
    assert [r["destination_id"] for r in search_res["items"]] == ["00000000-0000-4000-8000-000000000001"]

    nearby_res = nearby_destinations(req, lat=16.06, lng=108.22, _caller=caller)
    assert [r["destination_id"] for r in nearby_res["items"]] == ["00000000-0000-4000-8000-000000000001"]

    with pytest.raises(ProblemException) as detail_exc:
        get_destination_detail(uuid.UUID("00000000-0000-4000-8000-000000000002"), req, _caller=caller)
    assert detail_exc.value.status == 404

    with pytest.raises(ProblemException) as lineage_exc:
        get_destination_lineage(uuid.UUID("00000000-0000-4000-8000-000000000002"), req, _caller=caller)
    assert lineage_exc.value.status == 404


@pytest.mark.parametrize("role", ["ADMIN", "DATA_ADMIN"])
def test_admin_and_data_admin_can_access_internal_only_pois_and_cache_is_isolated(role: str) -> None:
    db = _RecordingDB()
    redis = _FakeRedis()
    req = _make_request(db, redis_store=redis)

    admin_caller = AuthContext("USER", str(uuid.uuid4()), role)
    public_caller = AuthContext("PUBLIC")

    admin_res = search_destinations(req, q="Site", _caller=admin_caller)
    assert len(admin_res["items"]) == 2
    assert any(r["redistribution_policy"] == "INTERNAL_ONLY" for r in admin_res["items"])
    assert any(k.startswith("gold:search:internal:") for k in redis.store)

    # Same query from public caller must NOT hit the admin cache key or leak INTERNAL_ONLY.
    public_res = search_destinations(req, q="Site", _caller=public_caller)
    assert len(public_res["items"]) == 1
    assert all(r["redistribution_policy"] != "INTERNAL_ONLY" for r in public_res["items"])
    assert any(k.startswith("gold:search:public:") for k in redis.store)

    detail = get_destination_detail(uuid.UUID("00000000-0000-4000-8000-000000000002"), req, _caller=admin_caller)
    assert detail["redistribution_policy"] == "INTERNAL_ONLY"
    lineage = get_destination_lineage(uuid.UUID("00000000-0000-4000-8000-000000000002"), req, _caller=admin_caller)
    assert lineage["destination_id"] == "00000000-0000-4000-8000-000000000002"


def test_http_route_nearby_bbox_and_policy_via_testclient() -> None:
    db = _RecordingDB()
    app = FastAPI()
    app.state.db = db
    app.state.redis = None
    app.state.kafka = None
    register_exception_handlers(app)
    app.include_router(dest_router.router)
    app.dependency_overrides[resolve_caller_context] = lambda: AuthContext("PUBLIC")
    app.dependency_overrides[require_authenticated_or_b2b] = lambda: AuthContext("USER", str(uuid.uuid4()), "TRAVELER")

    client = TestClient(app)
    resp = client.get("/api/v1/destinations/nearby", params={"bbox": "108.1,15.9,108.3,16.1"})
    assert resp.status_code == 200
    assert resp.json()["total"] == 1

    bad = client.get("/api/v1/destinations", params={"bbox": "invalid"})
    assert bad.status_code == 400
    assert bad.json()["error_code"] == "INVALID_BBOX"


def test_gold_serving_sync_propagates_strictest_redistribution_policy(monkeypatch: pytest.MonkeyPatch) -> None:
    dest_internal = str(uuid.uuid4())
    dest_attr = str(uuid.uuid4())
    dest_public = str(uuid.uuid4())
    now = datetime(2026, 12, 15, tzinfo=timezone.utc)

    release = {
        "release_id": "r" * 64,
        "source_snapshots": {"bronze.raw_poi_events": 11},
        "gold_snapshots": {"gold.dim_destination": 22},
        "evidence": {"dq": {"run_id": str(uuid.uuid4())}},
    }
    destinations = [
        {
            "destination_id": dest_internal,
            "canonical_name": "POI Internal",
            "normalized_name": "poi internal",
            "category": "CULTURE",
            "longitude": 108.2,
            "latitude": 16.0,
            "admin_unit_id": str(uuid.uuid4()),
            "province_code": "48",
            "verification_status": "VERIFIED",
            "data_quality_score": 90,
            "primary_source": "OSM",
            "primary_source_record_id": "osm:1",
            "updated_at": now,
        },
        {
            "destination_id": dest_attr,
            "canonical_name": "POI Attr",
            "normalized_name": "poi attr",
            "category": "CULTURE",
            "longitude": 108.21,
            "latitude": 16.01,
            "admin_unit_id": str(uuid.uuid4()),
            "province_code": "48",
            "verification_status": "VERIFIED",
            "data_quality_score": 85,
            "primary_source": "PORTAL",
            "primary_source_record_id": "portal:1",
            "updated_at": now,
        },
        {
            "destination_id": dest_public,
            "canonical_name": "POI Public",
            "normalized_name": "poi public",
            "category": "CULTURE",
            "longitude": 108.22,
            "latitude": 16.02,
            "admin_unit_id": str(uuid.uuid4()),
            "province_code": "48",
            "verification_status": "VERIFIED",
            "data_quality_score": 80,
            "primary_source": "WIKIDATA",
            "primary_source_record_id": "wd:1",
            "updated_at": now,
        },
    ]
    mappings = [
        {
            "destination_id": dest_internal,
            "source_name": "OSM",
            "source_record_id": "osm:1",
            "license_type": "ODbL",
            "ingestion_id": "ing-1",
            "payload_checksum": "chk-1",
            "collected_at": now,
        },
        {
            "destination_id": dest_internal,
            "source_name": "INTERNAL_AUDIT",
            "source_record_id": "int:1",
            "license_type": "INTERNAL",
            "ingestion_id": "ing-2",
            "payload_checksum": "chk-2",
            "collected_at": now,
        },
        {
            "destination_id": dest_attr,
            "source_name": "PORTAL",
            "source_record_id": "portal:1",
            "license_type": "CC-BY",
            "ingestion_id": "ing-3",
            "payload_checksum": "chk-3",
            "collected_at": now,
        },
        {
            "destination_id": dest_public,
            "source_name": "WIKIDATA",
            "source_record_id": "wd:1",
            "license_type": "CC0",
            "ingestion_id": "ing-4",
            "payload_checksum": "chk-4",
            "collected_at": now,
        },
    ]
    bronze_rows = [
        {"ingestion_id": "ing-1", "source_name": "OSM", "source_record_id": "osm:1", "payload_checksum": "chk-1"},
        {"ingestion_id": "ing-2", "source_name": "INTERNAL_AUDIT", "source_record_id": "int:1", "payload_checksum": "chk-2"},
        {"ingestion_id": "ing-3", "source_name": "PORTAL", "source_record_id": "portal:1", "payload_checksum": "chk-3"},
        {"ingestion_id": "ing-4", "source_name": "WIKIDATA", "source_record_id": "wd:1", "payload_checksum": "chk-4"},
    ]
    gold_rows = [{"destination_id": d["destination_id"], "canonical_name": d["canonical_name"]} for d in destinations]

    monkeypatch.setattr(serving, "load_release", lambda *args: release)
    monkeypatch.setattr(
        serving,
        "read_release_table",
        lambda cat, rel, table: {
            "silver.destinations": destinations,
            "silver.destination_aliases": [],
            "silver.destination_source_mappings": mappings,
            "gold.dim_destination": gold_rows,
            "bronze.raw_poi_events": bronze_rows,
        }[table],
    )
    monkeypatch.setattr(
        serving, "retry_cache_invalidations", lambda *args, **kwargs: {"attempted": 1, "pending": 0, "status": "SUCCESS"}
    )
    monkeypatch.setattr(serving, "sync_rag_embeddings", lambda *args, **kwargs: {"chunks_upserted": 0})

    inserted_dests: dict[str, tuple[Any, ...]] = {}

    class _Cursor:
        def __init__(self) -> None:
            self._rows: list[Any] = []

        def __enter__(self) -> "_Cursor":
            return self

        def __exit__(self, *args: Any) -> None:
            pass

        def execute(self, sql: str, params: tuple[Any, ...] = ()) -> None:
            if "FROM data_quality_runs" in sql:
                self._rows = [(True, False, "SUCCESS")]
            elif "FROM data_sources" in sql:
                self._rows = [
                    ("OSM", str(uuid.uuid4()), "PUBLIC_OK"),
                    ("PORTAL", str(uuid.uuid4()), "ATTRIBUTION_REQUIRED"),
                    ("WIKIDATA", str(uuid.uuid4()), "PUBLIC_OK"),
                    ("INTERNAL_AUDIT", str(uuid.uuid4()), "INTERNAL_ONLY"),
                ]
            elif "FROM destinations WHERE serving_active" in sql:
                self._rows = []
            elif "INSERT INTO destinations" in sql:
                inserted_dests[params[0]] = params
                self._rows = []
            else:
                self._rows = []

        def fetchone(self) -> Any:
            return self._rows[0] if self._rows else None

        def fetchall(self) -> list[Any]:
            return list(self._rows)

    class _Conn:
        def cursor(self) -> _Cursor:
            return _Cursor()

        def commit(self) -> None:
            pass

        def rollback(self) -> None:
            pass

    settings = SimpleNamespace(
        volume_anomaly_drop_threshold=0.2,
        freshness_sla_days=30,
        redis_url="redis://localhost:6379/0",
    )
    serving.sync_gold_to_postgis(_Conn(), settings, release_id=release["release_id"], catalog=object())

    assert inserted_dests[dest_internal][-1] == "INTERNAL_ONLY"
    assert inserted_dests[dest_attr][-1] == "ATTRIBUTION_REQUIRED"
    assert inserted_dests[dest_public][-1] == "PUBLIC_OK"
