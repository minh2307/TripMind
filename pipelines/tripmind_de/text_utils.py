"""Shared text normalization, similarity, checksum, and geospatial helpers."""

from __future__ import annotations

import hashlib
import json
import math
import unicodedata
from difflib import SequenceMatcher
from typing import Any


def destination_name(raw_name: Any, payload: dict[str, Any]) -> str:
    """Use a documented name, retaining reviewed names before source tag fallbacks."""
    tags = payload.get("tags") or {}
    for value in (raw_name, payload.get("name"), tags.get("name"), tags.get("name:vi"), tags.get("name:en")):
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def normalize_vi_text(text: str | None) -> str:
    """Normalize Vietnamese text to UTF-8 NFC, then lowercase unaccented ASCII."""
    if not text:
        return ""
    nfc = unicodedata.normalize("NFC", text).strip()
    replaced = nfc.replace("đ", "d").replace("Đ", "D")
    nfd = unicodedata.normalize("NFD", replaced)
    stripped = "".join(ch for ch in nfd if unicodedata.category(ch) != "Mn")
    return " ".join(stripped.lower().split())


def name_similarity(name_a: str, name_b: str) -> float:
    """Normalized similarity ratio in [0.0, 1.0] combining char sequence & token Dice."""
    na = normalize_vi_text(name_a)
    nb = normalize_vi_text(name_b)
    if not na or not nb:
        return 0.0
    if na == nb:
        return 1.0
    seq_ratio = SequenceMatcher(None, na, nb).ratio()
    toks_a = set(na.split())
    toks_b = set(nb.split())
    dice_ratio = (2.0 * len(toks_a & toks_b)) / float(len(toks_a) + len(toks_b))
    return max(seq_ratio, dice_ratio)


def haversine_meters(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Calculate distance in meters between two WGS84 coordinates."""
    r = 6_371_000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def compute_payload_checksum(payload: dict[str, Any]) -> str:
    """Compute deterministic SHA-256 checksum for idempotent Bronze ingestion."""
    canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
