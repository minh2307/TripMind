"""CORS must wrap middleware-generated authentication/rate-limit responses."""
import pytest
from fastapi.testclient import TestClient
from redis.exceptions import ConnectionError

from app.core.config import Settings
from app import main
from auth_helpers import FakeSecurityRedis


@pytest.mark.parametrize("status", [401, 429, 503])
def test_security_failures_keep_cors_and_trace_headers(monkeypatch, status):
    settings = Settings(_env_file=None, public_rate_limit_rpm=1)
    monkeypatch.setattr(main, "get_settings", lambda: settings)
    app = main.create_app()
    app.state.redis = FakeSecurityRedis()
    headers = {"Origin": "http://localhost:3000"}
    client = TestClient(app)
    if status == 401:
        headers["Authorization"] = "Bearer invalid"
    elif status == 429:
        app.state.redis.counts["unused"] = 1
        assert client.get("/api/v1/unknown", headers=headers).status_code == 404
    else:
        def unavailable(*args, **kwargs):
            raise ConnectionError("private endpoint")
        app.state.redis.incr_with_ttl = unavailable
    response = client.get("/api/v1/unknown", headers=headers)
    assert response.status_code == status
    assert response.headers["access-control-allow-origin"] == headers["Origin"]
    assert response.headers["x-trace-id"] == response.json()["trace_id"]
