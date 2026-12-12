"""Exercise JWT sessions and rate limiting on the API entrypoints."""

from __future__ import annotations

from collections import Counter
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from redis.exceptions import ConnectionError

from app.core.config import Settings, get_settings
from app.core.security import create_access_token, decode_access_token, hash_api_key, hash_password
from app.main import create_app


class FakeRedis:
    def __init__(self) -> None:
        self.values = {}
        self.ttls = {}
        self.counts = Counter()
        self.available = True

    def _check_available(self) -> None:
        if not self.available:
            raise ConnectionError("private connection details")

    def set_json(self, key, value, ttl_seconds):
        self._check_available()
        self.values[key] = value
        self.ttls[key] = ttl_seconds

    def get_json(self, key):
        self._check_available()
        return self.values.get(key)

    def delete(self, key):
        self._check_available()
        self.values.pop(key, None)

    def sliding_window_incr(self, key, window_seconds=60):
        self._check_available()
        assert window_seconds == 60
        self.counts[key] += 1
        return self.counts[key]

    def incr_with_ttl(self, key, ttl_seconds):
        self._check_available()
        assert ttl_seconds == 60
        self.counts[key] += 1
        return self.counts[key]


@pytest.fixture(scope="module")
def test_password_hash():
    return hash_password("example-password")


class FakeDB:
    def __init__(self, password_hash) -> None:
        self.user = {
            "id": str(uuid4()),
            "password_hash": password_hash,
            "display_name": "Example",
            "system_role": "TOUR_GUIDE",
            "status": "ACTIVE",
        }
        self.client = {
            "id": str(uuid4()),
            "tier": "STANDARD",
            "rate_limit_rpm": 2,
            "is_active": True,
            "revoked_at": None,
        }

    def fetch_one(self, query, params):
        if "FROM api_clients" in query and params == (hash_api_key("example-api-key"),):
            return self.client.copy()
        if "FROM users" in query:
            if params == ("example@example.org",) or params == (self.user["id"],):
                if "LEFT JOIN guide_profiles" in query:
                    return {"id": self.user["id"], "role": self.user["system_role"]}
                return self.user.copy()
        return None

    def fetch_all(self, *_args):
        return []


AUTH_PATH = "/api/v1/auth"
ME_PATH = f"{AUTH_PATH}/me"
PUBLIC_PATH = "/api/v1/admin-units"
OPTIONAL_PATH = f"/api/v1/affiliate/redirect?partner_id={uuid4()}"
FEEDBACK_PATH = f"/api/v1/destinations/{uuid4()}/feedback"
LOGIN_BODY = {"email": "example@example.org", "password": "example-password"}


@pytest.fixture
def api(monkeypatch, test_password_hash):
    for setting in ("LOGIN", "SIGNUP", "FEEDBACK", "PUBLIC", "BEARER"):
        monkeypatch.setenv(f"{setting}_RATE_LIMIT_RPM", "2")
    get_settings.cache_clear()
    app = create_app()
    app.state.db = FakeDB(test_password_hash)
    app.state.redis = FakeRedis()

    async def client_app(scope, receive, send):
        await app({**scope, "client": ("198.51.100.29", 5000)}, receive, send)

    try:
        yield TestClient(client_app), app.state.db, app.state.redis
    finally:
        get_settings.cache_clear()


def login(client):
    response = client.post(f"{AUTH_PATH}/login", json=LOGIN_BODY)
    assert response.status_code == 200
    token = response.json()["access_token"]
    return token, {"Authorization": f"Bearer {token}"}


def test_login_registers_unique_sessions_and_logout_revokes_only_current_session(api):
    client, db, store = api
    token, headers = login(client)
    other, other_headers = login(client)
    claims = decode_access_token(token, get_settings())
    assert claims["jti"] != decode_access_token(other, get_settings())["jti"]
    key = f"auth:session:{claims['jti']}"
    assert store.values[key] == {"user_id": db.user["id"], "role": "TOUR_GUIDE"}
    assert store.ttls[key] == claims["exp"] - claims["iat"]
    assert client.post(f"{AUTH_PATH}/logout", headers=headers).status_code == 204
    assert key not in store.values
    assert client.get(ME_PATH, headers=headers).status_code == 401
    assert client.get(ME_PATH, headers=other_headers).status_code == 200


def test_signup_registers_session_before_committing_account(api):
    client, db, store = api
    db.connection = MagicMock()
    connection = db.connection.return_value.__enter__.return_value
    def commit():
        assert len(store.values) == 1

    connection.commit.side_effect = commit
    response = client.post(f"{AUTH_PATH}/register", json={
        **LOGIN_BODY, "email": "new@example.org", "display_name": "New Guide", "role": "TOUR_GUIDE",
    })
    assert response.status_code == 201
    connection.commit.assert_called_once()
    result = response.json()
    claims = decode_access_token(result["access_token"], get_settings())
    assert store.values[f"auth:session:{claims['jti']}"] == {
        "user_id": result["user"]["id"], "role": "TOUR_GUIDE",
    }


