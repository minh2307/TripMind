"""Authentication, JWT tokens, B2B API Key hashing, and Redis rate limiting."""

from __future__ import annotations

import hashlib
import hmac
import secrets
import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from json import JSONDecodeError
from typing import Any

import bcrypt
import jwt
from fastapi import Depends, Header, Request
from redis.exceptions import RedisError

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
    session_id: str | None = None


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
    """Sign access claims. A token only works after its session is registered."""
    now = datetime.now(timezone.utc)
    exp = now + timedelta(minutes=expires_minutes or settings.jwt_expire_minutes)
    payload = {
        "sub": user_id,
        "role": role,
        "iat": int(now.timestamp()),
        "exp": int(exp.timestamp()),
        "jti": str(uuid.uuid4()),
        "type": "access",
    }
    return jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str, settings: Settings) -> dict[str, Any]:
    """Decode and validate a JWT access token."""
    try:
        claims = jwt.decode(
            token,
            settings.jwt_secret_key,
            algorithms=[settings.jwt_algorithm],
            options={"require": ["sub", "role", "jti", "type", "iat", "exp"]},
        )
        uuid.UUID(claims["sub"])
        uuid.UUID(claims["jti"])
        if claims["type"] == "access" and isinstance(claims["role"], str) and claims["role"]:
            return claims
    except (jwt.PyJWTError, TypeError, ValueError, AttributeError):
        pass
    raise ProblemException(
        status=401,
        title="Unauthorized",
        error_code="INVALID_TOKEN",
        detail="Invalid or expired bearer token.",
    )


@contextmanager
def _security_redis(redis_store: Any):
    try:
        if redis_store is None:
            raise RedisError
        yield redis_store
    except (RedisError, JSONDecodeError):
        raise ProblemException(
            status=503,
            title="Service Unavailable",
            error_code="SECURITY_STORE_UNAVAILABLE",
            detail="Session and rate limit checks are temporarily unavailable.",
        ) from None


def issue_access_token(user_id: str, role: str, settings: Settings, redis_store: Any) -> str:
    """Create and persist a session before returning a usable access token."""
    token = create_access_token(user_id, role, settings)
    claims = decode_access_token(token, settings)
    with _security_redis(redis_store) as store:
        store.set_json(
            f"auth:session:{claims['jti']}",
            {"user_id": user_id, "role": role},
            ttl_seconds=claims["exp"] - claims["iat"],
        )
    return token


def revoke_session(redis_store: Any, session_id: str) -> None:
    """Invalidate the session immediately for subsequent requests."""
    with _security_redis(redis_store) as store:
        store.delete(f"auth:session:{session_id}")


def _bearer_token(authorization: str | None) -> str | None:
    scheme, _, token = (authorization or "").partition(" ")
    return token.strip() if scheme.lower() == "bearer" else None


def _resolve_bearer(request: Request, token: str, settings: Settings) -> AuthContext:
    if user := getattr(request.state, "bearer_user", None):
        return user

    claims = decode_access_token(token, settings)
    user_id, role, session_id = claims["sub"], claims["role"], claims["jti"]
    redis_store = getattr(request.app.state, "redis", None)
    with _security_redis(redis_store) as store:
        session = store.get_json(f"auth:session:{session_id}")
    if session == {"user_id": user_id, "role": role}:
        row = request.app.state.db.fetch_one(
            "SELECT system_role, status FROM users WHERE id = %s::uuid",
            (user_id,),
        )
        if row and row["status"] == "ACTIVE" and row["system_role"] == role:
            user = AuthContext(actor_type="USER", user_id=user_id, role=row["system_role"], session_id=session_id)
            request.state.bearer_user = user
            return user
        revoke_session(redis_store, session_id)

    raise ProblemException(
        status=401,
        title="Unauthorized",
        error_code="INACTIVE_SESSION",
        detail="The session is no longer active. Sign in again.",
    )


def get_current_user(
    request: Request,
    authorization: str | None = Header(default=None),
    settings: Settings = Depends(get_settings),
) -> AuthContext:
    """Require valid Bearer JWT token."""
    token = _bearer_token(authorization)
    if token is None:
        raise ProblemException(
            status=401,
            title="Unauthorized",
            error_code="MISSING_BEARER_TOKEN",
            detail="Authorization Bearer token is required.",
        )
    return _resolve_bearer(request, token, settings)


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
    request: Request,
    authorization: str | None = Header(default=None),
    settings: Settings = Depends(get_settings),
) -> AuthContext | None:
    """Resolve Bearer JWT if provided, otherwise return None for anonymous callers."""
    token = _bearer_token(authorization)
    return None if token is None else _resolve_bearer(request, token, settings)


