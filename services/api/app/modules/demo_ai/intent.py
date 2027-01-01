"""Read a travel prompt: which area, which kinds of place, and how to spread places over the days."""

from __future__ import annotations

import re
import unicodedata
from typing import Any

from app.core.pii import normalize_vi_text
from app.modules.demo_ai.geo import haversine_km

_WORD_RE = re.compile(r"[^\W_]+")
_HCMC_RE = re.compile(r"(?<!\w)(?:tp[.\s]*)?hcm(?!\w)|(?<!\w)tphcm(?!\w)", re.IGNORECASE)
_UNIT_PREFIX_RE = re.compile(r"^(?:thành phố|tỉnh|phường|xã|đặc khu)\s+", re.IGNORECASE)
_PROVINCE_PREFIX_RE = re.compile(r"^(?:thành phố|tỉnh)\s", re.IGNORECASE)
_TONES = "\u0300\u0301\u0303\u0309\u0323"
# A ward written in lowercase counts as a place name only with this many places in the catalogue.
KNOWN_TOWN_PLACES = 30
# Map notes that are not somewhere to visit: only digits or signs, or a place closed to visitors.
_NOT_A_VISIT_RE = re.compile(r"^[\W\d_]*$|prohibited|no entry|abandoned|military area|bỏ hoang|cấm vào|khu quân sự", re.IGNORECASE)
_DESTINATION_WORDS = {"ở", "tại", "đi", "đến", "tới", "ra", "vào", "lên", "quanh", "thăm"}

_TOPICS = {
    "BEACH": ("biển", "bãi biển", "tắm biển", "bãi tắm", "lặn"),
    "CULTURE": ("bảo tàng", "chùa", "đền", "di tích", "văn hóa", "lịch sử", "phố cổ", "lăng", "kiến trúc"),
    "MOUNTAIN": ("núi", "leo núi", "trekking"),
    "ENTERTAINMENT": ("vui chơi", "giải trí", "công viên"),
    "FOOD": ("ăn", "ẩm thực", "quán ăn", "món", "hải sản", "cà phê", "nhà hàng", "đặc sản", "ăn gì"),
}
# Typed without accents these could be other words: "chua" is also "chưa", "an" is in "Hoi An".
_AMBIGUOUS_WITHOUT_ACCENTS = {"chùa", "đền", "lăng", "lặn", "ăn", "món"}


def _key(word: str) -> str:
    """Lowercase with the tone mark last, so "Hoà" and "Hòa" are the same word."""
    parts = unicodedata.normalize("NFD", word.lower())
    return "".join(ch for ch in parts if ch not in _TONES) + "".join(ch for ch in parts if ch in _TONES)


def _words(text: str) -> list[str]:
    return _WORD_RE.findall(unicodedata.normalize("NFC", text))


def _same(typed: str, known: str, plain: bool) -> bool:
    if _key(typed) == _key(known):
        return True
    # "Da Nang" inside an accented sentence is still a name; "an" in it is not "ăn".
    return typed.isascii() and (plain or typed[0].isupper()) and typed.lower() == normalize_vi_text(known)


def bare_name(name: str) -> str:
    return _UNIT_PREFIX_RE.sub("", unicodedata.normalize("NFC", name).strip())


def spell_out_hcmc(text: str) -> str:
    return _HCMC_RE.sub("Hồ Chí Minh", unicodedata.normalize("NFC", text))


def prompt_words(prompt: str) -> list[str]:
    return _words(spell_out_hcmc(prompt))


