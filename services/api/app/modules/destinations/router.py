"""Gold Destinations search, PostGIS nearby, lineage, and feedback-to-Kafka endpoints."""

from __future__ import annotations

import math
import uuid
from datetime import datetime, timezone
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, Query, Request, status
from pydantic import BaseModel, Field

from app.core.errors import ProblemException
from app.core.pii import normalize_vi_text, redact_pii_text, strip_pii_keys
from app.core.security import AuthContext, require_authenticated_or_b2b, resolve_caller_context

router = APIRouter(prefix="/api/v1", tags=["Gold Destinations"])


class FeedbackRequest(BaseModel):
    issue_type: str = Field(
        pattern="^(CLOSED_PERMANENTLY|WRONG_COORDINATES|WRONG_HOURS|WRONG_PRICE|DUPLICATE|OTHER)$"
    )
    suggested_fields: dict[str, Any] | None = None
    note: str | None = Field(default=None, max_length=500)


def _emit_search_telemetry(
    request: Request,
    query_text: str | None,
    admin_unit_id: str | None,
    category: str | None,
    result_count: int,
) -> None:
    """Publish PII-free search telemetry event to Kafka search_telemetry_events."""
    kafka = getattr(request.app.state, "kafka", None)
    if not kafka:
        return
    resolved_uuid: str | None = None
    if admin_unit_id:
        try:
            resolved_uuid = str(uuid.UUID(admin_unit_id))
        except ValueError:
            resolved_uuid = None

    event = {
        "event_id": str(uuid.uuid4()),
        "event_time": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "schema_version": "1.0.0",
        "query_normalized": normalize_vi_text(redact_pii_text(query_text) or "")[:200] if query_text else None,
        "admin_unit_id": resolved_uuid,
        "category": category,
        "result_count": int(result_count),
        "zero_result": result_count == 0,
    }
    enqueue = getattr(kafka, "publish_best_effort", None)
    if enqueue:
        enqueue("search_telemetry_events", event, key=resolved_uuid or "nationwide")


def _caller_can_view_internal(caller: AuthContext | None) -> bool:
    return bool(caller is not None and caller.actor_type == "USER" and caller.role in {"ADMIN", "DATA_ADMIN"})


def _policy_scope(caller: AuthContext | None) -> str:
    return "internal" if _caller_can_view_internal(caller) else "public"


def _parse_bbox(bbox: str) -> tuple[float, float, float, float]:
    """Parse 'min_lng,min_lat,max_lng,max_lat' WGS84 envelope into 4 validated floats."""
    parts = [part.strip() for part in bbox.split(",")]
    if len(parts) != 4:
        raise ProblemException(
            status=400,
            title="Bad Request",
            error_code="INVALID_BBOX",
            detail="bbox must have 4 comma-separated numbers: min_lng,min_lat,max_lng,max_lat.",
        )
    try:
        min_lng, min_lat, max_lng, max_lat = (float(p) for p in parts)
    except ValueError as exc:
        raise ProblemException(
            status=400,
            title="Bad Request",
            error_code="INVALID_BBOX",
            detail="bbox coordinates must be valid numbers.",
        ) from exc
    if not all(math.isfinite(v) for v in (min_lng, min_lat, max_lng, max_lat)):
        raise ProblemException(
            status=400,
            title="Bad Request",
            error_code="INVALID_BBOX",
            detail="bbox coordinates must be finite numbers.",
        )
    if not (-180.0 <= min_lng < max_lng <= 180.0 and -90.0 <= min_lat < max_lat <= 90.0):
        raise ProblemException(
            status=400,
            title="Bad Request",
            error_code="INVALID_BBOX",
            detail="bbox must satisfy -180<=min_lng<max_lng<=180 and -90<=min_lat<max_lat<=90.",
        )
    return min_lng, min_lat, max_lng, max_lat


