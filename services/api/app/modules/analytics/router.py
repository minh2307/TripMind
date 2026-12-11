"""Observability endpoints: coverage across 34 provinces, quarantine, and pipeline runs."""

from __future__ import annotations

import json
import uuid

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field

from app.core.security import AuthContext, require_admin, require_authenticated_or_b2b

router = APIRouter(prefix="/api/v1", tags=["Observability & Analytics"])


class QuarantineResolveRequest(BaseModel):
    resolution: str = Field(pattern="^(APPROVED_REPLAY|DISCARDED)$")
    note: str | None = Field(default=None, max_length=500)


@router.get("/analytics/coverage")
def get_provincial_coverage(
    request: Request,
    _caller: AuthContext = Depends(require_authenticated_or_b2b),
) -> dict[str, object]:
    """Return 34-province Gold Data Coverage Scorecard."""
    db = request.app.state.db
    rows = db.fetch_all(
        """
        SELECT
            au.unit_code AS province_code,
            au.name AS province_name,
            au.sub_type,
            COUNT(d.id)::int AS total_pois,
            COALESCE(
                ROUND(
                    100.0 * COUNT(d.id) FILTER (WHERE d.opening_hours_json IS NOT NULL) / NULLIF(COUNT(d.id), 0),
                    2
                )::float,
                0.0
            ) AS pct_has_hours,
            COALESCE(
                ROUND(
                    100.0 * COUNT(d.id) FILTER (WHERE d.estimated_ticket_price_vnd IS NOT NULL) / NULLIF(COUNT(d.id), 0),
                    2
                )::float,
                0.0
            ) AS pct_has_price,
            COALESCE(
                ROUND(
                    100.0 * COUNT(d.id) FILTER (WHERE d.is_stale = TRUE) / NULLIF(COUNT(d.id), 0),
                    2
                )::float,
                0.0
            ) AS pct_stale,
            COALESCE(ROUND(AVG(d.data_quality_score)::numeric, 2)::float, 0.0) AS avg_dq_score
        FROM administrative_units au
        LEFT JOIN destinations d ON d.province_code = au.unit_code
        WHERE au.level_type = 'PROVINCE_CITY'
          AND au.is_current = TRUE
        GROUP BY au.unit_code, au.name, au.sub_type
        ORDER BY au.unit_code ASC
        """
    )
    alerts = db.fetch_all(
        """
        SELECT id::text AS id, severity, alert_code, province_code, message, created_at
        FROM system_alerts
        WHERE resolved = FALSE
        ORDER BY created_at DESC
        LIMIT 20
        """
    )
    return {
        "province_count": len(rows),
        "provinces": rows,
        "active_alerts": alerts,
    }


@router.get("/quarantine")
def list_quarantine_records(
    request: Request,
    limit: int = Query(default=50, ge=1, le=200),
    _admin: AuthContext = Depends(require_admin),
) -> dict[str, object]:
    """List quarantined records from Iceberg quarantine.poi_quarantine."""
    iceberg = getattr(request.app.state, "iceberg", None)
    items = iceberg.list_quarantine_records(limit=limit) if iceberg else []
    return {"items": items, "total": len(items)}


@router.post("/quarantine/{quarantineId}/resolve")
def resolve_quarantine_record(
    quarantineId: uuid.UUID,
    body: QuarantineResolveRequest,
    request: Request,
    admin: AuthContext = Depends(require_admin),
) -> dict[str, object]:
    """Record Data Steward resolution (APPROVED_REPLAY or DISCARDED) for a Quarantine record."""
    metadata = {"resolution": body.resolution, "note": body.note}
    request.app.state.db.execute(
        """
        INSERT INTO audit_logs (actor_id, action, resource_type, resource_id, metadata_json)
        VALUES (%s::uuid, %s, 'QUARANTINE_RECORD', %s, %s::jsonb)
        """,
        (admin.user_id, f"QUARANTINE_{body.resolution}", str(quarantineId), json.dumps(metadata)),
    )
    return {
        "quarantine_id": str(quarantineId),
        "resolution": body.resolution,
        "status": "RESOLVED",
    }


@router.get("/pipeline-runs")
def list_pipeline_runs(
    request: Request,
    limit: int = Query(default=50, ge=1, le=200),
    _admin: AuthContext = Depends(require_admin),
) -> dict[str, object]:
    """List Airflow PipelineRun executions joined with DataQualityRun summaries."""
    rows = request.app.state.db.fetch_all(
        """
        SELECT
            pr.id::text AS id,
            pr.dag_id,
            pr.layer,
            ds.source_name,
            pr.status,
            pr.records_in,
            pr.records_out,
            pr.records_quarantined,
            pr.started_at,
            pr.finished_at,
            pr.error_message,
            COALESCE(
                (
                    SELECT json_agg(
                        json_build_object(
                            'id', dq.id::text,
                            'suite_name', dq.suite_name,
                            'passed', dq.passed,
                            'schema_drift_detected', dq.schema_drift_detected,
                            'evaluated_count', dq.evaluated_count,
                            'failed_count', dq.failed_count
                        )
                    )
                    FROM data_quality_runs dq
                    WHERE dq.pipeline_run_id = pr.id
                ),
                '[]'::json
            ) AS quality_runs
        FROM pipeline_runs pr
        LEFT JOIN data_sources ds ON ds.id = pr.source_id
        ORDER BY pr.started_at DESC
        LIMIT %s
        """,
        (limit,),
    )
    return {"items": rows, "total": len(rows)}
