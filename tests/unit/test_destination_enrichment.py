"""Pilot enrichment must improve facts without guessing identity or operational data."""

import copy
import json

import pytest

from pipelines.tripmind_de import destination_enrichment as enrich


def source(record="node/1", **tags):
    return {
        "source_name": enrich.OSM,
        "source_record_id": record,
        "province_code": "48",
        "raw_name": "Bảo tàng Chăm",
        "latitude": 16.06,
        "longitude": 108.22,
        "source_updated_at": "2026-12-01T00:00:00Z",
        "raw_payload_json": json.dumps(
            {
                "type": "node",
                "id": 1,
                "timestamp": "2026-12-01T00:00:00Z",
                "tags": {"name": "Bảo tàng Chăm", "tourism": "museum", **tags},
            }
        ),
    }


def target(identifier="one", category="CULTURE", record="node/1", **extra):
    return {
        "id": identifier,
        "canonical_name": "Bảo tàng Chăm",
        "category": category,
        "province_code": "48",
        "latitude": 16.06,
        "longitude": 108.22,
        "locality": "Phường Hải Châu",
        "description": None,
        "primary_source": enrich.OSM,
        "primary_source_record_id": record,
        **extra,
    }


def entity(qid="Q123", name="Bảo tàng Chăm", lat=16.0601, instance="Q33506", description="bảo tàng tại Đà Nẵng"):
    return {
        "id": qid,
        "modified": "2026-12-01T00:00:00Z",
        "lastrevid": 123,
        "labels": {"vi": {"value": name}},
        "descriptions": {"vi": {"value": description}},
        "claims": {
            "P31": [{"mainsnak": {"datavalue": {"value": {"id": instance}}}}],
            "P625": [
                {
                    "mainsnak": {
                        "datavalue": {
                            "value": {
                                "latitude": lat,
                                "longitude": 108.22,
                                "globe": "http://www.wikidata.org/entity/Q2",
                            }
                        }
                    }
                }
            ],
        },
    }


def test_selection_balances_categories_is_stable_and_excludes_placeholders_and_test_names():
    rows = [
        target(str(i), cat, f"node/{i}")
        for i, cat in enumerate(["FOOD", "CULTURE", "BEACH", "MOUNTAIN", "ENTERTAINMENT"], 1)
    ]
    sources = [source(f"node/{i}") for i in range(1, 8)]
    rows += [
        target("bad1", record="node/6", canonical_name="Quán chưa có tên – Xã A"),
        target("bad2", record="node/7", canonical_name="Cầu Rồng Test"),
    ]
    chosen = enrich.select_targets(rows, sources, 5)
    assert {r["category"] for r in chosen} == {"FOOD", "CULTURE", "BEACH", "MOUNTAIN", "ENTERTAINMENT"}
    assert chosen == enrich.select_targets(list(reversed(rows)), list(reversed(sources)), 5)
    with pytest.raises(ValueError, match="eligible"):
        enrich.select_targets(rows, sources, 6)


@pytest.mark.parametrize(
    "instance,description", [("Q5", "kiến trúc sư"), ("Q515", "thành phố ở Việt Nam"), ("Q27686", "hotel in Vietnam")]
)
def test_explicit_qid_never_overrides_person_admin_or_hotel_mismatch(instance, description):
    comparison = enrich.reconcile(
        target(), source(wikidata="Q123"), [entity(instance=instance, description=description)]
    )
    assert comparison["status"] == "REVIEW_REQUIRED"
    assert comparison["entity_id"] is None


def test_matching_requires_unambiguous_name_and_coordinates():
    assert enrich.reconcile(target(), source(), [entity()])["status"] == "MATCHED"
    assert enrich.reconcile(target(), source(), [entity(lat=16.2)])["status"] == "NO_MATCH"
    assert enrich.reconcile(target(), source(), [entity(name="Bảo tàng khác")])["status"] == "NO_MATCH"
    result = enrich.reconcile(target(), source(), [entity(), entity("Q456")])
    assert result["status"] == "REVIEW_REQUIRED" and result["entity_id"] is None


