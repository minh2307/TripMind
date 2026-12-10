"""Authentication & B2B API Key management routes."""

from __future__ import annotations

import uuid
from fastapi import APIRouter, Depends, Request, Response, status
from pydantic import BaseModel, EmailStr, Field

from app.core.config import Settings, get_settings
from app.core.errors import ProblemException
from app.core.security import (
    AuthContext,
    create_access_token,
    generate_api_key,
    require_admin,
    verify_password,
)

router = APIRouter(prefix="/api/v1", tags=["Auth & B2B"])


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8)


class CreateApiKeyRequest(BaseModel):
    client_name: str = Field(min_length=2, max_length=150)
    tier: str = Field(pattern="^(FREE_DEMO|STANDARD|ENTERPRISE)$")
    rate_limit_rpm: int = Field(default=60, ge=1, le=10000)


@router.post("/auth/login")
def login(
    body: LoginRequest,
    request: Request,
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    """Authenticate Admin, B2B Analyst, or Demo User and return JWT."""
    db = request.app.state.db
    user = db.fetch_one(
        """
        SELECT id::text AS id, password_hash, display_name, system_role, status
        FROM users
        WHERE email = %s
        """,
        (body.email.lower(),),
    )
    if not user or user["status"] != "ACTIVE" or not verify_password(body.password, user["password_hash"] or ""):
        raise ProblemException(
            status=401,
            title="Unauthorized",
            error_code="INVALID_CREDENTIALS",
            detail="Invalid email or password.",
        )

    access_token = create_access_token(user_id=user["id"], role=user["system_role"], settings=settings)
    return {
        "access_token": access_token,
        "token_type": "bearer",
        "expires_in": settings.jwt_expire_minutes * 60,
        "role": user["system_role"],
    }


@router.get("/b2b/api-keys")
def list_api_keys(
    request: Request,
    _admin: AuthContext = Depends(require_admin),
) -> dict[str, object]:
    """List B2B API clients (never exposing raw keys or hashes)."""
    rows = request.app.state.db.fetch_all(
        """
        SELECT id::text AS id, client_name, tier, rate_limit_rpm, is_active, revoked_at, created_at
        FROM api_clients
        ORDER BY created_at DESC
        """
    )
    return {"items": rows}


@router.post("/b2b/api-keys", status_code=status.HTTP_201_CREATED)
def create_api_key(
    body: CreateApiKeyRequest,
    request: Request,
    admin: AuthContext = Depends(require_admin),
) -> dict[str, object]:
    """Create a B2B API key, store its SHA-256 hash, and return plaintext once."""
    raw_key, key_hash = generate_api_key()
    key_id = str(uuid.uuid4())
    row = request.app.state.db.execute_returning(
        """
        INSERT INTO api_clients (id, client_name, key_hash, tier, rate_limit_rpm, created_by)
        VALUES (%s::uuid, %s, %s, %s, %s, %s::uuid)
        RETURNING id::text AS id, client_name, tier, rate_limit_rpm, is_active, created_at
        """,
        (key_id, body.client_name, key_hash, body.tier, body.rate_limit_rpm, admin.user_id),
    )
    redis_store = getattr(request.app.state, "redis", None)
    if redis_store:
        redis_store.set_json(
            f"b2b:apikey:{key_hash}",
            {"id": key_id, "tier": body.tier, "rate_limit_rpm": body.rate_limit_rpm},
            ttl_seconds=300,
        )
    return {**(row or {}), "api_key": raw_key}


@router.delete("/b2b/api-keys/{keyId}", status_code=status.HTTP_204_NO_CONTENT)
def revoke_api_key(
    keyId: uuid.UUID,
    request: Request,
    _admin: AuthContext = Depends(require_admin),
) -> Response:
    """Revoke B2B API key immediately in DB and Redis."""
    row = request.app.state.db.execute_returning(
        """
        UPDATE api_clients
        SET is_active = FALSE, revoked_at = NOW()
        WHERE id = %s::uuid
        RETURNING key_hash
        """,
        (str(keyId),),
    )
    if not row:
        raise ProblemException(
            status=404,
            title="Not Found",
            error_code="API_KEY_NOT_FOUND",
            detail=f"API client {keyId} was not found.",
        )
    redis_store = getattr(request.app.state, "redis", None)
    if redis_store:
        redis_store.delete(f"b2b:apikey:{row['key_hash']}")
    return Response(status_code=status.HTTP_204_NO_CONTENT)
