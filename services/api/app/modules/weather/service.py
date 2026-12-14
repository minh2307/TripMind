"""Weather forecast service backed by Open-Meteo with Redis caching and graceful degradation."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, datetime, timedelta, timezone
from typing import Any

import httpx

OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"
VN_TZ = timezone(timedelta(hours=7))
RAIN_WARNING_PROB_PCT = 60
FORECAST_HORIZON_DAYS = 15  # 16 days inclusive: today .. today + 15
DAILY_CACHE_TTL_SECONDS = 3600
HOURLY_CACHE_TTL_SECONDS = 1800

PROVINCE_FALLBACK_COORDS: dict[str, tuple[float, float]] = {
    "01": (21.0285, 105.8542),  # Ha Noi
    "48": (16.0544, 108.2022),  # Da Nang
    "68": (11.9404, 108.4583),  # Lam Dong / Da Lat
    "79": (10.7769, 106.7009),  # TP. HCM
    "91": (10.2899, 103.9840),  # An Giang / Phu Quoc
}

WeatherFetcher = Callable[[str, dict[str, Any]], dict[str, Any]]


def classify_wmo_code(code: int | None) -> tuple[str, str]:
    """Map WMO weather code to concise Vietnamese label and icon key."""
    if code is None:
        return ("Chưa rõ", "cloud")
    if code == 0:
        return ("Trời quang", "sun")
    if code in {1, 2, 3}:
        return ("Ít mây" if code == 1 else "Có mây", "cloud_sun")
    if code in {45, 48}:
        return ("Sương mù", "fog")
    if code in {51, 53, 55, 56, 57}:
        return ("Mưa phùn", "rain")
    if code in {61, 63, 65, 66, 67, 80, 81, 82}:
        return ("Mưa vừa" if code in {63, 81} else "Có mưa", "rain")
    if code in {95, 96, 99}:
        return ("Dông sét", "storm")
    return ("Nhiều mây", "cloud")


def _is_rain_risk(code: int | None, precip_prob: int | None) -> bool:
    if precip_prob is not None and precip_prob >= RAIN_WARNING_PROB_PCT:
        return True
    return code in {63, 65, 67, 81, 82, 95, 96, 99}


def _default_open_meteo_get(url: str, params: dict[str, Any]) -> dict[str, Any]:
    resp = httpx.get(url, params=params, timeout=4.0)
    resp.raise_for_status()
    data = resp.json()
    return data if isinstance(data, dict) else {}


def _read_cache(redis_store: Any, key: str) -> dict[str, Any] | None:
    if redis_store is None:
        return None
    try:
        cached = redis_store.get_json(key)
        if isinstance(cached, dict):
            return {**cached, "cache_hit": True}
    except Exception:
        return None
    return None


def _write_cache(redis_store: Any, key: str, payload: dict[str, Any], ttl_seconds: int) -> None:
    if redis_store is None:
        return
    try:
        redis_store.set_json(key, payload, ttl_seconds=ttl_seconds)
    except Exception:
        pass


def fetch_daily_forecast(
    latitude: float,
    longitude: float,
    start_date: date,
    end_date: date,
    *,
    redis_store: Any = None,
    fetcher: WeatherFetcher | None = None,
    today: date | None = None,
) -> dict[str, Any]:
    """Fetch daily forecast within Open-Meteo's 16-day window; never invent out-of-range data."""
    if end_date < start_date:
        start_date, end_date = end_date, start_date

    ref_today = today or datetime.now(VN_TZ).date()
    horizon_start = ref_today - timedelta(days=1)
    horizon_end = ref_today + timedelta(days=FORECAST_HORIZON_DAYS)

    if end_date < horizon_start or start_date > horizon_end:
        return {
            "status": "OUT_OF_RANGE",
            "source": "open-meteo",
            "cache_hit": False,
            "days": [],
            "has_rain_warning": False,
            "message": "Dự báo thời tiết chi tiết chỉ hỗ trợ tối đa 16 ngày tới.",
        }

    req_start = max(start_date, horizon_start)
    req_end = min(end_date, horizon_end)
    is_partial = req_start > start_date or req_end < end_date

    cache_key = (
        f"weather:daily:{latitude:.2f},{longitude:.2f}:"
        f"{req_start.isoformat()}:{req_end.isoformat()}"
    )
    cached = _read_cache(redis_store, cache_key)
    if cached is not None:
        return cached

    fetch_fn = fetcher or _default_open_meteo_get
    params = {
        "latitude": round(latitude, 4),
        "longitude": round(longitude, 4),
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max",
        "timezone": "Asia/Ho_Chi_Minh",
        "start_date": req_start.isoformat(),
        "end_date": req_end.isoformat(),
    }

    try:
        raw = fetch_fn(OPEN_METEO_URL, params)
    except Exception:
        return {
            "status": "UNAVAILABLE",
            "source": "open-meteo",
            "cache_hit": False,
            "days": [],
            "has_rain_warning": False,
            "message": "Tạm thời chưa tải được dữ liệu thời tiết.",
        }

    daily = raw.get("daily") if isinstance(raw, dict) else None
    if not isinstance(daily, dict):
        return {
            "status": "UNAVAILABLE",
            "source": "open-meteo",
            "cache_hit": False,
            "days": [],
            "has_rain_warning": False,
            "message": "Dữ liệu thời tiết tạm thời không khả dụng.",
        }

    times = daily.get("time") or []
    codes = daily.get("weather_code") or []
    t_mins = daily.get("temperature_2m_min") or []
    t_maxs = daily.get("temperature_2m_max") or []
    probs = daily.get("precipitation_probability_max") or []

    days: list[dict[str, Any]] = []
    for idx, day_str in enumerate(times):
        code = int(codes[idx]) if idx < len(codes) and codes[idx] is not None else None
        t_min = float(t_mins[idx]) if idx < len(t_mins) and t_mins[idx] is not None else None
        t_max = float(t_maxs[idx]) if idx < len(t_maxs) and t_maxs[idx] is not None else None
        prob = int(probs[idx]) if idx < len(probs) and probs[idx] is not None else None
        label, icon = classify_wmo_code(code)
        rain_warning = _is_rain_risk(code, prob)
        days.append(
            {
                "date": day_str,
                "weather_code": code,
                "condition_label": label,
                "icon": icon,
                "temp_min_c": round(t_min, 1) if t_min is not None else None,
                "temp_max_c": round(t_max, 1) if t_max is not None else None,
                "precip_prob_pct": prob,
                "is_rain_warning": rain_warning,
            }
        )

    result: dict[str, Any] = {
        "status": "PARTIAL" if is_partial else "AVAILABLE",
        "source": "open-meteo",
        "cache_hit": False,
        "days": days,
        "has_rain_warning": any(d["is_rain_warning"] for d in days),
        "message": "Chỉ hiển thị dự báo trong 16 ngày tới." if is_partial else None,
    }
    _write_cache(redis_store, cache_key, result, DAILY_CACHE_TTL_SECONDS)
    return result


