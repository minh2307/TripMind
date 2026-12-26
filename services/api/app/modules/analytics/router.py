"""Observability endpoints: coverage across 34 provinces, quarantine, and pipeline runs."""

from __future__ import annotations

import csv
import io
import json
import uuid
from datetime import date
from typing import Literal

import pyarrow as pa
import pyarrow.parquet as pq
from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel, Field

from app.core.errors import ProblemException
from app.core.pii import strip_pii_keys
from app.modules.analytics.gold_reporting import CoverageFilters, build_gold_report
from pipelines.tripmind_de.quarantine_replay import corrected_bronze_row
from pipelines.tripmind_de.contracts import BreakingSchemaError

from app.core.security import AuthContext, require_admin, require_authenticated_or_b2b

router = APIRouter(prefix="/api/v1", tags=["Observability & Analytics"])


class QuarantineResolveRequest(BaseModel):
    resolution: str = Field(pattern="^(APPROVED_REPLAY|DISCARDED)$")
    note: str | None = Field(default=None, max_length=500)
    corrected_payload: dict[str, object] | None = None


_REPORT_SCHEMA = pa.schema([
    ("release_id", pa.string()), ("snapshot_id", pa.string()), ("date_key", pa.int32()),
    ("province_code", pa.string()), ("province_name", pa.string()),
    ("total_pois", pa.int64()), ("missing_hours", pa.int64()), ("missing_price", pa.int64()),
    ("pct_has_hours", pa.float64()), ("pct_has_price", pa.float64()), ("pct_stale", pa.float64()),
    ("avg_dq_score", pa.float64()), ("quarantine_count", pa.int64()), ("source_provenance", pa.string()),
])


@router.get("/analytics/coverage/gold")
def get_gold_coverage(
    request: Request, filters: CoverageFilters = Depends(), _admin: AuthContext = Depends(require_admin),
) -> dict:
    """Read provincial coverage, Gold demand/affiliate facts and POI drill-down."""
    return build_gold_report(request, filters)


@router.get("/analytics/coverage/export", responses={
    200: {"content": {"text/csv": {}, "application/vnd.apache.parquet": {}}}
})
def export_gold_coverage(
    request: Request, format: Literal["csv", "parquet"] = "csv",
    filters: CoverageFilters = Depends(), _admin: AuthContext = Depends(require_admin),
) -> Response:
    """Export approved, redistributable coverage with snapshot and source provenance."""
    report = build_gold_report(request, filters, for_export=True)
    headers = {
        "Content-Disposition": f'attachment; filename="gold-coverage-{report["release_id"][:12]}.{format}"',
        "Cache-Control": "private, no-store",
    }
    rows = report["provinces"]
    if format == "parquet":
        buffer = io.BytesIO()
        pq.write_table(pa.Table.from_pylist(rows, schema=_REPORT_SCHEMA), buffer)
        return Response(buffer.getvalue(), media_type="application/vnd.apache.parquet", headers=headers)
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=_REPORT_SCHEMA.names)
    writer.writeheader()
    writer.writerows(
        {key: "'" + value if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")) else value
         for key, value in row.items()}
        for row in rows
    )
    return Response(buffer.getvalue().encode("utf-8-sig"), media_type="text/csv", headers=headers)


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
        LEFT JOIN destinations d ON d.province_code = au.unit_code AND d.serving_active = TRUE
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
    offset: int = Query(default=0, ge=0),
    source_name: str | None = Query(default=None, max_length=100),
    date_from: date | None = None,
    date_to: date | None = None,
    review_status: Literal["OPEN", "APPROVED_REPLAY", "DISCARDED", "REPLAYED", "ALL"] = "OPEN",
    _admin: AuthContext = Depends(require_admin),
) -> dict[str, object]:
    """List quarantined records from Iceberg quarantine.poi_quarantine."""
    iceberg = getattr(request.app.state, "iceberg", None)
    if date_from and date_to and date_from > date_to:
        raise ProblemException(400, "Invalid date range", "INVALID_DATE_RANGE", "Ngày bắt đầu phải trước hoặc bằng ngày kết thúc.")
    try:
        if iceberg is None:
            raise RuntimeError("Iceberg reader missing")
        items = iceberg.list_quarantine_records(limit=None)
    except Exception:
        raise ProblemException(503, "Quarantine unavailable", "QUARANTINE_UNAVAILABLE", "Retry after storage is available") from None
    reviews = request.app.state.db.fetch_all("SELECT quarantine_id::text AS quarantine_id, resolution FROM quarantine_reviews")
    decisions = {r["quarantine_id"]: r["resolution"] for r in reviews}
    filtered = []
    for item in items:
        status = decisions.get(item["quarantine_id"], "OPEN")
        failed_on = str(item.get("failed_at") or "")[:10]
        if (review_status != "ALL" and review_status != status
                or source_name and item.get("source_name") != source_name
                or date_from and failed_on < date_from.isoformat()
                or date_to and (not failed_on or failed_on > date_to.isoformat())):
            continue
        filtered.append({**item, "resolution_status": status})
    filtered.sort(key=lambda item: (str(item.get("failed_at") or ""), item["quarantine_id"]), reverse=True)
    return {"items": filtered[offset:offset + limit], "total": len(filtered), "offset": offset, "limit": limit}


