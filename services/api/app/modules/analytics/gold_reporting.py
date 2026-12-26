"""Read scorecards and exports from one approved, immutable Gold release."""

from __future__ import annotations

from collections import defaultdict
from datetime import date
import json
from typing import Any

from fastapi import Request
from pydantic import BaseModel, Field

from app.core.errors import ProblemException
from pipelines.tripmind_de.gold_release import ReleaseValidationError


class CoverageFilters(BaseModel):
    release_id: str | None = Field(default=None, pattern="^[0-9a-f]{64}$")
    province_code: str | None = Field(default=None, max_length=20)
    source_name: str | None = Field(default=None, max_length=100)
    date_from: date | None = None
    date_to: date | None = None
    offset: int = Field(default=0, ge=0)
    limit: int = Field(default=30, ge=1, le=100)


def build_gold_report(request: Request, filters: CoverageFilters, *, for_export: bool = False) -> dict[str, Any]:
    if filters.date_from and filters.date_to and filters.date_from > filters.date_to:
        raise ProblemException(400, "Invalid date range", "INVALID_DATE_RANGE", "Ngày bắt đầu phải trước hoặc bằng ngày kết thúc.")
    db = request.app.state.db
    active = db.fetch_one("SELECT release_id FROM gold_publication WHERE singleton = TRUE") if not filters.release_id else None
    release_id = filters.release_id or (active or {}).get("release_id")
    if not release_id:
        raise ProblemException(404, "No approved Gold release", "GOLD_RELEASE_NOT_FOUND", "Chưa có bản phát hành Gold được duyệt.")

    try:
        release, read = request.app.state.iceberg.open_gold_release(release_id)
        return _summarize_release(db, release, read, filters, for_export=for_export)
    except ReleaseValidationError as exc:
        if filters.release_id and str(exc) == "Unknown or ambiguous release":
            raise ProblemException(404, "Gold release not found", "GOLD_RELEASE_NOT_FOUND", "Không tìm thấy bản phát hành Gold.") from None
        raise ProblemException(503, "Gold release unavailable", "GOLD_RELEASE_UNAVAILABLE", "Snapshot Gold không thể đọc hoặc xác minh.") from None
    except Exception:
        raise ProblemException(503, "Gold storage unavailable", "GOLD_REPORT_UNAVAILABLE", "Không thể đọc báo cáo Gold. Vui lòng thử lại.") from None


