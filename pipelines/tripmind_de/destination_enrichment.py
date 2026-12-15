"""Evidence-backed profiles for a bounded set of existing destinations."""

from __future__ import annotations

import copy
import json
import math
import re

from pipelines.tripmind_de.text_utils import (
    compute_payload_checksum,
    haversine_meters,
    name_similarity,
    normalize_vi_text,
)

OSM = "OSM_OVERPASS_GEOFABRIK"
WIKI = "WIKIDATA_WIKIPEDIA"
QUOTAS = {"BEACH": 16, "MOUNTAIN": 20, "ENTERTAINMENT": 7, "CULTURE": 87, "FOOD": 70}


def source_payload(source):
    return json.loads(source["raw_payload_json"]) if "raw_payload_json" in source else source["raw_payload"]


def select_targets(destinations, source_rows, count=200):
    if not 1 <= count <= 200:
        raise ValueError("Select between 1 and 200 destinations")
    sources = {(r["source_name"], r["source_record_id"]): r for r in source_rows}
    pools = {category: [] for category in QUOTAS}
    for destination in destinations:
        key = (destination["primary_source"], destination["primary_source_record_id"])
        source = sources.get(key)
        name = normalize_vi_text(destination["canonical_name"])
        if (
            not source
            or key[0] != OSM
            or destination.get("province_code") != "48"
            or re.search(r"\b(test|demo|chua co ten)\b", name)
            or len(name) < 4
            or re.fullmatch(r"[a-z]\d+|group [a-z]", name)
        ):
            continue
        payload = source_payload(source)
        if payload.get("name_is_placeholder"):
            continue
        tags = payload.get("tags", {})
        score = (
            20 * bool(tags.get("wikidata"))
            + 10 * bool(tags.get("wikipedia"))
            + 8 * (tags.get("tourism") in {"museum", "theme_park", "gallery"})
            + 4 * bool(tags.get("historic"))
            + 3 * bool(tags.get("website"))
            + sum(
                bool(tags.get(k)) for k in ("opening_hours", "cuisine", "wheelchair", "diet:vegan", "diet:vegetarian")
            )
        )
        if destination["category"] in pools:
            pools[destination["category"]].append((score, destination))
    for pool in pools.values():
        pool.sort(key=lambda item: (-item[0], normalize_vi_text(item[1]["canonical_name"]), item[1]["id"]))
    selected = []
    used = set()

    def take(category):
        while pools[category]:
            _, row = pools[category].pop(0)
            key = (row["primary_source"], row["primary_source_record_id"])
            if key not in used:
                used.add(key)
                selected.append(row)
                return True
        return False

    for category, quota in QUOTAS.items():
        for _ in range(max(1, round(quota * count / 200))):
            if len(selected) < count:
                take(category)
    while len(selected) < count:
        if not any(take(category) for category in ("CULTURE", "FOOD", "MOUNTAIN", "BEACH", "ENTERTAINMENT")):
            raise ValueError("Not enough eligible existing destinations")
    return sorted(selected, key=lambda r: r["id"])


def discovery_candidates(data, limit=10001):
    rows = data.get("results", {}).get("bindings")
    if not isinstance(rows, list):
        raise ValueError("Wikidata discovery response missing bindings")
    if len(rows) >= limit:
        raise ValueError("Wikidata discovery truncated; narrow the bounding box")
    result = []
    for row in rows:
        qid = row.get("item", {}).get("value", "").split("/")[-1]
        match = re.fullmatch(r"Point\(([-+\d.eE]+) ([-+\d.eE]+)\)", row.get("coord", {}).get("value", ""))
        if not re.fullmatch(r"Q[1-9]\d*", qid) or not match:
            raise ValueError("Invalid Wikidata discovery identity/coordinate")
        lon, lat = map(float, match.groups())
        if not all(math.isfinite(v) for v in (lon, lat)) or not (8 <= lat <= 23.5 and 102 <= lon <= 110):
            raise ValueError("Invalid Wikidata discovery coordinate")
        result.append({"id": qid, "latitude": lat, "longitude": lon})
    return result


def entity_values(entity, prop):
    return [
        statement.get("mainsnak", {}).get("datavalue", {}).get("value")
        for statement in entity.get("claims", {}).get(prop, [])
        if statement.get("rank") != "deprecated"
    ]


