"""Administrative units endpoints (SCD Type 2, Resolution 202/2025/QH15)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request

from app.core.pii import normalize_vi_text
from app.core.security import AuthContext, resolve_caller_context

router = APIRouter(prefix="/api/v1", tags=["Administrative Units"])


@router.get("/admin-units")
def list_admin_units(
    request: Request,
    q: str | None = Query(default=None, max_length=120),
    level_type: str | None = Query(default=None, pattern="^(PROVINCE_CITY|COMMUNE_WARD_SPECIAL)$"),
    include_legacy_aliases: bool = Query(default=True),
    _caller: AuthContext = Depends(resolve_caller_context),
) -> dict[str, object]:
    """Query current 34-province / 2-tier administrative units with optional legacy alias resolution."""
    db = request.app.state.db
    params: list[object] = []
    clauses = ["au.is_current = TRUE"]

    if level_type:
        clauses.append("au.level_type = %s")
        params.append(level_type)

    if q:
        norm_q = f"%{normalize_vi_text(q)}%"
        if include_legacy_aliases:
            clauses.append(
                """
                (
                    au.normalized_name ILIKE %s
                    OR au.unit_code = %s
                    OR EXISTS (
                        SELECT 1 FROM administrative_unit_aliases aua
                        WHERE aua.administrative_unit_id = au.id
                          AND aua.normalized_alias ILIKE %s
                    )
                )
                """
            )
            params.extend([norm_q, q.strip(), norm_q])
        else:
            clauses.append("(au.normalized_name ILIKE %s OR au.unit_code = %s)")
            params.extend([norm_q, q.strip()])

    where_sql = " AND ".join(clauses)
    rows = db.fetch_all(
        f"""
        SELECT
            au.id::text AS id,
            au.unit_code,
            au.name,
            au.normalized_name,
            au.level_type,
            au.sub_type,
            au.parent_id::text AS parent_id,
            au.version,
            au.legal_reference,
            au.effective_from,
            au.is_current,
            COALESCE(
                (
                    SELECT json_agg(
                        json_build_object('alias_name', a.alias_name, 'alias_type', a.alias_type)
                        ORDER BY a.alias_name
                    )
                    FROM administrative_unit_aliases a
                    WHERE a.administrative_unit_id = au.id
                ),
                '[]'::json
            ) AS legacy_aliases
        FROM administrative_units au
        WHERE {where_sql}
        ORDER BY CASE WHEN au.level_type = 'PROVINCE_CITY' THEN 0 ELSE 1 END ASC, au.unit_code ASC
        LIMIT 200
        """,
        tuple(params),
    )
    return {"items": rows, "total": len(rows)}
