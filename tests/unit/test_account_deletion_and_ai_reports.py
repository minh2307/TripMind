"""Store-review requirements: in-app account deletion and AI answer reports."""

from __future__ import annotations

import json
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.core.security import hash_password
from app.main import create_app
from tests.unit.auth_helpers import FakeSecurityRedis

ME_PATH = "/api/v1/auth/me"
REPORT_PATH = "/api/v1/ai/answer-reports"
PASSWORD = "example-password"


class FakeCursor:
    def __init__(self, db) -> None:
        self.db = db

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False

    def execute(self, sql, params=()):
        self.db.statements.append((" ".join(sql.split()), params))
        if sql.strip().startswith("DELETE FROM users"):
            self.db.user = None


class FakeConnection:
    def __init__(self, db) -> None:
        self.db = db

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False

    def cursor(self):
        return FakeCursor(self.db)


class FakeDB:
    def __init__(self, password_hash: str, role: str) -> None:
        self.user = {
            "id": str(uuid4()),
            "password_hash": password_hash,
            "display_name": "Example",
            "system_role": role,
            "status": "ACTIVE",
        }
        self.statements: list[tuple[str, tuple]] = []

    def fetch_one(self, query, params=()):
        if "FROM users" in query and self.user:
            return self.user.copy()
        return None

    def fetch_all(self, *_args):
        return []

    def connection(self):
        return FakeConnection(self)

    def execute(self, sql, params=()):
        self.statements.append((" ".join(sql.split()), params))
        return 1


@pytest.fixture(scope="module")
def password_hash():
    return hash_password(PASSWORD)


def make_api(password_hash: str, role: str = "TRAVELER"):
    get_settings.cache_clear()
    app = create_app()
    app.state.db = FakeDB(password_hash, role)
    app.state.redis = FakeSecurityRedis()
    client = TestClient(app)
    login = client.post(
        "/api/v1/auth/login", json={"email": "example@example.org", "password": PASSWORD}
    )
    assert login.status_code == 200
    return client, app.state.db, {"Authorization": f"Bearer {login.json()['access_token']}"}


def delete_account(client, headers, password=PASSWORD):
    return client.request("DELETE", ME_PATH, headers=headers, json={"password": password})


def test_account_deletion_removes_personal_data_then_the_account(password_hash):
    client, db, headers = make_api(password_hash)
    user_id = db.user["id"]

    response = delete_account(client, headers)

    assert response.status_code == 204
    executed = [sql for sql, _ in db.statements]
    assert executed[-1].startswith("DELETE FROM users WHERE id")
    # Rows that reference the user without a cascade must go first, or Postgres rejects the delete.
    for table in ("trip_group_expenses", "budget_items", "agent_conversations", "demo_trips"):
        position = next(i for i, sql in enumerate(executed) if sql.startswith(f"DELETE FROM {table}"))
        assert position < len(executed) - 1
    assert any(sql.startswith("UPDATE llm_usage_metrics SET user_id = NULL") for sql in executed)
    assert all(user_id in params for sql, params in db.statements if sql.startswith("DELETE"))
    assert client.get(ME_PATH, headers=headers).status_code == 401


def test_account_deletion_requires_the_current_password(password_hash):
    client, db, headers = make_api(password_hash)

    response = delete_account(client, headers, password="wrong-password")

    assert response.status_code == 403
    assert response.json()["error_code"] == "PASSWORD_CONFIRMATION_FAILED"
    assert db.statements == []
    assert client.get(ME_PATH, headers=headers).status_code == 200


def test_account_deletion_requires_a_session(password_hash):
    client, db, _headers = make_api(password_hash)

    assert client.request("DELETE", ME_PATH, json={"password": PASSWORD}).status_code == 401
    assert db.statements == []


@pytest.mark.parametrize("role", ["ADMIN", "DATA_ADMIN", "B2B_ANALYST"])
def test_operator_accounts_cannot_be_self_deleted(password_hash, role):
    client, db, headers = make_api(password_hash, role)

    response = delete_account(client, headers)

    assert response.status_code == 409
    assert response.json()["error_code"] == "ACCOUNT_DELETION_NOT_SELF_SERVICE"
    assert db.statements == []


def test_ai_answer_report_is_stored_without_contact_details(password_hash):
    client, db, headers = make_api(password_hash)

    response = client.post(REPORT_PATH, headers=headers, json={
        "reason": "INACCURATE",
        "question": "Quán ăn ở Đà Nẵng? Gọi tôi 0912345678",
        "answer": "Liên hệ someone@example.org để đặt bàn.",
        "note": "Giờ mở cửa sai",
    })

    assert response.status_code == 202
    assert response.json()["status"] == "RECEIVED"
    (sql, params), = db.statements
    assert sql.startswith("INSERT INTO audit_logs")
    stored = json.dumps(params, ensure_ascii=False, default=str)
    assert "AI_ANSWER_REPORTED" in stored and "INACCURATE" in stored
    assert "0912345678" not in stored and "someone@example.org" not in stored
    assert db.user["id"] not in stored


def test_ai_answer_report_validates_reason_and_session(password_hash):
    client, db, headers = make_api(password_hash)
    body = {"reason": "INACCURATE", "question": "Hỏi gì đó", "answer": "Trả lời"}

    assert client.post(REPORT_PATH, json=body).status_code == 401
    assert client.post(REPORT_PATH, headers=headers, json={**body, "reason": "SPAM"}).status_code == 400
    assert db.statements == []