def place_kind(source):
    tags = source_payload(source).get("tags", {})
    for key, value, label in (
        ("natural", "beach", "bãi biển"),
        ("natural", "peak", "ngọn núi"),
        ("natural", "ridge", "dãy núi"),
        ("tourism", "museum", "bảo tàng"),
        ("tourism", "gallery", "phòng trưng bày"),
        ("tourism", "theme_park", "khu vui chơi"),
        ("tourism", "zoo", "vườn thú"),
        ("tourism", "aquarium", "thủy cung"),
        ("tourism", "viewpoint", "điểm ngắm cảnh"),
        ("tourism", "camp_site", "điểm cắm trại"),
        ("historic", "memorial", "công trình tưởng niệm"),
        ("historic", "monument", "di tích"),
        ("historic", "ruins", "khu phế tích"),
        ("amenity", "restaurant", "nhà hàng"),
        ("amenity", "cafe", "quán cà phê"),
        ("amenity", "food_court", "khu ẩm thực"),
    ):
        if tags.get(key) == value:
            return label
    return "điểm tham quan"


def _compatible(entity, category, source):
    instances = {v.get("id") for v in entity_values(entity, "P31") if isinstance(v, dict)}
    desc = normalize_vi_text(" ".join(v.get("value", "") for v in entity.get("descriptions", {}).values()))
    if instances & {"Q5", "Q515", "Q532", "Q3957", "Q27686", "Q486972", "Q4167410", "Q107390", "Q7930989"}:
        return False
    if re.search(r"^(phuong|xa|huyen|quan|thanh pho|tinh|hotel|hostel|ward|commune|district|city)\b", desc):
        return False
    kinds = {
        "MOUNTAIN": ("mountain", "peak", "ridge", "nui"),
        "BEACH": ("beach", "bai bien", "bai tam"),
        "FOOD": ("restaurant", "cafe", "coffee", "nha hang", "quan an", "quan ca phe"),
    }
    details = {
        "MUSEUM": ("museum", "bao tang"),
        "GALLERY": ("gallery", "trung bay"),
        "BRIDGE": ("bridge", "cay cau"),
        "TEMPLE": ("temple", "pagoda", "chua", "sanctuary"),
        "MONUMENT": ("statue", "monument", "memorial", "tuong", "di tich", "heritage", "ruins", "citadel"),
        "PARK": ("theme park", "amusement park", "zoo", "aquarium"),
    }
    recognized = next(
        (
            key
            for key, tokens in (details | kinds).items()
            if any(re.search(r"\b" + re.escape(t) + r"s?\b", desc) for t in tokens)
        ),
        None,
    )
    class_kinds = {
        "Q33506": "MUSEUM",
        "Q12280": "BRIDGE",
        "Q1068842": "BRIDGE",
        "Q1825472": "BRIDGE",
        "Q8502": "MOUNTAIN",
        "Q46831": "MOUNTAIN",
        "Q40080": "BEACH",
        "Q1779653": "MONUMENT",
    }
    recognized = recognized or next((class_kinds[q] for q in sorted(instances) if q in class_kinds), None)
    if recognized is None:
        return False
    expected_kind = {
        "bảo tàng": {"MUSEUM"},
        "phòng trưng bày": {"MUSEUM", "GALLERY"},
        "di tích": {"MONUMENT"},
        "công trình tưởng niệm": {"MONUMENT"},
        "khu phế tích": {"MONUMENT"},
        "khu vui chơi": {"PARK"},
        "vườn thú": {"PARK"},
        "thủy cung": {"PARK"},
    }.get(place_kind(source))
    if expected_kind and recognized not in expected_kind:
        return False
    if category in kinds and recognized != category:
        return False
    if category in kinds:
        return recognized == category
    return recognized != "FOOD"