def _append_admin_unit_filter(db: Any, clauses: list[str], params: list[Any], admin_unit: str) -> str | None:
    """Resolve current/legacy admin_unit alias and append filter clause."""
    norm_admin = f"%{normalize_vi_text(admin_unit)}%"
    admin_row = db.fetch_one(
        """
        SELECT au.id::text AS id, au.unit_code
        FROM administrative_units au
        WHERE au.is_current = TRUE
          AND (
              au.id::text = %s
              OR au.unit_code = %s
              OR au.normalized_name ILIKE %s
              OR EXISTS (
                  SELECT 1 FROM administrative_unit_aliases aua
                  WHERE aua.administrative_unit_id = au.id
                    AND aua.normalized_alias ILIKE %s
              )
          )
        ORDER BY CASE WHEN au.level_type = 'PROVINCE_CITY' THEN 0 ELSE 1 END ASC, au.unit_code ASC
        LIMIT 1
        """,
        (admin_unit.strip(), admin_unit.strip(), norm_admin, norm_admin),
    )
    if admin_row:
        resolved_admin_id = admin_row["id"]
        clauses.append("(d.administrative_unit_id = %s::uuid OR d.province_code = %s)")
        params.extend([resolved_admin_id, admin_row["unit_code"]])
        return resolved_admin_id
    clauses.append("1=0")
    return None


def _append_keyword_filter(clauses: list[str], params: list[Any], q: str) -> None:
    norm_q = f"%{normalize_vi_text(q)}%"
    clauses.append(
        """
        (
            d.normalized_name ILIKE %s
            OR EXISTS (
                SELECT 1 FROM destination_aliases da
                WHERE da.destination_id = d.id AND da.normalized_alias ILIKE %s
            )
        )
        """
    )
    params.extend([norm_q, norm_q])


@router.get("/destinations")
def search_destinations(
    request: Request,
    q: Annotated[str | None, Query(max_length=200)] = None,
    admin_unit: Annotated[str | None, Query(max_length=120)] = None,
    category: Annotated[str | None, Query(pattern="^(BEACH|MOUNTAIN|CULTURE|FOOD|ENTERTAINMENT)$")] = None,
    min_dq_score: Annotated[int | None, Query(ge=0, le=100)] = None,
    bbox: Annotated[str | None, Query(max_length=120)] = None,
    lat: Annotated[float | None, Query(ge=8.0, le=23.5)] = None,
    lng: Annotated[float | None, Query(ge=102.0, le=110.0)] = None,
    radius_km: Annotated[float | None, Query(ge=0.1, le=100.0)] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    _caller: AuthContext | None = Depends(resolve_caller_context),
) -> dict[str, object]:
    """Search Gold POIs nationwide (34 provinces, legacy alias resolution, bbox/radius, policy-scoped cache)."""
    if (lat is None) != (lng is None):
        raise ProblemException(
            status=400,
            title="Bad Request",
            error_code="INVALID_SPATIAL_QUERY",
            detail="Both lat and lng must be provided together.",
        )
    parsed_bbox = _parse_bbox(bbox) if bbox is not None else None
    effective_radius = 5.0 if (lat is not None and radius_km is None) else radius_km

    db = request.app.state.db
    redis_store = getattr(request.app.state, "redis", None)
    policy_scope = _policy_scope(_caller)
    cache_key = (
        f"gold:search:{policy_scope}:{q}:{admin_unit}:{category}:{min_dq_score}:"
        f"{bbox}:{lat}:{lng}:{effective_radius}:{page}:{page_size}"
    )
    if redis_store:
        cached = redis_store.get_json(cache_key)
        if cached is not None:
            _emit_search_telemetry(request, q, None, category, int(cached.get("total", 0)))
            return cached

    clauses = ["d.serving_active = TRUE"]
    params: list[Any] = []
    resolved_admin_id: str | None = None

    if not _caller_can_view_internal(_caller):
        clauses.append("COALESCE(d.redistribution_policy, 'PUBLIC_OK') <> 'INTERNAL_ONLY'")

    if parsed_bbox is not None:
        clauses.append("ST_Intersects(d.location::geometry, ST_MakeEnvelope(%s, %s, %s, %s, 4326))")
        params.extend(parsed_bbox)

    if lat is not None and lng is not None:
        assert effective_radius is not None
        clauses.append(
            "ST_DWithin(d.location, ST_SetSRID(ST_MakePoint(%s, %s), 4326)::geography, %s)"
        )
        params.extend([lng, lat, effective_radius * 1000.0])

    if q:
        _append_keyword_filter(clauses, params, q)

    if admin_unit:
        resolved_admin_id = _append_admin_unit_filter(db, clauses, params, admin_unit)

    if category:
        clauses.append("d.category = %s")
        params.append(category)

    if min_dq_score is not None:
        clauses.append("d.data_quality_score >= %s")
        params.append(min_dq_score)

    where_sql = " AND ".join(clauses)
    count_row = db.fetch_one(f"SELECT COUNT(*) AS cnt FROM destinations d WHERE {where_sql}", tuple(params))
    total = int(count_row["cnt"]) if count_row else 0

    offset = (page - 1) * page_size
    rows = db.fetch_all(
        f"""
        SELECT
            d.id::text AS destination_id,
            d.canonical_name,
            d.category,
            ST_Y(d.location::geometry) AS latitude,
            ST_X(d.location::geometry) AS longitude,
            d.province_code,
            d.administrative_unit_id::text AS administrative_unit_id,
            d.description,
            d.opening_hours_json,
            d.estimated_ticket_price_vnd,
            d.verification_status,
            d.data_quality_score,
            d.primary_source,
            d.redistribution_policy,
            d.is_stale,
            d.updated_at
        FROM destinations d
        WHERE {where_sql}
        ORDER BY d.data_quality_score DESC, d.canonical_name ASC, d.id ASC
        LIMIT %s OFFSET %s
        """,
        tuple(params) + (page_size, offset),
    )

    result = {"items": rows, "total": total, "page": page, "page_size": page_size}
    if redis_store:
        redis_store.set_json(cache_key, result, ttl_seconds=60)
    _emit_search_telemetry(request, q, resolved_admin_id, category, total)
    return result