def fetch_hourly_forecast(
    latitude: float,
    longitude: float,
    *,
    target_date: date | None = None,
    hours: int = 8,
    redis_store: Any = None,
    fetcher: WeatherFetcher | None = None,
    now_local: datetime | None = None,
) -> dict[str, Any]:
    """Fetch hourly forecast slots for Guide live-tour coordination."""
    now_vn = now_local or datetime.now(VN_TZ)
    day = target_date or now_vn.date()
    horizon_end = now_vn.date() + timedelta(days=FORECAST_HORIZON_DAYS)

    if day < now_vn.date() - timedelta(days=1) or day > horizon_end:
        return {
            "status": "OUT_OF_RANGE",
            "source": "open-meteo",
            "cache_hit": False,
            "date": day.isoformat(),
            "slots": [],
            "has_rain_warning": False,
            "message": "Dự báo theo giờ chỉ hỗ trợ tối đa 16 ngày tới.",
        }

    start_hour = now_vn.hour if day == now_vn.date() else 6
    cache_key = (
        f"weather:hourly:{latitude:.2f},{longitude:.2f}:"
        f"{day.isoformat()}:{start_hour:02d}:{hours}"
    )
    cached = _read_cache(redis_store, cache_key)
    if cached is not None:
        return cached

    fetch_fn = fetcher or _default_open_meteo_get
    params = {
        "latitude": round(latitude, 4),
        "longitude": round(longitude, 4),
        "hourly": "weather_code,temperature_2m,precipitation_probability",
        "timezone": "Asia/Ho_Chi_Minh",
        "start_date": day.isoformat(),
        "end_date": day.isoformat(),
    }

    try:
        raw = fetch_fn(OPEN_METEO_URL, params)
    except Exception:
        return {
            "status": "UNAVAILABLE",
            "source": "open-meteo",
            "cache_hit": False,
            "date": day.isoformat(),
            "slots": [],
            "has_rain_warning": False,
            "message": "Tạm thời chưa tải được dự báo theo giờ.",
        }

    hourly = raw.get("hourly") if isinstance(raw, dict) else None
    if not isinstance(hourly, dict):
        return {
            "status": "UNAVAILABLE",
            "source": "open-meteo",
            "cache_hit": False,
            "date": day.isoformat(),
            "slots": [],
            "has_rain_warning": False,
            "message": "Dữ liệu thời tiết theo giờ tạm thời không khả dụng.",
        }

    times = hourly.get("time") or []
    codes = hourly.get("weather_code") or []
    temps = hourly.get("temperature_2m") or []
    probs = hourly.get("precipitation_probability") or []

    slots: list[dict[str, Any]] = []
    for idx, ts in enumerate(times):
        if not isinstance(ts, str) or "T" not in ts:
            continue
        hhmm = ts.split("T", 1)[1][:5]
        try:
            slot_hour = int(hhmm.split(":", 1)[0])
        except ValueError:
            continue
        if slot_hour < start_hour:
            continue

        code = int(codes[idx]) if idx < len(codes) and codes[idx] is not None else None
        temp = float(temps[idx]) if idx < len(temps) and temps[idx] is not None else None
        prob = int(probs[idx]) if idx < len(probs) and probs[idx] is not None else None
        label, icon = classify_wmo_code(code)
        rain_warning = _is_rain_risk(code, prob)
        slots.append(
            {
                "time": hhmm,
                "weather_code": code,
                "condition_label": label,
                "icon": icon,
                "temp_c": round(temp, 1) if temp is not None else None,
                "precip_prob_pct": prob,
                "is_rain_warning": rain_warning,
            }
        )
        if len(slots) >= hours:
            break

    result: dict[str, Any] = {
        "status": "AVAILABLE",
        "source": "open-meteo",
        "cache_hit": False,
        "date": day.isoformat(),
        "slots": slots,
        "has_rain_warning": any(s["is_rain_warning"] for s in slots),
        "message": None,
    }
    _write_cache(redis_store, cache_key, result, HOURLY_CACHE_TTL_SECONDS)
    return result


def resolve_province_coords(db: Any, province_code: str) -> tuple[float, float] | None:
    """Resolve representative lat/lng for a province from active Gold POIs with fallback."""
    code = province_code.strip()
    if db is not None:
        row = db.fetch_one(
            """
            SELECT
                AVG(ST_Y(location::geometry))::float AS latitude,
                AVG(ST_X(location::geometry))::float AS longitude
            FROM destinations
            WHERE province_code = %s AND serving_active = TRUE
            """,
            (code,),
        )
        if row and row.get("latitude") is not None and row.get("longitude") is not None:
            return (float(row["latitude"]), float(row["longitude"]))
    return PROVINCE_FALLBACK_COORDS.get(code)


def resolve_stops_coords(stops: list[dict[str, Any]]) -> tuple[float, float] | None:
    """Compute representative centroid lat/lng from hydrated stops."""
    coords = [
        (float(s["latitude"]), float(s["longitude"]))
        for s in stops
        if s.get("latitude") is not None and s.get("longitude") is not None
    ]
    if not coords:
        return None
    lat = sum(c[0] for c in coords) / len(coords)
    lng = sum(c[1] for c in coords) / len(coords)
    return (lat, lng)
