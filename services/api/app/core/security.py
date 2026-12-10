"""Authentication, JWT tokens, B2B API Key hashing, and Redis rate limiting."""

from __future__ import annotations

import hashlib
import secrets
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

import bcrypt
import jwt
from fastapi import Depends, Header, Request

from app.core.config import Settings, get_settings
from app.core.errors import ProblemException


@dataclass(frozen=True)
class AuthContext:
    """Resolved caller identity (JWT user, B2B API key, or anonymous)."""

    actor_type: str  # "USER" | "B2B_CLIENT" | "PUBLIC"
    user_id: str | None = None
    role: str | None = None
    client_id: str | None = None
    tier: str | None = None


def hash_password(password: str) -> str:
    """Hash a plaintext password using bcrypt."""
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    """Verify plaintext password against bcrypt hash."""
    if not password_hash:
        return False
    return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))


def hash_api_key(raw_key: str) -> str:
    """Return SHA-256 hex digest of an API key or share token."""
    return hashlib.sha256(raw_key.encode("utf-8")).hexdigest()


def generate_api_key() -> tuple[str, str]:
    """Generate a plaintext B2B API key and its SHA-256 hash."""
    raw = f"tm_live_{secrets.token_urlsafe(24)}"
    return raw, hash_api_key(raw)


def create_access_token(
    user_id: str,
    role: str,
    settings: Settings,
    expires_minutes: int | None = None,
) -> str:
    """Create signed JWT access token without embedding PII such as email."""
    now = datetime.now(timezone.utc)
    exp = now + timedelta(minutes=expires_minutes or settings.jwt_expire_minutes)
    payload = {
        "sub": user_id,
        "role": role,
        "iat": int(now.timestamp()),
        "exp": int(exp.timestamp()),
        "type": "access",
    }
    return jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str, settings: Settings) -> dict[str, Any]:
    """Decode and validate a JWT access token."""
    try:
        return jwt.decode(token, settings.jwt_secret_key, algorithms=[settings.jwt_algorithm])
    except jwt.PyJWTError as exc:
        raise ProblemException(
            status=401,
            title="Unauthorized",
            error_code="INVALID_TOKEN",
            detail=f"Invalid or expired bearer token: {exc}",
        ) from exc


def get_current_user(
    authorization: str | None = Header(default=None),
    settings: Settings = Depends(get_settings),
) -> AuthContext:
    """Require valid Bearer JWT token."""
    if not authorization or not authorization.startswith("Bearer "):
        raise ProblemException(
            status=401,
            title="Unauthorized",
            error_code="MISSING_BEARER_TOKEN",
            detail="Authorization Bearer token is required.",
        )
    token = authorization.split(" ", 1)[1].strip()
    claims = decode_access_token(token, settings)
    return AuthContext(
        actor_type="USER",
        user_id=str(claims["sub"]),
        role=str(claims.get("role", "DEMO_USER")),
    )


def require_admin(user: AuthContext = Depends(get_current_user)) -> AuthContext:
    """Require ADMIN or DATA_ADMIN role."""
    if user.role not in {"DATA_ADMIN", "ADMIN"}:
        raise ProblemException(
            status=403,
            title="Forbidden",
            error_code="ADMIN_ROLE_REQUIRED",
            detail="ADMIN or DATA_ADMIN role is required for this operation.",
        )
    return user


def require_tour_guide(user: AuthContext = Depends(get_current_user)) -> AuthContext:
    """Require TOUR_GUIDE (or ADMIN/DATA_ADMIN) role."""
    if user.role not in {"TOUR_GUIDE", "ADMIN", "DATA_ADMIN"}:
        raise ProblemException(
            status=403,
            title="Forbidden",
            error_code="TOUR_GUIDE_ROLE_REQUIRED",
            detail="TOUR_GUIDE role is required for this operation.",
        )
    return user


def get_optional_user(
    authorization: str | None = Header(default=None),
    settings: Settings = Depends(get_settings),
) -> AuthContext | None:
    """Resolve Bearer JWT if provided, otherwise return None for anonymous callers."""
    if not authorization or not authorization.startswith("Bearer "):
        return None
    token = authorization.split(" ", 1)[1].strip()
    claims = decode_access_token(token, settings)
    return AuthContext(
        actor_type="USER",
        user_id=str(claims["sub"]),
        role=str(claims.get("role", "TRAVELER")),
    )


def _check_rate_limit(redis_store: Any, key_hash: str, limit_rpm: int) -> None:
    """Enforce per-minute B2B sliding-window rate limit in Redis."""
    if redis_store is None:
        return
    rl_key = f"b2b:ratelimit:{key_hash}"
    current_count = redis_store.sliding_window_incr(rl_key, window_seconds=60)
    if current_count > limit_rpm:
        raise ProblemException(
            status=429,
            title="Too Many Requests",
            error_code="RATE_LIMIT_EXCEEDED",
            detail=f"API key rate limit ({limit_rpm} req/min) exceeded.",
        )


def resolve_caller_context(
    request: Request,
    authorization: str | None = Header(default=None),
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
    settings: Settings = Depends(get_settings),
) -> AuthContext:
    """Allow Public, Bearer JWT, or active X-API-Key (with Redis rate limiting)."""
    if authorization and authorization.startswith("Bearer "):
        token = authorization.split(" ", 1)[1].strip()
        claims = decode_access_token(token, settings)
        return AuthContext(
            actor_type="USER",
            user_id=str(claims["sub"]),
            role=str(claims.get("role", "DEMO_USER")),
        )

    if x_api_key:
        key_hash = hash_api_key(x_api_key.strip())
        redis_store = getattr(request.app.state, "redis", None)
        db = getattr(request.app.state, "db", None)

        client = redis_store.get_json(f"b2b:apikey:{key_hash}") if redis_store else None
        if client is None and db is not None:
            client = db.fetch_one(
                """
                SELECT id::text AS id, client_name, tier, rate_limit_rpm, is_active, revoked_at
                FROM api_clients
                WHERE key_hash = %s
                """,
                (key_hash,),
            )
            if client and client.get("is_active") and client.get("revoked_at") is None and redis_store:
                redis_store.set_json(
                    f"b2b:apikey:{key_hash}",
                    {
                        "id": client["id"],
                        "tier": client["tier"],
                        "rate_limit_rpm": int(client["rate_limit_rpm"]),
                    },
                    ttl_seconds=300,
                )

        if not client or client.get("revoked_at") is not None or client.get("is_active") is False:
            raise ProblemException(
                status=401,
                title="Unauthorized",
                error_code="INVALID_OR_REVOKED_API_KEY",
                detail="Provided X-API-Key is invalid or has been revoked.",
            )

        _check_rate_limit(redis_store, key_hash, int(client["rate_limit_rpm"]))
        return AuthContext(
            actor_type="B2B_CLIENT",
            client_id=str(client["id"]),
            tier=str(client["tier"]),
        )

    return AuthContext(actor_type="PUBLIC")


def require_authenticated_or_b2b(
    ctx: AuthContext = Depends(resolve_caller_context),
) -> AuthContext:
    """Require either Bearer JWT or valid X-API-Key."""
    if ctx.actor_type == "PUBLIC":
        raise ProblemException(
            status=401,
            title="Unauthorized",
            error_code="AUTHENTICATION_REQUIRED",
            detail="Bearer JWT or X-API-Key is required.",
        )
    return ctx
