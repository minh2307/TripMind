"""Authentication & B2B API Key management routes."""

from __future__ import annotations

import json
import uuid

from fastapi import APIRouter, Depends, Request, Response, status
from pydantic import BaseModel, EmailStr, Field

from app.core.config import Settings, get_settings
from app.core.errors import ProblemException
from app.core.security import (
    AuthContext,
    generate_api_key,
    get_current_user,
    hash_password,
    issue_access_token,
    require_admin,
    revoke_session,
    verify_password,
)

router = APIRouter(prefix="/api/v1", tags=["Auth & B2B"])


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    display_name: str = Field(min_length=2, max_length=120)
    role: str = Field(default="TRAVELER", pattern="^(TRAVELER|TOUR_GUIDE)$")


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8)


class DeleteAccountRequest(BaseModel):
    password: str = Field(min_length=1, max_length=128)


# Operator accounts own API keys and review history; operations removes those, not the holder.
SELF_SERVICE_DELETION_ROLES = {"TRAVELER", "TOUR_GUIDE", "DEMO_USER"}


class CreateApiKeyRequest(BaseModel):
    client_name: str = Field(min_length=2, max_length=150)
    tier: str = Field(pattern="^(FREE_DEMO|STANDARD|ENTERPRISE)$")
    rate_limit_rpm: int = Field(default=60, ge=1, le=10000)


@router.post("/auth/register", status_code=status.HTTP_201_CREATED)
def register(
    body: RegisterRequest,
    request: Request,
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    """Register a TRAVELER or TOUR_GUIDE account and issue a JWT."""
    db = request.app.state.db
    redis_store = getattr(request.app.state, "redis", None)
    email = body.email.lower()
    existing = db.fetch_one("SELECT id::text AS id FROM users WHERE email = %s", (email,))
    if existing:
        raise ProblemException(
            status=409,
            title="Conflict",
            error_code="EMAIL_ALREADY_EXISTS",
            detail="An account with this email already exists.",
        )

    user_id = str(uuid.uuid4())
    pw_hash = hash_password(body.password)
    with db.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO users (id, email, password_hash, display_name, system_role, status)
                VALUES (%s::uuid, %s, %s, %s, %s, 'ACTIVE')
                """,
                (user_id, email, pw_hash, body.display_name.strip(), body.role),
            )
            if body.role == "TOUR_GUIDE":
                cur.execute(
                    """
                    INSERT INTO guide_profiles (user_id, display_name, commission_tier)
                    VALUES (%s::uuid, %s, 'STANDARD_35')
                    ON CONFLICT (user_id) DO NOTHING
                    """,
                    (user_id, body.display_name.strip()),
                )
            access_token = issue_access_token(user_id, body.role, settings, redis_store)
            conn.commit()

    return {
        "access_token": access_token,
        "token_type": "bearer",
        "expires_in": settings.jwt_expire_minutes * 60,
        "role": body.role,
        "user": {
            "id": user_id,
            "email": email,
            "display_name": body.display_name.strip(),
            "role": body.role,
        },
    }


@router.get("/auth/me")
def get_me(
    request: Request,
    user: AuthContext = Depends(get_current_user),
) -> dict[str, object]:
    """Return current authenticated user profile without exposing password_hash."""
    row = request.app.state.db.fetch_one(
        """
        SELECT
            u.id::text AS id,
            u.email,
            u.display_name,
            u.system_role AS role,
            u.status,
            u.created_at,
            gp.is_verified_local_guide,
            gp.commission_tier,
            gp.verified_contributions_count
        FROM users u
        LEFT JOIN guide_profiles gp ON gp.user_id = u.id
        WHERE u.id = %s::uuid
        """,
        (user.user_id,),
    )
    if not row:
        raise ProblemException(
            status=404,
            title="Not Found",
            error_code="USER_NOT_FOUND",
            detail="Authenticated user profile was not found.",
        )
    return row


@router.post("/auth/login")
def login(
    body: LoginRequest,
    request: Request,
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    """Authenticate Admin, B2B Analyst, Tour Guide, or Traveler and return JWT."""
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

    access_token = issue_access_token(
        user["id"], user["system_role"], settings, getattr(request.app.state, "redis", None)
    )
    return {
        "access_token": access_token,
        "token_type": "bearer",
        "expires_in": settings.jwt_expire_minutes * 60,
        "role": user["system_role"],
        "user": {
            "id": user["id"],
            "email": body.email.lower(),
            "display_name": user["display_name"],
            "role": user["system_role"],
        },
    }


@router.post("/auth/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    request: Request,
    user: AuthContext = Depends(get_current_user),
) -> Response:
    """Revoke the current access token while retaining other sessions."""
    assert user.session_id is not None
    revoke_session(getattr(request.app.state, "redis", None), user.session_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete("/auth/me", status_code=status.HTTP_204_NO_CONTENT)
def delete_me(
    body: DeleteAccountRequest,
    request: Request,
    user: AuthContext = Depends(get_current_user),
) -> Response:
    """Permanently delete the caller's account and personal data after a password check."""
    assert user.user_id is not None and user.session_id is not None
    db = request.app.state.db
    row = db.fetch_one("SELECT password_hash FROM users WHERE id = %s::uuid", (user.user_id,))
    if not row or not verify_password(body.password, row["password_hash"] or ""):
        raise ProblemException(
            status=403,
            title="Forbidden",
            error_code="PASSWORD_CONFIRMATION_FAILED",
            detail="The password is incorrect. The account was not deleted.",
        )
    if user.role not in SELF_SERVICE_DELETION_ROLES:
        raise ProblemException(
            status=409,
            title="Conflict",
            error_code="ACCOUNT_DELETION_NOT_SELF_SERVICE",
            detail="Operator accounts are removed by TripMind operations. Contact support.",
        )

    owner = (user.user_id,)
    with db.connection() as conn, conn.cursor() as cur:
        # These rows reference the user or the user's trips without a cascade, so they go first.
        cur.execute(
            """
            DELETE FROM trip_group_expenses
            WHERE created_by = %s::uuid
               OR trip_id IN (SELECT id FROM demo_trips WHERE owner_user_id = %s::uuid)
            """,
            (user.user_id, user.user_id),
        )
        cur.execute("DELETE FROM budget_items WHERE user_id = %s::uuid", owner)
        cur.execute("DELETE FROM agent_conversations WHERE user_id = %s::uuid", owner)
        cur.execute("UPDATE llm_usage_metrics SET user_id = NULL WHERE user_id = %s::uuid", owner)
        cur.execute("UPDATE api_clients SET created_by = NULL WHERE created_by = %s::uuid", owner)
        cur.execute("DELETE FROM demo_trips WHERE owner_user_id = %s::uuid", owner)
        cur.execute(
            """
            INSERT INTO audit_logs (actor_id, action, resource_type, resource_id, metadata_json)
            VALUES (NULL, 'ACCOUNT_DELETED', 'USER', NULL, %s::jsonb)
            """,
            (json.dumps({"role": user.role}),),
        )
        # Guide profiles, templates, live itineraries and inquiries cascade from the user row.
        cur.execute("DELETE FROM users WHERE id = %s::uuid", owner)
    revoke_session(getattr(request.app.state, "redis", None), user.session_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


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
