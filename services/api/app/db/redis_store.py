"""Redis cache and rate-limit helper."""

from __future__ import annotations

import json
import time
import uuid
from typing import Any

import redis


class RedisStore:
    """Wrapper over Redis client with JSON helpers and pattern invalidation."""

    def __init__(self, url: str) -> None:
        self._url = url
        self._client: redis.Redis | None = None

    def connect(self) -> None:
        if self._client is None:
            self._client = redis.Redis.from_url(
                self._url,
                decode_responses=True,
                socket_connect_timeout=2.0,
                socket_timeout=2.0,
            )

    def close(self) -> None:
        if self._client is not None:
            self._client.close()
            self._client = None

    def ping(self) -> bool:
        try:
            self.connect()
            assert self._client is not None
            return bool(self._client.ping())
        except Exception:
            return False

    def get_json(self, key: str) -> Any | None:
        self.connect()
        assert self._client is not None
        raw = self._client.get(key)
        return json.loads(raw) if raw is not None else None

    def set_json(self, key: str, value: Any, ttl_seconds: int = 120) -> None:
        self.connect()
        assert self._client is not None
        self._client.setex(key, ttl_seconds, json.dumps(value, default=str))

    def get_str(self, key: str) -> str | None:
        self.connect()
        assert self._client is not None
        raw = self._client.get(key)
        if raw is None:
            return None
        return raw.decode("utf-8") if isinstance(raw, bytes) else str(raw)

    def set_str(self, key: str, value: str, ttl_seconds: int | None = None, *, nx: bool = False) -> bool:
        self.connect()
        assert self._client is not None
        result = self._client.set(key, value, ex=ttl_seconds, nx=nx)
        return bool(result) if nx else True

    def delete(self, *keys: str) -> None:
        if not keys:
            return
        self.connect()
        assert self._client is not None
        self._client.delete(*keys)

    def delete_prefix(self, prefix: str) -> int:
        self.connect()
        assert self._client is not None
        keys = list(self._client.scan_iter(match=f"{prefix}*"))
        if keys:
            return int(self._client.delete(*keys))
        return 0

    def incr_with_ttl(self, key: str, ttl_seconds: int) -> int:
        self.connect()
        assert self._client is not None
        pipe = self._client.pipeline()
        pipe.incr(key)
        pipe.expire(key, ttl_seconds, nx=True)
        val, _ = pipe.execute()
        return int(val)

    def sliding_window_incr(self, key: str, window_seconds: int = 60) -> int:
        """Record a request timestamp in a Redis sorted set and return count within sliding window."""
        self.connect()
        assert self._client is not None
        now = time.time()
        cutoff = now - float(window_seconds)
        member = f"{now:.6f}:{uuid.uuid4().hex[:8]}"
        pipe = self._client.pipeline()
        pipe.zremrangebyscore(key, 0, cutoff)
        pipe.zadd(key, {member: now})
        pipe.zcard(key)
        pipe.expire(key, window_seconds + 5)
        _, _, count, _ = pipe.execute()
        return int(count)