def choose_area(prompt: str, units: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Pick the province, and the town inside it when one is named.

    `units` are current units and province aliases whose name may occur in the prompt. The place after
    "ở"/"đi"/"đến" wins, a place after "từ" is only where the trip starts. None means "ask the traveler".
    """
    words = prompt_words(prompt)
    plain = all(word.isascii() for word in words)
    lowercase = all(word.islower() or word.isdigit() for word in words)

    mentions: list[dict[str, Any]] = []
    for unit in units:
        name = _words(bare_name(unit["label"]))
        if not name:
            continue
        spans = [(at, len(name)) for at in range(len(words) - len(name) + 1)
                 if all(_same(words[at + i], name[i], plain) for i in range(len(name)))]
        if len(name) > 1:
            joined = normalize_vi_text("".join(name))
            spans += [(at, 1) for at, word in enumerate(words) if len(word) >= 4 and word.isascii() and word.lower() == joined]
        for at, length in spans:
            before = words[at - 1].lower() if at else ""
            # "đi an toàn" is not the small ward An Toàn, while "đi sa pa" is a well known town.
            named = all(word[0].isupper() for word in words[at:at + length]) or (
                int(unit.get("places") or 0) >= KNOWN_TOWN_PLACES
                and (_key(before) in {_key(word) for word in _DESTINATION_WORDS} or (plain and lowercase)))
            mentions.append({
                "unit": unit, "town": bare_name(unit["label"]), "at": at, "end": at + length,
                "is_province": unit["level_type"] == "PROVINCE_CITY", "named": named,
                "destination": any(_same(before, word, plain) for word in _DESTINATION_WORDS) if before else False,
                "origin": bool(before) and _same(before, "từ", plain),
            })

    province_names = {
        (unit["unit_code"], normalize_vi_text(bare_name(unit["label"])))
        for unit in units if unit["level_type"] == "PROVINCE_CITY" and _PROVINCE_PREFIX_RE.match(unit["label"])
    }
    # The longest name claims its words, and a province claims them before a ward of the same name.
    kept: list[dict[str, Any]] = []
    for mention in sorted(mentions, key=lambda item: (item["at"] - item["end"], not item["is_province"])):
        if all(mention["end"] <= other["at"] or mention["at"] >= other["end"]
               or (mention["at"], mention["end"]) == (other["at"], other["end"]) for other in kept):
            kept.append(mention)

    provinces = [item for item in kept if item["is_province"]]
    province_spans = {(item["at"], item["end"]) for item in provinces}
    wards: list[dict[str, Any]] = []
    for span in {(item["at"], item["end"]) for item in kept if not item["is_province"]} - province_spans:
        same = [item for item in kept if (item["at"], item["end"]) == span and not item["is_province"]]
        inside = [item for item in same if item["unit"]["province_code"] in {p["unit"]["unit_code"] for p in provinces}]
        ranked = sorted({item["unit"]["unit_code"]: item for item in (inside or same)}.values(),
                        key=lambda item: -int(item["unit"].get("places") or 0))
        # Many wards share a name. Without a province only a clearly better known one may be assumed.
        places = [int(item["unit"].get("places") or 0) for item in ranked]
        if inside or (ranked[0]["named"] and (len(ranked) == 1 or places[0] >= 10 * max(places[1], 1))):
            wards.append(ranked[0])

    candidates = sorted(provinces + wards, key=lambda item: item["at"])
    candidates = [item for item in candidates if not item["origin"]] or candidates
    if not candidates:
        return None
    destinations = [item for item in candidates if item["destination"]]
    chosen = destinations[-1] if destinations else next((item for item in candidates if item["is_province"]), candidates[0])

    def is_town(item: dict[str, Any]) -> bool:
        return not item["is_province"] or (
            (item["unit"]["unit_code"], normalize_vi_text(item["town"])) not in province_names
            and normalize_vi_text(item["town"]) not in {"ho chi minh", "sai gon"})

    code = chosen["unit"]["province_code"]
    town = next((item for item in [chosen, *candidates] if item["unit"]["province_code"] == code and is_town(item)), None)
    return {
        "id": chosen["unit"]["province_id"], "unit_code": code, "name": chosen["unit"]["province_name"],
        "town": town["town"] if town else None,
    }


def wanted_categories(prompt: str) -> list[str]:
    """Kinds of place the traveler asked for; empty when the prompt names none."""
    words = prompt_words(prompt)
    plain = all(word.isascii() for word in words)
    found = []
    for category, phrases in _TOPICS.items():
        for phrase in phrases:
            if plain and phrase in _AMBIGUOUS_WITHOUT_ACCENTS:
                continue
            known = _words(phrase)
            if any(all(_key(words[at + i]) == _key(known[i]) or (plain and words[at + i].lower() == normalize_vi_text(known[i]))
                       for i in range(len(known))) for at in range(len(words) - len(known) + 1)):
                found.append(category)
                break
    return found


def _distance(a: dict[str, Any], b: dict[str, Any]) -> float:
    try:
        return haversine_km(float(a["latitude"]), float(a["longitude"]), float(b["latitude"]), float(b["longitude"]))
    except (KeyError, TypeError, ValueError):
        return 0.0


def split_into_days(stops: list[dict[str, Any]], num_days: int) -> list[dict[str, Any]]:
    """Number consecutive stops by day; when they do not divide evenly the first days get one more."""
    size, extra = divmod(len(stops), num_days)
    days = [day for day in range(1, num_days + 1) for _ in range(size + (day <= extra))]
    return [{**stop, "day_number": day} for stop, day in zip(stops, days, strict=True)]


def compose_days(pool: list[dict[str, Any]], wanted: list[str], num_days: int) -> list[dict[str, Any]]:
    """Give each day sights of the wanted kind, a meal near them, and no repeated place."""
    per_day = 4 if num_days == 1 else 3
    seen: set[str] = set()
    unique = []
    for poi in pool:
        name = normalize_vi_text(str(poi.get("canonical_name") or poi["destination_id"]))
        if name not in seen and not _NOT_A_VISIT_RE.search(str(poi.get("canonical_name") or "-x")):
            seen.add(name)
            unique.append(poi)

    food_only = wanted == ["FOOD"]
    meals = [poi for poi in unique if poi.get("category") == "FOOD"]
    sights = sorted((poi for poi in unique if poi.get("category") != "FOOD"),
                    key=lambda poi: (poi.get("category") not in wanted, -(poi.get("data_quality_score") or 0)))
    if food_only:
        sights, meals = meals, []

    def take(source: list[dict[str, Any]], near: dict[str, Any] | None, among: int) -> dict[str, Any] | None:
        if not source:
            return None
        same_kind = [poi for poi in source[:among] if (poi.get("category") in wanted) == (source[0].get("category") in wanted)]
        best = min(same_kind, key=lambda poi: _distance(near, poi)) if near else source[0]
        source.remove(best)
        return best

    days: list[list[dict[str, Any]]] = [[] for _ in range(num_days)]
    for slot in range(per_day):
        for day in days:
            near = day[0] if day else None
            first, second = (meals, sights) if slot == 1 else (sights, meals)
            stop = take(first, near, len(first) if first is meals else num_days * per_day) or take(second, near, len(second))
            if stop:
                day.append(stop)
    return split_into_days([poi for day in days for poi in day], num_days)
