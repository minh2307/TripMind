"""Conservative source hours and exact VND normalization for nullable Silver fields."""

from __future__ import annotations

import re
from typing import Any

DAYS = ("Mo", "Tu", "We", "Th", "Fr", "Sa", "Su")
MAX_VND = 2**63 - 1


DAY_LABELS = dict(zip(DAYS, ("T2", "T3", "T4", "T5", "T6", "T7", "CN"), strict=True))


def describe_opening_hours(value: Any) -> str:
    """Render stored hours for people; the structured rules stay in the database."""
    raw = value.get("raw") if isinstance(value, dict) else value
    if not raw:
        return "Chưa xác minh"
    text = re.sub(r"\b(?:Mo-Su|Su-Sa)\b", "Hằng ngày", str(raw))
    text = re.sub(r"\b(?:off|closed)\b", "nghỉ", text)
    return re.sub(r"\b(?:Mo|Tu|We|Th|Fr|Sa|Su)\b", lambda match: DAY_LABELS[match.group()], text)


def _weekdays(selector: str) -> list[str] | None:
    days: list[str] = []
    for part in selector.split(","):
        bounds = part.split("-")
        if len(bounds) > 2 or any(day not in DAYS for day in bounds):
            return None
        start, end = DAYS.index(bounds[0]), DAYS.index(bounds[-1])
        for offset in range((end - start) % 7 + 1):
            day = DAYS[(start + offset) % 7]
            if day not in days:
                days.append(day)
    return days


def _clock_minutes(clock: str, *, end: bool = False) -> int | None:
    hour, minute = map(int, clock.split(":"))
    if hour == 24 and minute == 0 and end:
        return 1440
    return hour * 60 + minute if hour < 24 and minute < 60 else None


def parse_opening_hours(value: Any) -> dict[str, Any] | None:
    """Return ordered weekly rules, never a partially understood schedule.

    shortcut: holiday, seasonal and solar rules stay NULL; use a full OSM
    evaluator with calendar data before supporting those expressions.
    Rules retain OSM order/overnight semantics; this is not an open-now evaluator.
    """
    if isinstance(value, dict):
        if set(value) not in ({"daily"}, {"raw"}):
            return None
        value = value.get("daily", value.get("raw"))
    if not isinstance(value, str) or not value.strip() or len(value) > 4096:
        return None
    raw = value.strip()
    expression = "00:00-24:00" if raw == "24/7" else raw
    rules = []
    for section in expression.split(";"):
        section = section.strip()
        match = re.fullmatch(r"([A-Za-z,-]+)\s+(.+)", section)
        days = _weekdays(match[1]) if match else list(DAYS)
        body = match[2] if match else section
        if days is None:
            return None
        intervals = []
        closed = body in {"off", "closed"}
        if not closed:
            for interval in body.split(","):
                clock = re.fullmatch(r"([0-9]{2}:[0-9]{2})-([0-9]{2}:[0-9]{2})", interval.strip())
                if not clock:
                    return None
                start, end = _clock_minutes(clock[1]), _clock_minutes(clock[2], end=True)
                if start is None or end is None or start == end:
                    return None
                intervals.append({"start": clock[1], "end": clock[2], "ends_next_day": end < start})
        rules.append({"days": days, "state": "closed" if closed else "open", "intervals": intervals})
    return {"raw": raw, "timezone": "Asia/Ho_Chi_Minh", "rules": rules}


def closed_days(value: Any, start: str, minutes: int) -> list[str] | None:
    """Weekdays on which a visit from `start` lasting `minutes` is not fully inside the opening hours.

    None means the hours are missing or not understood.
    """
    hours = value if isinstance(value, dict) and "rules" in value else parse_opening_hours(value)
    if not hours:
        return None
    week: dict[str, list[tuple[int, int]]] = {day: [] for day in DAYS}
    for rule in hours["rules"]:
        spans = []
        for interval in rule["intervals"]:
            opens, closes = _clock_minutes(interval["start"]), _clock_minutes(interval["end"], end=True)
            if opens is None or closes is None:
                return None
            spans.append((opens, closes + 1440 if interval["ends_next_day"] else closes))
        for day in rule["days"]:
            week[day] = spans
    begin = _clock_minutes(start)
    assert begin is not None
    closed = []
    for index, day in enumerate(DAYS):
        # Yesterday's late opening can still cover this morning.
        spans = week[day] + [(opens - 1440, closes - 1440) for opens, closes in week[DAYS[index - 1]]]
        if not any(opens <= begin and begin + minutes <= closes for opens, closes in spans):
            closed.append(day)
    return closed


def parse_vnd_price(value: Any, *, currency_required: bool = False) -> int | None:
    """Parse whole VND only, without rounding, exchange rates or implicit free fees."""
    if type(value) is int:
        return value if not currency_required and 0 <= value <= MAX_VND else None
    if not isinstance(value, str) or len(value) > 128:
        return None
    text = " ".join(value.lower().split())
    if text in {"free", "miễn phí"} and not currency_required:
        return 0
    match = re.fullmatch(r"(?:(vnd|đ|₫)\s*)?([0-9][0-9., ]*?)(?:\s*(vnd|đ|₫))?", text)
    if not match or (match[1] and match[3]) or (currency_required and not (match[1] or match[3])):
        return None
    number = match[2].strip()
    separators = {char for char in number if char in "., "}
    if separators:
        if len(separators) != 1:
            return None
        separator = separators.pop()
        if not re.fullmatch(r"[0-9]{1,3}(?:" + re.escape(separator) + r"[0-9]{3})+", number):
            return None
        number = number.replace(separator, "")
    number = number.lstrip("0") or "0"
    if len(number) > 19:
        return None
    amount = int(number)
    return amount if amount <= MAX_VND else None


def parse_destination_attributes(payload: dict[str, Any]) -> tuple[dict[str, Any] | None, int | None]:
    """Read legacy portal envelopes or real OSM tags; reject invalid typed prices."""
    tags = payload.get("tags")
    tags = tags if isinstance(tags, dict) else {}
    hours = payload.get("opening_hours_json")
    if hours is None:
        hours = payload.get("opening_hours_raw")
    if hours is None:
        hours = tags.get("opening_hours")
    normalized = payload.get("estimated_ticket_price_vnd")
    raw_price = payload.get("ticket_price_vnd_raw")
    if normalized is not None:
        if type(normalized) is not int or not 0 <= normalized <= MAX_VND:
            raise ValueError("INVALID_TICKET_PRICE")
        price = normalized
    elif raw_price is not None:
        price = parse_vnd_price(raw_price)
        if not isinstance(raw_price, str) and price is None:
            raise ValueError("INVALID_TICKET_PRICE")
    elif "fee:conditional" in tags or "charge:conditional" in tags:
        price = None
    else:
        charge = tags.get("charge")
        price = parse_vnd_price(charge, currency_required=True)
        if tags.get("fee") == "no":
            price = 0 if charge is None or price == 0 else None
    return parse_opening_hours(hours), price
