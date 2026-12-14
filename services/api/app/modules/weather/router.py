"""FastAPI endpoints for weather forecasts (Guest daily & Guide hourly)."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from fastapi import APIRouter, Depends, Query, Request

from app.core.errors import ProblemException
from app.core.security import AuthContext, hash_api_key, resolve_caller_context
from app.modules.guide_affiliate.service import fetch_live_shared_by_token_hash
from app.modules.weather.service import (
    VN_TZ,
    fetch_daily_forecast,
    fetch_hourly_forecast,
    resolve_province_coords,
    resolve_stops_coords,
)

router = APIRouter(prefix="/api/v1", tags=["Weather"])


@router.get("/weather/forecast")
def get_weather_forecast(
    request: Request,
    lat: float | None = Query(default=None, ge=-90.0, le=90.0),
    lng: float | None = Query(default=None, ge=-180.0, le=180.0),
    province_code: str | None = Query(default=None, max_length=16),
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    mode: str = Query(default="daily", pattern="^(daily|hourly)$"),
    hours: int = Query(default=8, ge=1, le=24),
    _caller: AuthContext = Depends(resolve_caller_context),
) -> dict[str, Any]:
    """Return daily or hourly weather forecast by coordinates or province_code."""
    coords: tuple[float, float] | None = None
    if lat is not None and lng is not None:
        coords = (lat, lng)
    elif province_code:
        coords = resolve_province_coords(getattr(request.app.state, "db", None), province_code)

    if coords is None:
        raise ProblemException(
            status=422,
            title="Missing Location",
            error_code="WEATHER_LOCATION_REQUIRED",
            detail="Provide either lat/lng or a valid province_code.",
        )

    today_vn = datetime.now(VN_TZ).date()
    eff_start = start_date or today_vn
    eff_end = end_date or eff_start
    redis_store = getattr(request.app.state, "redis", None)

    if mode == "hourly":
        return fetch_hourly_forecast(
            coords[0],
            coords[1],
            target_date=eff_start,
            hours=hours,
            redis_store=redis_store,
        )
    return fetch_daily_forecast(
        coords[0],
        coords[1],
        eff_start,
        eff_end,
        redis_store=redis_store,
    )


@router.get("/shared/{shareToken}/weather")
def get_shared_trip_weather(shareToken: str, request: Request) -> dict[str, Any]:
    """Public read-only weather forecast for a valid ShareLink or Live Itinerary token."""
    db = request.app.state.db
    redis_store = getattr(request.app.state, "redis", None)
    token_hash = hash_api_key(shareToken)
    today_vn = datetime.now(VN_TZ).date()

    link = db.fetch_one(
        """
        SELECT sl.trip_id::text AS trip_id, t.start_date, t.end_date,
               sl.revoked_at, (sl.expires_at <= NOW()) AS is_expired,
               d.itinerary_json
        FROM demo_share_links sl
        JOIN demo_trips t ON t.id = sl.trip_id
        JOIN demo_itinerary_drafts d ON d.id = sl.draft_id
        WHERE sl.token_hash = %s
        """,
        (token_hash,),
    )
    if link:
        if link.get("revoked_at") is not None or link.get("is_expired"):
            raise ProblemException(
                status=410,
                title="ShareLink Expired",
                error_code="SHARE_LINK_EXPIRED",
                detail="This share link has expired or been revoked.",
            )
        stops = (link.get("itinerary_json") or {}).get("stops") or []
        coords = resolve_stops_coords(stops)
        if coords is None:
            return {
                "status": "NO_STOPS",
                "source": "open-meteo",
                "cache_hit": False,
                "days": [],
                "has_rain_warning": False,
                "message": "Chưa có tọa độ điểm dừng để xem dự báo thời tiết.",
            }
        start_d = link["start_date"] or today_vn
        end_d = link["end_date"] or start_d
        return fetch_daily_forecast(coords[0], coords[1], start_d, end_d, redis_store=redis_store)

    live = fetch_live_shared_by_token_hash(db, token_hash)
    if not live:
        raise ProblemException(
            status=404,
            title="ShareLink Not Found",
            error_code="SHARE_LINK_NOT_FOUND",
            detail="Shared itinerary link was not found.",
        )
    if live.get("share_revoked_at") is not None or live.get("is_expired"):
        raise ProblemException(
            status=410,
            title="Live Share Expired",
            error_code="LIVE_SHARE_EXPIRED_OR_REVOKED",
            detail="Live shared itinerary link is expired or revoked.",
        )

    coords: tuple[float, float] | None = None
    if live.get("pickup_pin_lat") is not None and live.get("pickup_pin_lng") is not None:
        coords = (float(live["pickup_pin_lat"]), float(live["pickup_pin_lng"]))
    else:
        live_stops = live.get("active_stops_json") or []
        dest_ids = [str(s["destination_id"]) for s in live_stops if s.get("destination_id")]
        if dest_ids:
            row = db.fetch_one(
                """
                SELECT AVG(ST_Y(location::geometry))::float AS latitude,
                       AVG(ST_X(location::geometry))::float AS longitude
                FROM destinations
                WHERE id::text = ANY(%s)
                """,
                (dest_ids,),
            )
            if row and row.get("latitude") is not None and row.get("longitude") is not None:
                coords = (float(row["latitude"]), float(row["longitude"]))

    if coords is None:
        return {
            "status": "NO_STOPS",
            "source": "open-meteo",
            "cache_hit": False,
            "days": [],
            "has_rain_warning": False,
            "message": "Chưa có tọa độ điểm đón hoặc điểm dừng.",
        }
    return fetch_daily_forecast(coords[0], coords[1], today_vn, today_vn, redis_store=redis_store)