@router.get("/destinations/nearby")
def nearby_destinations(
    request: Request,
    lat: Annotated[float | None, Query(ge=8.0, le=23.5)] = None,
    lng: Annotated[float | None, Query(ge=102.0, le=110.0)] = None,
    radius_km: Annotated[float, Query(ge=0.1, le=100.0)] = 5.0,
    bbox: Annotated[str | None, Query(max_length=120)] = None,
    category: Annotated[str | None, Query(pattern="^(BEACH|MOUNTAIN|CULTURE|FOOD|ENTERTAINMENT)$")] = None,
    min_dq_score: Annotated[int | None, Query(ge=0, le=100)] = None,
    q: Annotated[str | None, Query(max_length=200)] = None,
    admin_unit: Annotated[str | None, Query(max_length=120)] = None,
    _caller: AuthContext | None = Depends(resolve_caller_context),
) -> dict[str, object]:
    """Spatial radius and/or bounding-box query via PostGIS ST_DWithin / ST_Intersects."""
    if (lat is None) != (lng is None):
        raise ProblemException(
            status=400,
            title="Bad Request",
            error_code="INVALID_SPATIAL_QUERY",
            detail="Both lat and lng must be provided together.",
        )
    if lat is None and bbox is None:
        raise ProblemException(
            status=400,
            title="Bad Request",
            error_code="INVALID_SPATIAL_QUERY",
            detail="Provide lat/lng or bbox for spatial search.",
        )
    parsed_bbox = _parse_bbox(bbox) if bbox is not None else None

    db = request.app.state.db
    clauses = ["d.serving_active = TRUE"]
    select_params: list[Any] = []
    where_params: list[Any] = []

    if not _caller_can_view_internal(_caller):
        clauses.append("COALESCE(d.redistribution_policy, 'PUBLIC_OK') <> 'INTERNAL_ONLY'")

    if lat is not None and lng is not None:
        distance_expr = """ROUND(
                ST_Distance(
                    d.location,
                    ST_SetSRID(ST_MakePoint(%s, %s), 4326)::geography
                )::numeric,
                2
            )::float AS distance_meters"""
        select_params.extend([lng, lat])
        clauses.append(
            "ST_DWithin(d.location, ST_SetSRID(ST_MakePoint(%s, %s), 4326)::geography, %s)"
        )
        where_params.extend([lng, lat, radius_km * 1000.0])
        order_sql = "ORDER BY distance_meters ASC, d.id ASC"
    else:
        distance_expr = "NULL::float AS distance_meters"
        order_sql = "ORDER BY d.data_quality_score DESC, d.canonical_name ASC, d.id ASC"

    if parsed_bbox is not None:
        clauses.append("ST_Intersects(d.location::geometry, ST_MakeEnvelope(%s, %s, %s, %s, 4326))")
        where_params.extend(parsed_bbox)

    if q:
        _append_keyword_filter(clauses, where_params, q)
    if admin_unit:
        _append_admin_unit_filter(db, clauses, where_params, admin_unit)
    if category:
        clauses.append("d.category = %s")
        where_params.append(category)
    if min_dq_score is not None:
        clauses.append("d.data_quality_score >= %s")
        where_params.append(min_dq_score)

    where_sql = " AND ".join(clauses)
    rows = db.fetch_all(
        f"""
        SELECT
            d.id::text AS destination_id,
            d.canonical_name,
            d.category,
            ST_Y(d.location::geometry) AS latitude,
            ST_X(d.location::geometry) AS longitude,
            d.province_code,
            d.opening_hours_json,
            d.estimated_ticket_price_vnd,
            d.verification_status,
            d.data_quality_score,
            d.primary_source,
            d.redistribution_policy,
            d.is_stale,
            d.updated_at,
            {distance_expr}
        FROM destinations d
        WHERE {where_sql}
        {order_sql}
        LIMIT 50
        """,
        tuple(select_params + where_params),
    )
    return {"items": rows, "total": len(rows)}