@pytest.mark.parametrize("path", [ME_PATH, PUBLIC_PATH, OPTIONAL_PATH])
@pytest.mark.parametrize("change", ["revoked", "suspended", "role", "redis", "never-issued"])
def test_bearer_resolvers_check_current_session_and_role(api, path, change):
    client, db, store = api
    token, headers = login(client)
    if change == "revoked":
        store.values.clear()
    elif change == "suspended":
        db.user["status"] = "LOCKED"
    elif change == "role":
        db.user["system_role"] = "TRAVELER"
    elif change == "redis":
        store.available = False
    elif change == "never-issued":
        token = create_access_token(db.user["id"], db.user["system_role"], get_settings())
        headers = {"Authorization": f"Bearer {token}"}

    response = client.get(path, headers=headers)
    assert response.status_code == (503 if change == "redis" else 401)
    assert "private connection details" not in response.text


def test_protected_write_fails_closed_during_redis_outage(api):
    client, _db, store = api
    token, headers = login(client)
    claims = decode_access_token(token, get_settings())
    store.available = False
    response = client.post(f"{AUTH_PATH}/logout", headers=headers)
    assert response.status_code == 503
    assert response.json()["error_code"] == "SECURITY_STORE_UNAVAILABLE"
    assert f"auth:session:{claims['jti']}" in store.values


@pytest.mark.parametrize("role", ["TRAVELER", "TOUR_GUIDE", "ADMIN"])
def test_active_roles_and_public_guest(api, role):
    client, db, _store = api
    db.user["system_role"] = role
    _, headers = login(client)
    assert client.get(ME_PATH, headers=headers).json()["role"] == role
    assert client.get(PUBLIC_PATH).status_code == 200
    assert client.get("/api/v1/b2b/api-keys", headers=headers).status_code == (200 if role == "ADMIN" else 403)


@pytest.mark.parametrize(
    ("method", "path", "payload", "expected"),
    [
        ("POST", f"{AUTH_PATH}/login", {**LOGIN_BODY, "password": "incorrect-password"}, 401),
        ("POST", f"{AUTH_PATH}/register", {**LOGIN_BODY, "display_name": "Example"}, 409),
        ("POST", FEEDBACK_PATH, {"issue_type": "WRONG_HOURS"}, 202),
        ("GET", PUBLIC_PATH, None, 200),
    ],
)
def test_ip_rate_limits_include_failed_auth_and_feedback(api, method, path, payload, expected, caplog):
    client, _db, store = api
    for _ in range(2):
        assert client.request(method, path, json=payload).status_code == expected
    response = client.request(method, path, json=payload, headers={"X-Forwarded-For": "203.0.113.8"})
    assert response.status_code == 429
    assert response.json()["error_code"] == "RATE_LIMIT_EXCEEDED"
    assert all("198.51.100.29" not in key for key in store.counts)
    assert "198.51.100.29" not in caplog.text


def test_bearer_rate_limit_uses_actor_across_sessions_and_api_routes(api):
    client, _db, _store = api
    _, first = login(client)
    _, second = login(client)
    assert client.get(ME_PATH, headers=first).status_code == 200
    assert client.get(PUBLIC_PATH, headers=second).status_code == 200
    assert client.get(ME_PATH, headers=second).status_code == 429
    assert client.get(PUBLIC_PATH).status_code == 200


def test_b2b_preserves_client_rate_limit(api):
    client, _db, _store = api
    headers = {"X-API-Key": "example-api-key"}
    assert client.get(PUBLIC_PATH, headers=headers).status_code == 200
    assert client.get(PUBLIC_PATH, headers=headers).status_code == 200
    assert client.get(PUBLIC_PATH, headers=headers).status_code == 429
    assert client.get(PUBLIC_PATH).status_code == 200


def test_production_rejects_defaults_and_hides_invalid_credentials(monkeypatch):
    monkeypatch.delenv("JWT_SECRET_KEY", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("MINIO_ROOT_USER", raising=False)
    monkeypatch.delenv("MINIO_ROOT_PASSWORD", raising=False)
    with pytest.raises(ValidationError, match="Production") as caught:
        Settings(_env_file=None, environment="production", jwt_secret_key="private-short-value")
    assert "private-short-value" not in str(caught.value)


def test_dotenv_production_requires_credentials_from_runtime_sources(monkeypatch, tmp_path):
    runtime_values = {
        "JWT_SECRET_KEY": "test-only-jwt-secret-with-at-least-32-bytes",
        "DATABASE_URL": "postgresql://prod:non-dev-pass@db/tripmind",
        "MINIO_ROOT_USER": "test-storage-user",
        "MINIO_ROOT_PASSWORD": "test-storage-password",
    }
    monkeypatch.delenv("ENVIRONMENT", raising=False)
    for key in runtime_values:
        monkeypatch.delenv(key, raising=False)
    env_file = tmp_path / ".env"
    env_file.write_text("ENVIRONMENT=production\nPUBLIC_RATE_LIMIT_RPM=321\n" + "\n".join(
        f"{key}={value}" for key, value in runtime_values.items()
    ))

    with pytest.raises(ValidationError, match="Production requires explicit credentials"):
        Settings(_env_file=env_file)

    for key, value in runtime_values.items():
        monkeypatch.setenv(key, value)
    settings = Settings(_env_file=env_file)
    assert settings.environment == "production"
    assert settings.public_rate_limit_rpm == 321
