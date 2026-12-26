"""Pure business logic for User Trips, stop ordering, route calculation, and snapshot building."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Callable


def normalize_and_validate_stops(stops: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Sort stops by (day_number, stop_order) and reject duplicate (day_number, stop_order) slots."""
    seen_slots: set[tuple[int, int]] = set()
    normalized: list[dict[str, Any]] = []
    for item in stops:
        day_number = int(item.get("day_number", 1))
        stop_order = int(item.get("stop_order", 1))
        if day_number < 1 or stop_order < 1:
            raise ValueError("day_number and stop_order must be >= 1.")
        slot = (day_number, stop_order)
        if slot in seen_slots:
            raise ValueError(f"Duplicate stop slot for day {day_number}, order {stop_order}.")
        seen_slots.add(slot)
        normalized.append(
            {
                "destination_id": str(item["destination_id"]),
                "day_number": day_number,
                "stop_order": stop_order,
                "planned_time": item.get("planned_time"),
                "duration_minutes": int(item.get("duration_minutes", 60)),
                "note": item.get("note"),
            }
        )
    normalized.sort(key=lambda s: (s["day_number"], s["stop_order"]))
    return normalized


def compute_trip_route(
    hydrated_stops: list[dict[str, Any]],
    route_fn: Callable[[tuple[float, float], tuple[float, float], str], dict[str, Any]],
    transport_mode: str = "CAR",
) -> dict[str, Any]:
    """Compute sequential route segments and totals across hydrated stops."""
    segments: list[dict[str, Any]] = []
    total_distance_km = 0.0
    total_duration_minutes = 0.0
    estimated_total_distance_km = 0.0
    estimated_total_duration_minutes = 0.0
    engines: list[str] = []
    routing_degraded = False

    for idx in range(len(hydrated_stops) - 1):
        origin_stop = hydrated_stops[idx]
        dest_stop = hydrated_stops[idx + 1]
        seg = route_fn(
            (float(origin_stop["latitude"]), float(origin_stop["longitude"])),
            (float(dest_stop["latitude"]), float(dest_stop["longitude"])),
            transport_mode,
        )
        engine = str(seg.get("routing_engine", "unknown"))
        if engine not in engines:
            engines.append(engine)
        seg_degraded = (
            seg.get("routing_status", "OK") != "OK"
            or bool(seg.get("is_estimated", False))
            or seg.get("distance_km") is None
            or seg.get("duration_minutes") is None
            or engine != "valhalla"
        )
        if seg_degraded:
            routing_degraded = True
            est_dist = seg.get("estimated_distance_km")
            if est_dist is None:
                est_dist = seg.get("distance_km")
            est_dur = seg.get("estimated_duration_minutes")
            if est_dur is None:
                est_dur = seg.get("duration_minutes")
            estimated_total_distance_km += float(est_dist or 0.0)
            estimated_total_duration_minutes += float(est_dur or 0.0)
        else:
            dist = float(seg["distance_km"])
            dur = float(seg["duration_minutes"])
            total_distance_km += dist
            total_duration_minutes += dur
            estimated_total_distance_km += dist
            estimated_total_duration_minutes += dur

        segments.append(
            {
                "from_destination_id": origin_stop["destination_id"],
                "to_destination_id": dest_stop["destination_id"],
                "from_name": origin_stop.get("canonical_name"),
                "to_name": dest_stop.get("canonical_name"),
                **seg,
            }
        )

    result: dict[str, Any] = {
        "route_segments": segments,
        "total_distance_km": None if routing_degraded else round(total_distance_km, 2),
        "total_duration_minutes": None if routing_degraded else round(total_duration_minutes, 1),
        "routing_engines": engines,
        "routing_status": "ROUTING_UNAVAILABLE" if routing_degraded else "OK",
        "routing_degraded": routing_degraded,
        "routing_error_code": "ROUTING_UNAVAILABLE" if routing_degraded else None,
    }
    if routing_degraded:
        result["estimated_total_distance_km"] = round(estimated_total_distance_km, 2)
        result["estimated_total_duration_minutes"] = round(estimated_total_duration_minutes, 1)
    return result


def build_itinerary_snapshot(
    trip: dict[str, Any],
    stops: list[dict[str, Any]],
    route_summary: dict[str, Any],
    snapshot_version: int = 1,
) -> dict[str, Any]:
    """Build itinerary JSON compatible with demo_itinerary_drafts & shared-trips read-only view."""
    routing_degraded = bool(route_summary.get("routing_degraded", False))
    return {
        "status": "PROPOSED",
        "trip_id": str(trip["id"]),
        "title": trip["title"],
        "start_date": str(trip["start_date"]) if trip.get("start_date") is not None else None,
        "end_date": str(trip["end_date"]) if trip.get("end_date") is not None else None,
        "transport_mode": trip["transport_mode"],
        "snapshot_version": max(1, int(snapshot_version)),
        "snapshot_updated_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "stops": stops,
        "route_segments": route_summary["route_segments"],
        "total_distance_km": route_summary["total_distance_km"],
        "total_duration_minutes": route_summary["total_duration_minutes"],
        "routing_status": route_summary.get("routing_status", "ROUTING_UNAVAILABLE" if routing_degraded else "OK"),
        "routing_degraded": routing_degraded,
        "routing_error_code": route_summary.get("routing_error_code"),
        "grounded_100_pct": not routing_degraded,
    }