@router.get("/destinations/{destinationId}")
def get_destination_detail(
    destinationId: uuid.UUID,
    request: Request,
    _caller: AuthContext | None = Depends(resolve_caller_context),
) -> dict[str, Any]:
    """Get Gold POI detail with aliases and multi-source attribution."""
    db = request.app.state.db
    policy_sql = "" if _caller_can_view_internal(_caller) else "AND COALESCE(d.redistribution_policy, 'PUBLIC_OK') <> 'INTERNAL_ONLY'"
    dest = db.fetch_one(
        f"""
        SELECT
            d.id::text AS destination_id,
            d.canonical_name,
            d.category,
            ST_Y(d.location::geometry) AS latitude,
            ST_X(d.location::geometry) AS longitude,
            d.province_code,
            d.administrative_unit_id::text AS administrative_unit_id,
            d.description,
            d.opening_hours_json,
            d.estimated_ticket_price_vnd,
            d.verification_status,
            d.data_quality_score,
            d.primary_source,
            d.primary_source_record_id,
            d.redistribution_policy,
            d.is_stale,
            d.collected_at,
            d.updated_at
        FROM destinations d
        WHERE d.id = %s::uuid AND d.serving_active = TRUE {policy_sql}
        """,
        (str(destinationId),),
    )
    if not dest:
        raise ProblemException(
            status=404,
            title="Not Found",
            error_code="DESTINATION_NOT_FOUND",
            detail=f"Destination {destinationId} was not found.",
        )

    aliases = db.fetch_all(
        "SELECT alias_name, source_name FROM destination_aliases WHERE destination_id = %s::uuid ORDER BY alias_name",
        (str(destinationId),),
    )
    sources = db.fetch_all(
        """
        SELECT ds.source_name, m.source_record_id, m.license_type, m.bronze_object_uri, m.collected_at
        FROM destination_source_mappings m
        JOIN data_sources ds ON ds.id = m.source_id
        WHERE m.destination_id = %s::uuid
        ORDER BY m.collected_at DESC
        """,
        (str(destinationId),),
    )
    return {**dest, "aliases": aliases, "source_mappings": sources}