@router.post("/quarantine/{quarantineId}/resolve")
def resolve_quarantine_record(
    quarantineId: uuid.UUID,
    body: QuarantineResolveRequest,
    request: Request,
    admin: AuthContext = Depends(require_admin),
) -> dict[str, object]:
    """Persist a decision once; approval queues a real DQ replay, not a fake success."""
    iceberg = getattr(request.app.state, "iceberg", None)
    try:
        record = iceberg.get_quarantine_record(str(quarantineId)) if iceberg else None
    except Exception:
        raise ProblemException(503, "Quarantine unavailable", "QUARANTINE_UNAVAILABLE", "Retry after storage is available") from None
    if record is None:
        raise ProblemException(404, "Record not found", "QUARANTINE_NOT_FOUND", "Quarantine record does not exist")
    correction = strip_pii_keys(body.corrected_payload) if body.corrected_payload else None
    corrected = None
    if body.resolution == "APPROVED_REPLAY":
        if not correction:
            raise ProblemException(400, "Correction required", "CORRECTED_PAYLOAD_REQUIRED", "Supply reviewed corrected_payload attributes")
        try:
            original = iceberg.get_quarantine_bronze_row(record)
        except Exception:
            raise ProblemException(503, "Quarantine unavailable", "QUARANTINE_UNAVAILABLE", "Retry after storage is available") from None
        try:
            if original is None:
                raise ValueError("Failed Bronze version is unavailable")
            corrected = corrected_bronze_row(original, correction, str(quarantineId))
        except (ValueError, BreakingSchemaError) as exc:
            raise ProblemException(400, "Invalid correction", "INVALID_CORRECTED_PAYLOAD", str(exc)) from None
    elif correction:
        raise ProblemException(400, "Invalid discard", "DISCARD_WITH_CORRECTION", "Discard cannot include corrected_payload")
    with request.app.state.db.connection() as conn:
        with conn.cursor() as cur:
            # Lock an identity even before its first row exists; retries cannot race the insert/audit.
            cur.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (str(quarantineId),))
            cur.execute("SELECT resolution, correction_json FROM quarantine_reviews WHERE quarantine_id=%s::uuid", (str(quarantineId),))
            previous = cur.fetchone()
            if previous:
                previous_resolution = previous["resolution"]
                same_resolution = previous_resolution == body.resolution or (
                    previous_resolution == "REPLAYED" and body.resolution == "APPROVED_REPLAY")
                if not same_resolution or previous["correction_json"] != correction:
                    raise ProblemException(409, "Decision conflict", "QUARANTINE_ALREADY_REVIEWED", "Record already has a different decision")
                return {"quarantine_id": str(quarantineId), "resolution": body.resolution, "status": previous_resolution}
            metadata = strip_pii_keys({"resolution": body.resolution, "note": body.note})
            cur.execute("""INSERT INTO quarantine_reviews
                (quarantine_id, resolution, corrected_bronze_json, correction_json, replay_ingestion_id, reviewed_by, note)
                VALUES (%s::uuid, %s, %s::jsonb, %s::jsonb, %s::uuid, %s::uuid, %s)""",
                (str(quarantineId), body.resolution, json.dumps(corrected, default=str) if corrected else None,
                 json.dumps(correction) if correction else None, corrected['ingestion_id'] if corrected else None,
                 admin.user_id, metadata.get("note")))
            cur.execute("""INSERT INTO audit_logs (actor_id, action, resource_type, resource_id, metadata_json)
                VALUES (%s::uuid, %s, 'QUARANTINE_RECORD', %s, %s::jsonb)""",
                (admin.user_id, f"QUARANTINE_{body.resolution}", str(quarantineId), json.dumps(metadata)))
        conn.commit()
    return {"quarantine_id": str(quarantineId), "resolution": body.resolution, "status": body.resolution}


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
