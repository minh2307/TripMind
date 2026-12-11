"""Pure business logic for User Trips, stop ordering, route calculation, and snapshot building."""

from __future__ import annotations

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
    engines: list[str] = []

    for idx in range(len(hydrated_stops) - 1):
        origin_stop = hydrated_stops[idx]
        dest_stop = hydrated_stops[idx + 1]
        seg = route_fn(
            (float(origin_stop["latitude"]), float(origin_stop["longitude"])),
            (float(dest_stop["latitude"]), float(dest_stop["longitude"])),
            transport_mode,
        )
        dist = float(seg.get("distance_km", 0.0))
        dur = float(seg.get("duration_minutes", 0.0))
        total_distance_km += dist
        total_duration_minutes += dur
        engine = str(seg.get("routing_engine", "unknown"))
        if engine not in engines:
            engines.append(engine)
        segments.append(
            {
                "from_destination_id": origin_stop["destination_id"],
                "to_destination_id": dest_stop["destination_id"],
                "from_name": origin_stop.get("canonical_name"),
                "to_name": dest_stop.get("canonical_name"),
                **seg,
            }
        )

    return {
        "route_segments": segments,
        "total_distance_km": round(total_distance_km, 2),
        "total_duration_minutes": round(total_duration_minutes, 1),
        "routing_engines": engines,
    }


def build_itinerary_snapshot(
    trip: dict[str, Any],
    stops: list[dict[str, Any]],
    route_summary: dict[str, Any],
) -> dict[str, Any]:
    """Build itinerary JSON compatible with demo_itinerary_drafts & shared-trips read-only view."""
    return {
        "status": "PROPOSED",
        "trip_id": str(trip["id"]),
        "title": trip["title"],
        "transport_mode": trip["transport_mode"],
        "stops": stops,
        "route_segments": route_summary["route_segments"],
        "total_distance_km": route_summary["total_distance_km"],
        "total_duration_minutes": route_summary["total_duration_minutes"],
        "grounded_100_pct": True,
    }