@router.get("/destinations/{destinationId}/lineage")
def get_destination_lineage(
    destinationId: uuid.UUID,
    request: Request,
    _caller: AuthContext = Depends(require_authenticated_or_b2b),
) -> dict[str, Any]:
    """Trace end-to-end Data Lineage from Bronze to Gold."""
    db = request.app.state.db
    policy_sql = "" if _caller_can_view_internal(_caller) else "AND COALESCE(d.redistribution_policy, 'PUBLIC_OK') <> 'INTERNAL_ONLY'"
    dest = db.fetch_one(
        f"SELECT id::text AS id, canonical_name FROM destinations d WHERE d.id = %s::uuid AND d.serving_active = TRUE {policy_sql}",
        (str(destinationId),),
    )
    if not dest:
        raise ProblemException(
            status=404,
            title="Not Found",
            error_code="DESTINATION_NOT_FOUND",
            detail=f"Destination {destinationId} was not found.",
        )

    lineage = db.fetch_all(
        """
        SELECT
            lr.id::text AS lineage_id,
            lr.pipeline_run_id::text AS pipeline_run_id,
            lr.bronze_object_uri,
            lr.silver_record_id,
            lr.gold_snapshot_id,
            lr.release_id,
            lr.bronze_snapshot_id,
            lr.bronze_ingestion_id,
            lr.source_name,
            lr.source_record_id,
            lr.created_at
        FROM data_lineage_records lr
        WHERE lr.destination_id = %s::uuid
        ORDER BY lr.created_at DESC
        """,
        (str(destinationId),),
    )
    mappings = db.fetch_all(
        """
        SELECT ds.source_name, m.source_record_id, m.license_type, m.bronze_object_uri, m.collected_at
        FROM destination_source_mappings m
        JOIN data_sources ds ON ds.id = m.source_id
        WHERE m.destination_id = %s::uuid
        """,
        (str(destinationId),),
    )
    return {
        "destination_id": dest["id"],
        "canonical_name": dest["canonical_name"],
        "lineage_records": lineage,
        "source_mappings": mappings,
    }


@router.post("/destinations/{destinationId}/feedback", status_code=status.HTTP_202_ACCEPTED)
def submit_destination_feedback(
    destinationId: uuid.UUID,
    body: FeedbackRequest,
    request: Request,
    idempotency_key: Annotated[uuid.UUID | None, Header(alias="Idempotency-Key")] = None,
) -> dict[str, Any]:
    """Submit POI issue feedback (PII-redacted, published to Kafka poi_feedback_events)."""
    event = {
        "event_id": str(idempotency_key or uuid.uuid4()),
        "event_time": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "schema_version": "1.0.0",
        "destination_id": str(destinationId),
        "issue_type": body.issue_type,
        "suggested_fields": strip_pii_keys(body.suggested_fields) if body.suggested_fields else None,
        "note_redacted": (redact_pii_text(body.note) or "")[:500] if body.note else None,
    }
    kafka = getattr(request.app.state, "kafka", None)
    try:
        published = kafka.publish("poi_feedback_events", event, key=str(destinationId)) if kafka else False
    except Exception:
        published = False
    if not published:
        raise ProblemException(
            status=503, title="Feedback delivery unavailable", error_code="FEEDBACK_DELIVERY_UNAVAILABLE",
            detail="Feedback was not confirmed. Retry with the same Idempotency-Key UUID.",
        )
    return {
        "status": "queued",
        "event_id": event["event_id"],
        "topic": "poi_feedback_events",
    }
