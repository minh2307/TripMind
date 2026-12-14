"""Explicit Redis sessions/current users for API tests using fake infrastructure."""
from collections import Counter

from app.core.config import get_settings
from app.core.security import issue_access_token


class FakeSecurityRedis:
    def __init__(self):
        self.values = {}
        self.counts = Counter()

    def ping(self):
        return True

    def get_json(self, key):
        return self.values.get(key)

    def set_json(self, key, value, ttl_seconds=60):
        self.values[key] = value

    def delete(self, key):
        self.values.pop(key, None)

    def incr_with_ttl(self, key, ttl_seconds=60):
        self.counts[key] += 1
        return self.counts[key]


def issue_test_token(app, user_id, role):
    if not hasattr(app.state, "redis") or not hasattr(app.state.redis, "incr_with_ttl"):
        app.state.redis = FakeSecurityRedis()
    db = app.state.db
    if not hasattr(db, "auth_users"):
        db.auth_users = {}
        original_fetch = db.fetch_one

        def fetch_one(sql, params=()):
            if "SELECT system_role, status FROM users" in sql:
                return db.auth_users.get(params[0])
            return original_fetch(sql, params)
        db.fetch_one = fetch_one
    db.auth_users[user_id] = {"system_role": role, "status": "ACTIVE"}
    return issue_access_token(user_id, role, get_settings(), app.state.redis)