def reconcile(target, source, entities):
    tags = source_payload(source).get("tags", {})
    explicit = tags.get("wikidata")
    names = [target["canonical_name"], source["raw_name"]] + [tags.get("name:vi", ""), tags.get("name:en", "")]
    matches, review = [], []
    for entity in entities:
        qid = entity.get("id")
        points = [
            v
            for v in entity_values(entity, "P625")
            if isinstance(v, dict)
            and v.get("globe", "").endswith("/Q2")
            and all(type(v.get(k)) in (int, float) and math.isfinite(v[k]) for k in ("latitude", "longitude"))
        ]
        if not points:
            if qid == explicit:
                review.append({"entity_id": qid, "reason": "MISSING_EARTH_COORDINATES"})
            continue
        distance = min(
            haversine_meters(target["latitude"], target["longitude"], p["latitude"], p["longitude"]) for p in points
        )
        if distance > 500 and qid != explicit:
            continue
        labels = [v.get("value", "") for v in entity.get("labels", {}).values()]
        labels += [v.get("value", "") for values in entity.get("aliases", {}).values() for v in values]
        similarity = max((name_similarity(a, b) for a in names if a for b in labels if b), default=0)
        explicit_match = qid == explicit
        if not _compatible(entity, target["category"], source):
            if explicit_match or (distance <= 150 and similarity >= 0.92):
                review.append({"entity_id": qid, "reason": "PLACE_TYPE_MISMATCH"})
            continue
        if distance <= (500 if explicit_match else 150) and similarity >= (0.6 if explicit_match else 0.92):
            matches.append(
                {
                    "entity_id": qid,
                    "distance_m": round(distance, 2),
                    "name_similarity": round(similarity, 4),
                    "method": "EXPLICIT_ID_NAME_DISTANCE" if explicit_match else "NAME_DISTANCE_TYPE",
                }
            )
        elif explicit_match:
            review.append({"entity_id": qid, "reason": "IDENTITY_COORDINATE_OR_NAME_CONFLICT"})
    matches = list({row["entity_id"]: row for row in matches}.values())
    if len(matches) == 1 and not review:
        return {"status": "MATCHED", **matches[0], "review": []}
    return {
        "status": "REVIEW_REQUIRED" if review or len(matches) > 1 else "NO_MATCH",
        "entity_id": None,
        "review": review
        + (
            [{"reason": "AMBIGUOUS_CANDIDATES", "entities": [m["entity_id"] for m in matches]}]
            if len(matches) > 1
            else []
        ),
    }


def build_enriched_record(target, source, comparison, entities):
    payload = copy.deepcopy(source_payload(source))
    payload.pop("tripmind_enrichment", None)
    entity = next((e for e in entities if e["id"] == comparison["entity_id"]), None)
    descriptor = place_kind(source)
    if entity:
        vi = entity.get("descriptions", {}).get("vi", {}).get("value", "").strip()
        if vi and len(vi) <= 240 and not re.search(r"https?://|[<>]", vi):
            descriptor = vi[0].lower() + vi[1:]
    description = (
        target.get("description") or f"{target['canonical_name']} là {descriptor}, tại {target['locality']}, Đà Nẵng."
    )
    if not target.get("description"):
        tags = payload.get("tags", {})
        cuisines = {
            "vietnamese": "Việt Nam",
            "regional": "địa phương",
            "seafood": "hải sản",
            "italian": "Ý",
            "japanese": "Nhật Bản",
            "korean": "Hàn Quốc",
            "indian": "Ấn Độ",
            "mexican": "Mexico",
            "thai": "Thái Lan",
            "chinese": "Trung Hoa",
            "pizza": "pizza",
            "vegetarian": "chay",
            "vegan": "thuần chay",
        }
        translated = [cuisines[c] for c in tags.get("cuisine", "").split(";") if c in cuisines]
        if translated:
            description += " Ẩm thực: " + ", ".join(translated) + "."
        if tags.get("diet:vegan") in {"yes", "only"}:
            description += " Có lựa chọn món thuần chay."
        elif tags.get("diet:vegetarian") in {"yes", "only"}:
            description += " Có lựa chọn món chay."
        if tags.get("wheelchair") == "yes":
            description += " Có lối tiếp cận dành cho xe lăn."
        if tags.get("outdoor_seating") == "yes":
            description += " Có chỗ ngồi ngoài trời."
    evidence = {
        "name": {"source": OSM, "value": target["canonical_name"]},
        "location": {"source": "APPROVED_ADMIN_GEOMETRY", "value": target["locality"]},
        "description": {
            "decision": "PRESERVE_EXISTING" if target.get("description") else "DERIVE_FROM_DOCUMENTED_FACTS"
        },
        "opening_hours": {"decision": "PRESERVE_SOURCE_VALUE", "raw": payload.get("tags", {}).get("opening_hours")},
        "ticket_price": {"decision": "PRESERVE_SOURCE_VALUE_NO_ESTIMATE"},
        "photo": {"decision": "NO_LICENSED_PHOTO_IMPORTED"},
        "visit_duration": {"decision": "NO_DOCUMENTED_DURATION"},
    }
    payload["tripmind_enrichment"] = {
        "version": 1,
        "destination_id": target["id"],
        "source_name": source["source_name"],
        "source_record_id": source["source_record_id"],
        "source_payload_checksum": compute_payload_checksum(payload),
        "description": description,
        "comparison": comparison,
        "field_evidence": evidence,
        "wikidata_entity": copy.deepcopy(entity) if entity else None,
        "wikidata_license": "CC0-1.0" if entity else None,
    }
    return {
        key: source[key]
        for key in (
            "source_name",
            "source_record_id",
            "province_code",
            "raw_name",
            "latitude",
            "longitude",
            "source_updated_at",
        )
    } | {"raw_payload": payload}