def test_explicit_identity_accepts_named_alias_with_a_bounded_coordinate_difference():
    e = entity(name="Museum of Cham Sculpture", lat=16.062)
    e["aliases"] = {"vi": [{"value": "Bảo tàng Chăm"}]}
    result = enrich.reconcile(target(), source(wikidata="Q123"), [e])
    assert result["status"] == "MATCHED" and result["method"] == "EXPLICIT_ID_NAME_DISTANCE"


def test_profile_keeps_source_and_unknown_prices_hours_untouched_and_validates_digest():
    original = source()
    result = enrich.build_enriched_record(target(), original, enrich.reconcile(target(), original, []), [])
    payload = result["raw_payload"]
    assert result["source_updated_at"] == original["source_updated_at"]
    assert payload["tags"] == json.loads(original["raw_payload_json"])["tags"]
    text = enrich.validated_enrichment_description(payload, enrich.OSM, "node/1", "one")
    assert "bảo tàng" in text and "Phường Hải Châu" in text
    assert "estimated_ticket_price_vnd" not in payload and "opening_hours_json" not in payload
    assert payload["tripmind_enrichment"]["comparison"]["status"] == "NO_MATCH"
    changed = copy.deepcopy(payload)
    changed["tags"]["name"] = "Khác"
    with pytest.raises(ValueError, match="checksum"):
        enrich.validated_enrichment_description(changed, enrich.OSM, "node/1", "one")
    with pytest.raises(ValueError, match="identity"):
        enrich.validated_enrichment_description(payload, enrich.OSM, "node/1", "another")


def test_unmatched_wikidata_text_never_enters_the_profile_and_known_description_wins():
    original = source()
    e = entity(name="Bảo tàng khác", description="Thông tin của địa điểm khác")
    result = enrich.build_enriched_record(target(), original, enrich.reconcile(target(), original, [e]), [e])
    assert "Thông tin của địa điểm khác" not in result["raw_payload"]["tripmind_enrichment"]["description"]
    existing = target(description="Mô tả đã biên tập trước đây.")
    result = enrich.build_enriched_record(
        existing, original, enrich.reconcile(existing, original, [entity()]), [entity()]
    )
    assert result["raw_payload"]["tripmind_enrichment"]["description"] == existing["description"]


def test_discovery_truncation_or_malformed_coordinates_are_not_silent_no_matches():
    with pytest.raises(ValueError, match="truncated"):
        enrich.discovery_candidates({"results": {"bindings": [{}] * 2}}, limit=2)
    with pytest.raises(ValueError, match="coordinate"):
        enrich.discovery_candidates(
            {
                "results": {
                    "bindings": [
                        {"item": {"value": "http://www.wikidata.org/entity/Q1"}, "coord": {"value": "Point(NaN 16)"}}
                    ]
                }
            }
        )


def test_prepared_files_cannot_be_modified_after_freezing(tmp_path):
    from pipelines.tripmind_de.enrichment_job import load_prepared
    from pipelines.tripmind_de.text_utils import compute_payload_checksum

    data = {"targets": ["one"]}
    (tmp_path / "targets.json").write_text(json.dumps(data))
    (tmp_path / "manifest.json").write_text(json.dumps({"files": {"targets.json": compute_payload_checksum(data)}}))
    assert load_prepared(tmp_path)["files"]
    (tmp_path / "targets.json").write_text(json.dumps({"targets": ["two"]}))
    with pytest.raises(ValueError, match="checksum"):
        load_prepared(tmp_path)


def test_bridge_is_not_a_ridge_and_mountain_attractions_can_have_culture_category():
    bridge = entity(instance="Q12280", description="bridge in Vietnam")
    assert enrich.reconcile(target(), source(wikidata="Q123"), [bridge])["status"] == "MATCHED"
    mountain = entity(instance="Q46831", description="group of mountains near Da Nang, Vietnam")
    assert enrich.reconcile(target(), source(wikidata="Q123"), [mountain])["status"] == "MATCHED"
    assert enrich.reconcile(target(category="FOOD"), source(wikidata="Q123"), [mountain])["status"] == "REVIEW_REQUIRED"
