"""7 grounded tools for Thin AI Travel Demo (Gold PostGIS + Valhalla with graceful fallback)."""

from __future__ import annotations

from itertools import permutations
from typing import Any

import httpx

from app.core.pii import normalize_vi_text
from app.modules.demo_ai.geo import haversine_km
from app.modules.demo_ai.intent import choose_area, prompt_words
from pipelines.tripmind_de.attribute_parser import DAY_LABELS, DAYS, closed_days, describe_opening_hours

TOWN_RADIUS_KM = 25.0
VISIT_SLOTS = ("08:30", "11:00", "14:00", "16:30", "18:30")
VISIT_MINUTES = 90


def decode_valhalla_polyline6(encoded: str) -> list[list[float]]:
    """Decode a Valhalla precision-6 encoded polyline into GeoJSON [lng, lat] pairs."""
    if not encoded:
        return []
    coordinates: list[list[float]] = []
    index = 0
    lat = 0
    lng = 0
    length = len(encoded)
    while index < length:
        for is_lng in (False, True):
            shift = 0
            result = 0
            while index < length:
                byte = ord(encoded[index]) - 63
                index += 1
                result |= (byte & 0x1F) << shift
                shift += 5
                if byte < 0x20:
                    break
            delta = ~(result >> 1) if (result & 1) else (result >> 1)
            if is_lng:
                lng += delta
            else:
                lat += delta
        coordinates.append([round(lng / 1_000_000.0, 6), round(lat / 1_000_000.0, 6)])
    return coordinates


def _extract_valhalla_geometry(trip_payload: dict[str, Any]) -> dict[str, Any] | None:
    """Decode Valhalla leg shapes into a GeoJSON LineString when available."""
    legs = trip_payload.get("legs")
    if not isinstance(legs, list):
        return None
    coords: list[list[float]] = []
    for leg in legs:
        if not isinstance(leg, dict):
            continue
        shape = leg.get("shape")
        if not isinstance(shape, str) or not shape:
            continue
        decoded = decode_valhalla_polyline6(shape)
        for pt in decoded:
            if not coords or coords[-1] != pt:
                coords.append(pt)
    if len(coords) < 2:
        return None
    return {"type": "LineString", "coordinates": coords}


def can_be_visited(poi: dict[str, Any]) -> bool:
    """False only when the known opening hours never cover any of the visiting times."""
    missed = [closed_days(poi.get("opening_hours_json"), slot, VISIT_MINUTES) for slot in VISIT_SLOTS]
    return any(days is None or len(days) < len(DAYS) for days in missed)