def validated_enrichment_description(payload, source_name, source_record_id, destination_id, *, approved_sources=None):
    profile = payload.get("tripmind_enrichment")
    if profile is None:
        return None
    if (
        not isinstance(profile, dict)
        or profile.get("version") != 1
        or source_name != OSM
        or profile.get("source_name") != source_name
        or profile.get("source_record_id") != source_record_id
        or profile.get("destination_id") != destination_id
    ):
        raise ValueError("Enrichment identity does not match the existing destination")
    original = {k: v for k, v in payload.items() if k != "tripmind_enrichment"}
    if compute_payload_checksum(original) != profile.get("source_payload_checksum"):
        raise ValueError("Enrichment source checksum changed")
    if profile.get("wikidata_entity") and approved_sources is not None and WIKI not in approved_sources:
        return None
    description = profile.get("description")
    if not isinstance(description, str) or not 20 <= len(description.strip()) <= 1500:
        raise ValueError("Enrichment description is missing or too long")
    return description.strip()


def build_reviewed_records(targets, sources, reviews, previous_report):
    """Apply curated factual summaries without treating supporting links as source mappings."""
    pending = {r["destination_id"] for r in previous_report if r["comparison"]["status"] != "MATCHED"}
    by_review = {r["destination_id"]: r for r in reviews}
    if len(by_review) != len(reviews) or set(by_review) != pending:
        raise ValueError("Reviewed follow-up requires exact pending destination coverage")
    by_source = {(r["source_name"], r["source_record_id"]): r for r in sources}
    if not pending <= {t["id"] for t in targets}:
        raise ValueError("Review coverage is outside the frozen targets")
    records = []
    for target in targets:
        source = by_source[(target["primary_source"], target["primary_source_record_id"])]
        record = {k: source[k] for k in (
            "source_name", "source_record_id", "province_code", "raw_name", "latitude", "longitude", "source_updated_at"
        )} | {"raw_payload": copy.deepcopy(source_payload(source))}
        payload = record["raw_payload"]
        description = validated_enrichment_description(payload, source["source_name"], source["source_record_id"], target["id"])
        if description is None or description != target.get("description"):
            raise ValueError("Current serving description differs from the frozen source profile")
        review = by_review.get(target["id"])
        if review:
            if review.get("name") != target["canonical_name"] or review.get("wikidata_match_accepted"):
                raise ValueError("Review cannot change destination identity or accept a Wikidata match")
            text = review.get("description")
            if text is not None:
                citations = review.get("sources", [])
                if (
                    not isinstance(text, str) or not 20 <= len(text.strip()) <= 1500
                    or re.search(r"https?://|[<>]", text)
                    or not review.get("identity_basis") or not review.get("reviewed_at")
                    or not citations or review.get("decision") not in {
                        "PLACE_CORROBORATED", "PERSON_LINK_REJECTED_PLACE_CORROBORATED",
                        "REGIONAL_CONTEXT_ONLY_COORDINATE_CONFLICT_RETAINED",
                        "PLACE_CORROBORATED_WIKIDATA_COORDINATES_STILL_MISSING",
                    }
                    or any(c.get("kind") not in {"OFFICIAL_HERITAGE", "OFFICIAL_TOURISM", "OFFICIAL_BUSINESS", "OFFICIAL_MUSEUM", "NEWS"}
                           or not re.fullmatch(r"https://[^\s]+", c.get("url", "")) or not c.get("facts") for c in citations)
                ):
                    raise ValueError("Reviewed description requires identity-supported factual citations")
                profile = payload["tripmind_enrichment"]
                profile["description"] = text.strip()
                profile["field_evidence"]["description"] = {
                    "decision": "CURATED_FACTUAL_PARAPHRASE", "review": {
                        k: review[k] for k in ("decision", "identity_basis", "reviewed_at", "sources")
                    },
                    "counts_as_ingested_source": False,
                }
        records.append(record)
    return records
