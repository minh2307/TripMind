"""7 grounded tools for Thin AI Travel Demo (Gold PostGIS + Valhalla with graceful fallback)."""

from __future__ import annotations

import math
from typing import Any

import httpx

from app.core.pii import normalize_vi_text


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Fallback great-circle distance in km when Valhalla is unavailable."""
    r = 6371.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlmb = math.radians(lng2 - lng1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlmb / 2) ** 2
    return 2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a))


class GroundedTravelTools:
    """7-tool boundary enforcing zero-hallucination against Gold DB."""

    def __init__(self, db: Any, valhalla_url: str) -> None:
        self._db = db
        self._valhalla_url = valhalla_url.rstrip("/")

    def resolve_admin_unit(self, query: str) -> dict[str, Any] | None:
        norm_prompt = normalize_vi_text(query)
        if not norm_prompt:
            return None
        return self._db.fetch_one(
            """
            SELECT au.id::text AS id, au.unit_code, au.name
            FROM administrative_units au
            LEFT JOIN administrative_unit_aliases aua
              ON aua.administrative_unit_id = au.id
            WHERE au.is_current = TRUE
              AND (
                  %s LIKE '%%' || au.normalized_name || '%%'
                  OR (aua.normalized_alias IS NOT NULL AND %s LIKE '%%' || aua.normalized_alias || '%%')
              )
            ORDER BY
                CASE WHEN au.level_type = 'PROVINCE_CITY' THEN 0 ELSE 1 END ASC,
                GREATEST(LENGTH(au.normalized_name), COALESCE(LENGTH(aua.normalized_alias), 0)) DESC
            LIMIT 1
            """,
            (norm_prompt, norm_prompt),
        )

    def search_gold_destinations(self, admin_unit_code: str | None = None, limit: int = 5) -> list[dict[str, Any]]:
        if admin_unit_code:
            return self._db.fetch_all(
                """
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
                    d.primary_source
                FROM destinations d
                WHERE d.province_code = %s
                ORDER BY d.data_quality_score DESC, d.canonical_name ASC
                LIMIT %s
                """,
                (admin_unit_code, limit),
            )
        return self._db.fetch_all(
            """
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
                d.primary_source
            FROM destinations d
            ORDER BY d.data_quality_score DESC, d.canonical_name ASC
            LIMIT %s
            """,
            (limit,),
        )

    def route_segment(
        self,
        origin: tuple[float, float],
        dest: tuple[float, float],
        transport_mode: str = "CAR",
    ) -> dict[str, Any]:
        costing = {"CAR": "auto", "MOTORCYCLE": "motorcycle", "WALKING": "pedestrian"}.get(
            transport_mode, "auto"
        )
        try:
            resp = httpx.post(
                f"{self._valhalla_url}/route",
                json={
                    "locations": [
                        {"lat": origin[0], "lon": origin[1]},
                        {"lat": dest[0], "lon": dest[1]},
                    ],
                    "costing": costing,
                },
                timeout=3.0,
            )
            if resp.status_code == 200:
                summary = resp.json()["trip"]["summary"]
                return {
                    "distance_km": round(float(summary["length"]), 2),
                    "duration_minutes": round(float(summary["time"]) / 60.0, 1),
                    "routing_engine": "valhalla",
                }
        except Exception:
            pass

        km = round(haversine_km(origin[0], origin[1], dest[0], dest[1]), 2)
        speed_kmh = {"CAR": 40.0, "MOTORCYCLE": 35.0, "WALKING": 4.5}.get(transport_mode, 35.0)
        return {
            "distance_km": km,
            "duration_minutes": round((km / speed_kmh) * 60.0, 1),
            "routing_engine": "fallback_haversine",
        }

    def validate_itinerary(self, destination_ids: list[str]) -> bool:
        """Verify 100% of destination_ids exist in Gold DB (zero-hallucination post-check)."""
        if not destination_ids:
            return False
        rows = self._db.fetch_all(
            "SELECT id::text AS id FROM destinations WHERE id::text = ANY(%s)",
            (destination_ids,),
        )
        found = {r["id"] for r in rows}
        return all(did in found for did in destination_ids)