class GroundedTravelTools:
    """7-tool boundary enforcing zero-hallucination against Gold DB."""

    def __init__(self, db: Any, valhalla_url: str, redis_store: Any = None) -> None:
        self._db = db
        self._valhalla_url = valhalla_url.rstrip("/")
        self._redis = redis_store

    def resolve_admin_unit(self, query: str) -> dict[str, Any] | None:
        """Find the province named in the prompt, with the location of the town when one is named."""
        words = [normalize_vi_text(word) for word in prompt_words(query)]
        if not words:
            return None
        units = self._db.fetch_all(
            """
            SELECT label, id, unit_code, name, level_type, province_id, province_code, province_name,
                   CASE WHEN level_type = 'PROVINCE_CITY' THEN 0
                        ELSE (SELECT COUNT(*) FROM destinations p
                              WHERE p.administrative_unit_id = named.id::uuid AND p.serving_active = TRUE)::int
                   END AS places
            FROM (
                SELECT names.label, au.id::text AS id, au.unit_code, au.name, au.level_type,
                       COALESCE(parent.id, au.id)::text AS province_id,
                       COALESCE(parent.unit_code, au.unit_code) AS province_code,
                       COALESCE(parent.name, au.name) AS province_name,
                       TRIM(regexp_replace(
                           regexp_replace(names.normalized, '^(thanh pho|tinh|phuong|xa|dac khu) ', ''), '[^a-z0-9]+', ' ', 'g'
                       )) AS bare
                FROM administrative_units au
                LEFT JOIN administrative_units parent ON parent.id = au.parent_id
                JOIN LATERAL (
                    SELECT au.name AS label, au.normalized_name AS normalized
                    UNION
                    SELECT aua.alias_name, aua.normalized_alias FROM administrative_unit_aliases aua
                    WHERE aua.administrative_unit_id = au.id AND au.level_type = 'PROVINCE_CITY'
                ) names ON TRUE
                WHERE au.is_current = TRUE
            ) named
            WHERE bare <> '' AND (POSITION(' ' || bare || ' ' IN %s) > 0 OR REPLACE(bare, ' ', '') = ANY(%s))
            """,
            (f" {' '.join(words)} ", words),
        )
        area = choose_area(query, units)
        if area is None or not area["town"]:
            return area
        # A merged province is large; the places already filed under the town show where the town is.
        center = self._db.fetch_one(
            """
            SELECT AVG(ST_Y(d.location::geometry))::float AS latitude, AVG(ST_X(d.location::geometry))::float AS longitude
            FROM destinations d
            JOIN administrative_units au ON au.id = d.administrative_unit_id
            WHERE d.serving_active = TRUE AND d.province_code = %s
              AND POSITION(%s IN ' ' || au.normalized_name || ' ') > 0
            """,
            (area["unit_code"], f" {normalize_vi_text(area['town'])} "),
        )
        return {**area, **center} if center and center["latitude"] is not None else {**area, "town": None}

    def search_gold_destinations(
        self,
        admin_unit_code: str | None = None,
        limit: int = 5,
        category: str | None = None,
        near: tuple[float, float] | None = None,
        per_category: bool = False,
    ) -> list[dict[str, Any]]:
        """Best-documented places; within reach of `near`, and up to `limit` of each kind, when asked."""
        clauses = ["d.serving_active = TRUE", "COALESCE(d.redistribution_policy, 'PUBLIC_OK') <> 'INTERNAL_ONLY'"]
        params: list[Any] = []
        if admin_unit_code:
            clauses.append("d.province_code = %s")
            params.append(admin_unit_code)
        if category:
            clauses.append("d.category = %s")
            params.append(category)
        if near:
            clauses.append("ST_Distance(d.location, ST_SetSRID(ST_MakePoint(%s, %s), 4326)::geography) <= %s")
            params.extend([near[1], near[0], TOWN_RADIUS_KM * 1000.0])
        params.append(limit)
        where_sql = " AND ".join(clauses)
        return self._db.fetch_all(
            f"""
            SELECT destination_id, canonical_name, category, latitude, longitude, province_code, opening_hours_json,
                   estimated_ticket_price_vnd, verification_status, data_quality_score, primary_source, updated_at
            FROM (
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
                    d.updated_at,
                    ROW_NUMBER() OVER (
                        {"PARTITION BY d.category" if per_category else ""}
                        ORDER BY d.data_quality_score DESC, d.canonical_name ASC
                    ) AS position
                FROM destinations d
                WHERE {where_sql}
            ) ranked
            WHERE position <= %s
            ORDER BY data_quality_score DESC, canonical_name ASC
            """,
            tuple(params),
        )

    def route_segment(
        self,
        origin: tuple[float, float],
        dest: tuple[float, float],
        transport_mode: str = "CAR",
    ) -> dict[str, Any]:
        cache_key = f"route:{transport_mode}:{origin[0]:.5f},{origin[1]:.5f}:{dest[0]:.5f},{dest[1]:.5f}"
        if self._redis is not None:
            try:
                cached = self._redis.get_json(cache_key)
                if (
                    isinstance(cached, dict)
                    and cached.get("routing_engine") == "valhalla"
                    and cached.get("routing_status", "OK") == "OK"
                ):
                    return {**cached, "cache_hit": True}
            except Exception:
                pass

        costing = {"CAR": "auto", "MOTORCYCLE": "motorcycle", "WALKING": "pedestrian"}.get(
            transport_mode, "auto"
        )
        result: dict[str, Any] | None = None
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
                payload = resp.json()
                trip_payload = payload["trip"] if isinstance(payload, dict) else None
                summary = trip_payload.get("summary") if isinstance(trip_payload, dict) else None
                if isinstance(summary, dict) and "length" in summary and "time" in summary:
                    result = {
                        "distance_km": round(float(summary["length"]), 2),
                        "duration_minutes": round(float(summary["time"]) / 60.0, 1),
                        "routing_engine": "valhalla",
                        "routing_status": "OK",
                        "is_estimated": False,
                        "geometry": _extract_valhalla_geometry(trip_payload),
                        "error_code": None,
                    }
        except Exception:
            pass

        if result is not None:
            if self._redis is not None:
                try:
                    self._redis.set_json(cache_key, result, ttl_seconds=3600)
                except Exception:
                    pass
            return {**result, "cache_hit": False}

        km = round(haversine_km(origin[0], origin[1], dest[0], dest[1]), 2)
        speed_kmh = {"CAR": 40.0, "MOTORCYCLE": 35.0, "WALKING": 4.5}.get(transport_mode, 35.0)
        return {
            "distance_km": None,
            "duration_minutes": None,
            "estimated_distance_km": km,
            "estimated_duration_minutes": round((km / speed_kmh) * 60.0, 1),
            "routing_engine": "unavailable",
            "routing_status": "ROUTING_UNAVAILABLE",
            "is_estimated": True,
            "geometry": None,
            "error_code": "ROUTING_UNAVAILABLE",
            "error_detail": "Valhalla routing engine is unavailable; straight-line estimate is not a verified road route.",
            "cache_hit": False,
        }

    def find_plan_b_alternatives(
        self,
        destination_id: str,
        exclude_ids: list[str] | None = None,
        radius_km: float = 5.0,
        limit: int = 5,
    ) -> list[dict[str, Any]]:
        """Find nearby Gold destinations as Plan B alternatives around a target POI."""
        excluded = list({destination_id, *(exclude_ids or [])})
        return self._db.fetch_all(
            """
            SELECT
                d.id::text AS destination_id,
                d.canonical_name,
                d.category,
                ST_Y(d.location::geometry) AS latitude,
                ST_X(d.location::geometry) AS longitude,
                d.province_code,
                d.estimated_ticket_price_vnd,
                d.data_quality_score,
                d.verification_status,
                ROUND((ST_Distance(d.location, target.location) / 1000.0)::numeric, 2)::float AS distance_km
            FROM destinations d
            CROSS JOIN (
                SELECT location FROM destinations WHERE id = %s::uuid AND serving_active = TRUE
            ) target
            WHERE d.serving_active = TRUE AND NOT (d.id::text = ANY(%s))
              AND ST_DWithin(d.location, target.location, %s)
            ORDER BY ST_Distance(d.location, target.location) ASC, d.data_quality_score DESC
            LIMIT %s
            """,
            (destination_id, excluded, radius_km * 1000.0, limit),
        )

    def validate_itinerary(self, destination_ids: list[str]) -> bool:
        """Verify 100% of destination_ids exist in Gold DB (zero-hallucination post-check)."""
        if not destination_ids:
            return False
        rows = self._db.fetch_all(
            "SELECT id::text AS id FROM destinations WHERE id::text = ANY(%s) AND serving_active = TRUE",
            (destination_ids,),
        )
        found = {r["id"] for r in rows}
        return all(did in found for did in destination_ids)

    def check_opening_hours_feasibility(
        self,
        pois: list[dict[str, Any]],
        num_days: int = 1,
    ) -> dict[str, Any]:
        """Give every stop a day and a time inside its opening hours, and report what does not fit."""
        days = max(1, int(num_days))
        by_day: dict[int, list[dict[str, Any]]] = {}
        for idx, poi in enumerate(pois):
            by_day.setdefault(int(poi.get("day_number") or (idx % days) + 1), []).append(poi)

        scheduled_stops: list[dict[str, Any]] = []
        warnings: list[str] = []
        feasible = bool(pois)
        for day_number in sorted(by_day):
            stops = by_day[day_number]
            closed = [[closed_days(poi.get("opening_hours_json"), slot, VISIT_MINUTES) for slot in VISIT_SLOTS] for poi in stops]
            if len(stops) <= len(VISIT_SLOTS):
                # At most 5 stops and 5 slots: compare every assignment, keeping the given order when it makes no difference.
                slots = min(permutations(range(len(VISIT_SLOTS)), len(stops)), key=lambda chosen: (
                    sum(len(closed[i][slot] or ()) for i, slot in enumerate(chosen)),
                    sum(abs(slot - i) for i, slot in enumerate(chosen)),
                ))
            else:
                slots = tuple(i % len(VISIT_SLOTS) for i in range(len(stops)))
            for order, i in enumerate(sorted(range(len(stops)), key=lambda i: slots[i]), start=1):
                poi, slot, missed = stops[i], VISIT_SLOTS[slots[i]], closed[i][slots[i]]
                name = poi.get("canonical_name") or poi.get("destination_id")
                if missed is None:
                    warnings.append(f"{name}: chưa có giờ mở cửa xác minh.")
                elif len(missed) == len(DAYS):
                    feasible = False
                    warnings.append(f"{name}: có thể đóng cửa lúc {slot} (giờ mở cửa: {describe_opening_hours(poi['opening_hours_json'])}).")
                elif missed:
                    warnings.append(f"{name}: không mở cửa lúc {slot} vào {', '.join(DAY_LABELS[day] for day in missed)}.")
                scheduled_stops.append(
                    {
                        **poi,
                        "day_number": day_number,
                        "stop_order": order,
                        "planned_time": slot,
                        "duration_minutes": VISIT_MINUTES,
                        "hours_verified": missed is not None,
                    }
                )
        empty = [str(day) for day in range(1, days + 1) if day not in by_day]
        if pois and empty:
            warnings.append(f"Chưa tìm đủ địa điểm phù hợp cho ngày {', '.join(empty)}.")
        return {
            "feasible": feasible,
            "num_days": days,
            "scheduled_stops": scheduled_stops,
            "warnings": warnings,
        }

    def suggest_free_time_near_stay(
        self,
        stay_lat: float,
        stay_lng: float,
        exclude_ids: list[str] | None = None,
        free_minutes: int = 120,
        radius_km: float = 3.0,
        limit: int = 3,
    ) -> list[dict[str, Any]]:
        """Suggest nearby public Gold POIs around the traveler's accommodation for free-time windows."""
        excluded = list(exclude_ids or [])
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
                d.primary_source,
                d.updated_at,
                ROUND((ST_Distance(d.location, ST_SetSRID(ST_MakePoint(%s, %s), 4326)::geography) / 1000.0)::numeric, 2)::float AS distance_km
            FROM destinations d
            WHERE d.serving_active = TRUE
              AND COALESCE(d.redistribution_policy, 'PUBLIC_OK') <> 'INTERNAL_ONLY'
              AND NOT (d.id::text = ANY(%s))
              AND ST_DWithin(d.location, ST_SetSRID(ST_MakePoint(%s, %s), 4326)::geography, %s)
            ORDER BY distance_km ASC, d.data_quality_score DESC
            LIMIT %s
            """,
            (stay_lng, stay_lat, excluded, stay_lng, stay_lat, radius_km * 1000.0, limit),
        )
