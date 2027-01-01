"""Regression for planner ownership/quota and token-only public live reads."""
from contextlib import contextmanager
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from app.core.errors import ProblemException, register_exception_handlers
from app.core.security import AuthContext, get_current_user
from app.modules.demo_ai import router as planner
from app.modules.guide_affiliate.router import router as guide_router
from app.modules.trips.router import _upsert_latest_draft_snapshot


class DB:
    def __init__(self):
        self.owner = str(uuid4())
        self.trip = str(uuid4())
        self.live = str(uuid4())
        self.expired = False
        self.revoked = False
        self.calls = []
        self.drafts = 0
        self.locked = False
        self.insert_locks = []

    def fetch_one(self, sql, params=()):
        self.calls.append(sql)
        if "FROM demo_trips" in sql:
            return {"id": self.trip, "owner_user_id": self.owner}
        if "COUNT(*)" in sql:
            return {"cnt": self.drafts}
        if "FROM demo_itinerary_drafts" in sql and self.drafts:
            return {"id": "latest-draft"}
        if "SUM(estimated_cost_usd)" in sql:
            return {"total_usd": 0}
        if "itinerary_clones_and_live" in sql:
            saved = {"checklist_json": [{"label": "Mang vé", "done": False}], "meeting_reminder_text": "Đến sớm 10 phút",
                     "meeting_reminder_at": "2027-01-02T07:00:00+07:00"}
            return {"id": self.live, "creator_guide_id": self.owner,
                    **{column: value for column, value in saved.items() if column in sql},
                    **({} if "share_token_hash" in sql else {"owner_user_id": self.owner}),
                    "is_expired": self.expired, "share_revoked_at": "revoked" if self.revoked else None}
        return None

    def execute(self, sql, params=()):
        self.calls.append(sql)
        if "INSERT INTO demo_itinerary_drafts" in sql:
            self.insert_locks.append(self.locked)
            self.drafts += 1
        return 1

    def execute_returning(self, sql, params=()):
        self.execute(sql, params)
        return {"id": "latest-draft"}

    @contextmanager
    def connection(self):
        db = self
        class Cursor:
            def __enter__(self): return self
            def __exit__(self, *args): pass
            def execute(self, sql, params=()):
                if "FOR UPDATE" in sql:
                    db.locked = True
                self.result = db.fetch_one(sql, params) if sql.lstrip().startswith("SELECT") else db.execute_returning(sql, params) if "RETURNING" in sql else db.execute(sql, params)
            def fetchone(self): return self.result
        yield SimpleNamespace(cursor=Cursor, commit=lambda: None)
        self.locked = False


@pytest.fixture
def app_db(monkeypatch):
    db = DB()
    class Tools:
        def __init__(self, **kwargs): pass
        def resolve_admin_unit(self, text): return {"id": str(uuid4()), "unit_code": "01", "name": "Hà Nội"}
        def search_gold_destinations(self, **kwargs):
            return [{"destination_id": str(uuid4()), "primary_source": "OSM", "updated_at": "2026-12-15T00:00:00Z"}]
        def validate_itinerary(self, ids): return True
    monkeypatch.setattr(planner, "GroundedTravelTools", Tools)
    app = FastAPI()
    app.state.db = db
    register_exception_handlers(app)
    app.include_router(planner.router)
    app.include_router(guide_router)
    def identity(request: Request):
        actor = request.headers.get("test-actor")
        if not actor:
            raise ProblemException(401, "Unauthorized", "MISSING_BEARER_TOKEN", "Token required")
        return AuthContext("USER", actor, request.headers.get("test-role", "TRAVELER"))
    app.dependency_overrides[get_current_user] = identity
    return TestClient(app), db


def test_planner_cannot_fill_other_users_draft_quota(app_db):
    client, db = app_db
    response = client.post("/api/v1/demo/agent/plan", headers={"test-actor": str(uuid4())},
                           json={"trip_id": db.trip, "prompt": "Hanoi"})
    assert response.status_code == 403
    assert db.drafts == 0
    assert not any("llm_usage_metrics" in sql for sql in db.calls)


def test_planner_serializes_quota_check_and_insert(app_db):
    client, db = app_db
    for _ in range(2):
        response = client.post("/api/v1/demo/agent/plan", headers={"test-actor": db.owner},
                               json={"trip_id": db.trip, "prompt": "Hanoi"})
        assert response.status_code == 200
    response = client.post("/api/v1/demo/agent/plan", headers={"test-actor": db.owner},
                           json={"trip_id": db.trip, "prompt": "Hanoi"})
    assert response.status_code == 409
    assert db.drafts == 2
    assert all(db.insert_locks), "quota check and INSERT must hold the trip lock"


def test_live_uuid_requires_auth_and_ownership(app_db):
    client, db = app_db
    url = f"/api/v1/guide/live-itineraries/{db.live}"
    assert client.get(url).status_code == 401
    assert client.get(url, headers={"test-actor": str(uuid4())}).status_code == 403
    assert client.get(url, headers={"test-actor": db.owner}).status_code == 200
    assert client.get(url, headers={"test-actor": str(uuid4()), "test-role": "ADMIN"}).status_code == 200


def test_guide_reopening_a_live_trip_gets_its_checklist_and_reminder(app_db):
    """The studio sends these fields back on every save, so a missing one would erase what was stored."""
    client, db = app_db
    record = client.get(f"/api/v1/guide/live-itineraries/{db.live}", headers={"test-actor": db.owner}).json()
    assert record["checklist_json"] == [{"label": "Mang vé", "done": False}]
    assert record["meeting_reminder_text"] == "Đến sớm 10 phút"
    assert record["meeting_reminder_at"] == "2027-01-02T07:00:00+07:00"


@pytest.mark.parametrize("state", ["expired", "revoked"])
def test_live_share_expired_or_revoked_is_gone(app_db, state):
    client, db = app_db
    setattr(db, state, True)
    response = client.get("/api/v1/guide/live-shared/test-share-token")
    assert response.status_code == 410


def test_live_token_read_is_public_and_does_not_expose_owner(app_db):
    client, _ = app_db
    response = client.get("/api/v1/guide/live-shared/test-share-token")
    assert response.status_code == 200
    assert response.json()["read_only"] is True
    assert "owner_user_id" not in response.json()


def test_share_creation_uses_the_same_quota_lock_as_planner():
    db = DB()
    assert _upsert_latest_draft_snapshot(db, db.trip, {}, True) == "latest-draft"
    assert _upsert_latest_draft_snapshot(db, db.trip, {}, True) == "latest-draft"
    assert db.drafts == 1
    assert all(db.insert_locks), "all draft creators must serialize on the trip row"