def _summarize_release(db, release, read, filters: CoverageFilters, *, for_export: bool) -> dict[str, Any]:
    first = int(filters.date_from.strftime("%Y%m%d")) if filters.date_from else 0
    last = int((filters.date_to or date.fromisoformat(release["processing_date"])).strftime("%Y%m%d"))
    coverage = [row for row in read("gold.fct_provincial_coverage") if first <= row["date_key"] <= last]
    day = max((row["date_key"] for row in coverage), default=None)
    baseline = {row["province_code"]: row for row in coverage if row["date_key"] == day
                and (not filters.province_code or row["province_code"] == filters.province_code)}
    admin = {row["admin_unit_sk"]: row["unit_code"] if row["level_type"] == "PROVINCE_CITY" else row["parent_code"]
             for row in read("gold.dim_administrative_unit")}
    sources = {row["source_sk"]: row for row in read("gold.dim_data_source")}
    destinations = {row["destination_sk"]: row for row in read("gold.dim_destination")}
    registry = {row["source_name"]: row for row in db.fetch_all(
        "SELECT source_name, redistribution_policy, terms_url, tos_approved, is_active FROM data_sources"
    )} if for_export else {}
    mapped_sources: dict[str, set[str]] = defaultdict(set)
    restricted = set()
    if for_export:
        for mapping in read("silver.destination_source_mappings"):
            mapped_sources[mapping["destination_id"]].add(mapping["source_name"])
        restricted = {record["destination_id"] for record in read("silver.destinations")
                      if record.get("redistribution_policy") == "INTERNAL_ONLY"}
    pinned_sources = {row["source_name"]: row for row in sources.values()}
    grouped: dict[str, list[dict]] = defaultdict(list)
    for row in read("gold.fct_poi_snapshot_daily"):
        if row["date_key"] != day:
            continue
        destination = destinations.get(row["destination_sk"], {})
        province = admin.get(row["admin_unit_sk"]) or destination.get("province_code")
        if province not in baseline:
            continue
        primary = sources[row["source_sk"]]["source_name"]
        if filters.source_name and primary != filters.source_name:
            continue
        names = {primary}
        if for_export:
            if destination.get("destination_id") in restricted:
                continue
            names.update(mapped_sources[destination.get("destination_id", "")])
            if any(not _export_source_allowed(name, registry, pinned_sources) for name in names):
                continue
        grouped[province].append({
            **row,
            "source_names": names,
            "destination_id": destination.get("destination_id"),
            "canonical_name": destination.get("canonical_name"),
            "source_name": primary,
        })

    provinces = []
    for code, row in sorted(baseline.items()):
        pois = grouped[code]
        available_hours = sum(poi["has_opening_hours"] for poi in pois)
        available_prices = sum(poi["has_ticket_price"] for poi in pois)
        count = len(pois)
        names = {name for poi in pois for name in poi["source_names"]}
        provenance = [{
            "source_name": name,
            "license_type": pinned_sources.get(name, {}).get("license_type"),
            **({"terms_url": registry[name].get("terms_url")} if for_export else {}),
        } for name in sorted(names)]
        filtered = for_export or filters.source_name is not None
        metrics = {key: row[key] for key in ("pct_has_hours", "pct_has_price", "pct_stale", "avg_dq_score")}
        if filtered:
            denominator = count or 1
            metrics = {
                "pct_has_hours": round(100 * available_hours / denominator, 2),
                "pct_has_price": round(100 * available_prices / denominator, 2),
                "pct_stale": round(100 * sum(poi["is_stale"] for poi in pois) / denominator, 2),
                "avg_dq_score": round(sum(poi["dq_score"] for poi in pois) / denominator, 2),
            }
        provinces.append({
            "release_id": release["release_id"],
            "snapshot_id": str(release["gold_snapshots"]["gold.fct_provincial_coverage"]),
            "date_key": day,
            "province_code": code,
            "province_name": row["province_name"],
            "total_pois": count if filtered else row["total_pois"],
            "missing_hours": count - available_hours,
            "missing_price": count - available_prices,
            **metrics,
            "quarantine_count": None if filtered else row["quarantine_count"],
            "source_provenance": json.dumps(provenance, ensure_ascii=False),
        })
    result = {"release_id": release["release_id"], "processing_date": release["processing_date"], "date_key": day,
              "province_count": len(provinces), "provinces": provinces}
    if for_export:
        return result

    def in_metric_scope(row):
        return first <= row["date_key"] <= last and (
            not filters.province_code or admin.get(row["admin_unit_sk"]) == filters.province_code
        )

    searches = [row for row in read("gold.fct_search_demand_daily") if in_metric_scope(row)]
    demand = defaultdict(lambda: {"search_count": 0, "zero_result_count": 0})
    for row in searches:
        demand[row["date_key"]]["search_count"] += row["search_count"]
        demand[row["date_key"]]["zero_result_count"] += row["zero_result_count"]
    clicks = dict.fromkeys(("HOTEL", "FOOD", "ACTIVITY", "TRANSPORT"), 0)
    for row in read("gold.fct_affiliate_attribution_daily"):
        if row["service_group"] in clicks and in_metric_scope(row):
            clicks[row["service_group"]] += row["click_count"]
    pois = sorted((poi for poi in grouped.get(filters.province_code, []) if poi["destination_id"]),
                  key=lambda poi: (poi["canonical_name"], poi["destination_id"]))
    return {**result, "source_names": sorted(pinned_sources),
            "search_count": sum(row["search_count"] for row in searches),
            "zero_result_count": sum(row["zero_result_count"] for row in searches),
            "search_demand_daily": [{"date_key": day, **counts} for day, counts in sorted(demand.items())],
            "affiliate_clicks": clicks,
            "destinations": {"total": len(pois), "items": [
                {key: poi[key] for key in ("destination_id", "canonical_name", "source_name", "has_opening_hours", "has_ticket_price")}
                for poi in pois[filters.offset:filters.offset + filters.limit]]}}


def _export_source_allowed(name, registry, pinned_sources) -> bool:
    current = registry.get(name, {})
    pinned = pinned_sources.get(name, {})
    return (current.get("redistribution_policy") in {"PUBLIC_OK", "ATTRIBUTION_REQUIRED"}
            and bool(current.get("tos_approved") and current.get("is_active") and pinned.get("tos_approved") and pinned.get("is_active")))