def _check_rate_limit(count: int, limit_rpm: int) -> None:
    if count > limit_rpm:
        raise ProblemException(
            status=429,
            title="Too Many Requests",
            error_code="RATE_LIMIT_EXCEEDED",
            detail=f"Rate limit ({limit_rpm} requests per minute) exceeded.",
        )


def enforce_api_rate_limit(request: Request, settings: Settings) -> None:
    """Apply IP or authenticated actor budgets before processing an API request."""
    path = request.url.path
    if request.method == "OPTIONS" or not path.startswith("/api/v1/"):
        return

    peer = request.client.host if request.client else ""
    peer_hash = hmac.new(settings.jwt_secret_key.encode(), peer.encode(), hashlib.sha256).hexdigest()
    redis_store = getattr(request.app.state, "redis", None)

    def limit(policy: str, actor: str, requests_per_minute: int) -> None:
        with _security_redis(redis_store) as store:
            count = store.incr_with_ttl(f"auth:ratelimit:{policy}:{actor}", ttl_seconds=60)
        _check_rate_limit(count, requests_per_minute)

    if request.method == "POST":
        if path == "/api/v1/auth/login":
            limit("login", peer_hash, settings.login_rate_limit_rpm)
            return
        if path == "/api/v1/auth/register":
            limit("signup", peer_hash, settings.signup_rate_limit_rpm)
            return
        if path.startswith("/api/v1/destinations/") and path.endswith("/feedback"):
            limit("feedback", peer_hash, settings.feedback_rate_limit_rpm)

    authorization = request.headers.get("Authorization")
    if (token := _bearer_token(authorization)) is not None:
        try:
            user = _resolve_bearer(request, token, settings)
        except ProblemException as exc:
            if exc.status == 401:
                limit("public", peer_hash, settings.public_rate_limit_rpm)
            raise
        limit("bearer", str(user.user_id), settings.bearer_rate_limit_rpm)
    elif x_api_key := request.headers.get("X-API-Key"):
        try:
            resolve_caller_context(request, authorization, x_api_key, settings)
        except ProblemException as exc:
            if exc.status == 401:
                limit("public", peer_hash, settings.public_rate_limit_rpm)
            raise
    else:
        limit("public", peer_hash, settings.public_rate_limit_rpm)


def resolve_caller_context(
    request: Request,
    authorization: str | None = Header(default=None),
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
    settings: Settings = Depends(get_settings),
) -> AuthContext:
    """Allow Public, Bearer JWT, or active X-API-Key (with Redis rate limiting)."""
    if (token := _bearer_token(authorization)) is not None:
        return _resolve_bearer(request, token, settings)

    if x_api_key:
        if ctx := getattr(request.state, "b2b_caller", None):
            return ctx
        return _resolve_api_key(request, x_api_key)

    return AuthContext(actor_type="PUBLIC")


def _resolve_api_key(request: Request, api_key: str) -> AuthContext:
    key_hash = hash_api_key(api_key.strip())
    cache_key = f"b2b:apikey:{key_hash}"
    with _security_redis(getattr(request.app.state, "redis", None)) as store:
        client = store.get_json(cache_key)
        if client is None:
            client = request.app.state.db.fetch_one(
                """
                SELECT id::text AS id, tier, rate_limit_rpm, is_active, revoked_at
                FROM api_clients WHERE key_hash = %s
                """,
                (key_hash,),
            )
            if client and client.get("is_active") and client.get("revoked_at") is None:
                store.set_json(cache_key, client, ttl_seconds=300)

        if not client or client.get("revoked_at") is not None or client.get("is_active") is False:
            raise ProblemException(
                status=401,
                title="Unauthorized",
                error_code="INVALID_OR_REVOKED_API_KEY",
                detail="Provided X-API-Key is invalid or has been revoked.",
            )
        count = store.sliding_window_incr(f"b2b:ratelimit:{key_hash}", window_seconds=60)
    _check_rate_limit(count, int(client["rate_limit_rpm"]))
    ctx = AuthContext(actor_type="B2B_CLIENT", client_id=str(client["id"]), tier=str(client["tier"]))
    request.state.b2b_caller = ctx
    return ctx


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
