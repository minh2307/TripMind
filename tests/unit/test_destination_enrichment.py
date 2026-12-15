"""Pilot enrichment must improve facts without guessing identity or operational data."""

import copy
import json

import pytest

from pipelines.tripmind_de import destination_enrichment as enrich


def test_reviewed_followup_preserves_source_identity_comparison_and_operational_facts():
    original = source(opening_hours="Mo-Fr 08:00-17:00")
    comparison = enrich.reconcile(target(), original, [])
    record = enrich.build_enriched_record(target(), original, comparison, [])
    current = target(description=record["raw_payload"]["tripmind_enrichment"]["description"])
    review = {
        "destination_id": "one", "name": current["canonical_name"],
        "decision": "PLACE_CORROBORATED", "identity_basis": "Same name and street address",
        "reviewed_at": "2026-12-14T16:00:00Z",
        "description": "Bảo tàng Chăm giới thiệu các hiện vật điêu khắc của văn hóa Chăm tại Đà Nẵng.",
        "sources": [{"url": "https://museum.test/about", "kind": "OFFICIAL_MUSEUM", "facts": ["Cham sculpture"]}],
    }
    result = enrich.build_reviewed_records(
        [current], [record], [review], [{"destination_id": "one", "comparison": comparison}]
    )[0]
    assert result["source_updated_at"] == record["source_updated_at"]
    assert result["raw_payload"]["tags"] == record["raw_payload"]["tags"]
    profile = result["raw_payload"]["tripmind_enrichment"]
    assert profile["comparison"] == comparison and profile["wikidata_entity"] is None
    assert profile["field_evidence"]["opening_hours"] == record["raw_payload"]["tripmind_enrichment"]["field_evidence"]["opening_hours"]
    assert enrich.validated_enrichment_description(result["raw_payload"], enrich.OSM, "node/1", "one") == review["description"]
    # Discovery-only evidence leaves the original description and payload byte-for-byte equivalent.
    weak = {**review, "description": None, "decision": "CANDIDATE_ONLY", "sources": []}
    assert enrich.build_reviewed_records([current], [record], [weak], [{"destination_id": "one", "comparison": comparison}]) == [record]
    with pytest.raises(ValueError, match="citations"):
        enrich.build_reviewed_records(
            [current], [record], [{**review, "decision": "IDENTITY_OR_OPERATION_REVIEW"}],
            [{"destination_id": "one", "comparison": comparison}],
        )


def test_followup_refuses_timestamp_only_source_drift(monkeypatch, tmp_path):
    from types import SimpleNamespace

    from pipelines.tripmind_de import enrichment_job as job

    record = enrich.build_enriched_record(target(), source(), enrich.reconcile(target(), source(), []), [])
    old = tmp_path / "old"
    old.mkdir()
    report = [{"destination_id": "one", "comparison": {"status": "NO_MATCH"}}]
    for name, data in {"targets.json": [target()], "records.json": [record], "result.json": {"status": "SUCCESS"}, "report.json": report}.items():
        (old / name).write_text(json.dumps(data))
    current = {**record, "payload_checksum": job._record_checksum(record), "source_updated_at": "2026-12-02T00:00:00Z"}
    monkeypatch.setattr(job, "load_prepared", lambda root: {"count": 1, "comparison_counts": {"NO_MATCH": 1}})
    monkeypatch.setattr(job, "enforce_tos_gate", lambda *args: None)
    description = record["raw_payload"]["tripmind_enrichment"]["description"]
    monkeypatch.setattr(job, "serving_baseline", lambda *args: [target(description=description)])
    snapshot = SimpleNamespace(current_snapshot=lambda: SimpleNamespace(snapshot_id=123))
    monkeypatch.setattr(job, "get_iceberg_catalog", lambda *args: SimpleNamespace(load_table=lambda *args: snapshot))
    monkeypatch.setattr(job, "read_table_rows", lambda *args, **kwargs: [current])
    reviews = [{"destination_id": "one", "name": target()["canonical_name"], "description": None}]
    with pytest.raises(ValueError, match="Target source changed"):
        job.prepare_reviewed(None, None, tmp_path / "new", old, reviews)
    current["source_updated_at"] = "2026-12-01T07:00:00+07:00"
    assert job.prepare_reviewed(None, None, tmp_path / "new", old, reviews)["count"] == 1


def test_reviewed_followup_rejects_missing_duplicate_out_of_scope_or_unsupported_reviews():
    record = enrich.build_enriched_record(target(), source(), enrich.reconcile(target(), source(), []), [])
    current = target(description=record["raw_payload"]["tripmind_enrichment"]["description"])
    report = [{"destination_id": "one", "comparison": {"status": "NO_MATCH"}}]
    review = {"destination_id": "one", "name": current["canonical_name"], "description": None}
    for reviews in ([], [review, review], [{**review, "destination_id": "other"}]):
        with pytest.raises(ValueError, match="coverage"):
            enrich.build_reviewed_records([current], [record], reviews, report)
    for changes in (
        {"description": "Unsupported editorial description without evidence"},
        {"name": "A different destination"},
        {"wikidata_match_accepted": True},
    ):
        with pytest.raises(ValueError):
            enrich.build_reviewed_records([current], [record], [{**review, **changes}], report)
    changed = {**current, "description": "An intervening edit to the serving description"}
    with pytest.raises(ValueError, match="description"):
        enrich.build_reviewed_records([changed], [record], [review], report)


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
    assert enrich.reconcile(target(), source(wikidata="Q123", tourism="attraction"), [bridge])["status"] == "MATCHED"
    mountain = entity(instance="Q46831", description="group of mountains near Da Nang, Vietnam")
    assert enrich.reconcile(target(), source(wikidata="Q123", tourism="attraction"), [mountain])["status"] == "MATCHED"
    assert enrich.reconcile(target(category="FOOD"), source(wikidata="Q123"), [mountain])["status"] == "REVIEW_REQUIRED"


def test_publication_refuses_changed_non_target_fields_or_missing_national_ids():
    from pipelines.tripmind_de.enrichment_job import validate_publication_scope

    a = target(description=None, data_quality_score=55)
    b = target("two", record="node/2", description="Existing description", data_quality_score=60)
    record = enrich.build_enriched_record(a, source(), enrich.reconcile(a, source(), []), [])
    updated = {
        **a,
        "description": record["raw_payload"]["tripmind_enrichment"]["description"],
        "data_quality_score": 60,
    }
    validate_publication_scope([a, b], [updated, b], [record])
    with pytest.raises(ValueError, match="scope"):
        validate_publication_scope([a, b], [updated, {**b, "description": "Unexpected edit"}], [record])
    with pytest.raises(ValueError, match="IDs"):
        validate_publication_scope([a, b], [updated], [record])
    with pytest.raises(ValueError, match="scope"):
        validate_publication_scope([a, b], [{**updated, "estimated_ticket_price_vnd": 0}, b], [record])


def test_museum_never_matches_a_temple_complex_even_with_explicit_identity():
    temple = entity(instance="Q44539", description="Buddhist temple complex in Da Nang")
    assert enrich.reconcile(target(), source(wikidata="Q123"), [temple])["status"] == "REVIEW_REQUIRED"
    unknown = entity(instance="Q999999999", description="place in Vietnam")
    assert enrich.reconcile(target(), source(wikidata="Q123"), [unknown])["status"] == "REVIEW_REQUIRED"


def test_publication_holds_serving_lock_before_reading_baseline_and_unlocks_on_failure(monkeypatch, tmp_path):
    from pipelines.tripmind_de import enrichment_job

    class Connection:
        locked = False

        def cursor(self):
            return self

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def execute(self, sql):
            if "pg_advisory_unlock(731991)" in sql:
                self.locked = False
            if "pg_advisory_lock(731991)" in sql:
                self.locked = True

        def commit(self):
            pass

        def rollback(self):
            pass

    connection = Connection()

    def preflight(root):
        assert connection.locked, "preflight is exposed to a concurrent publisher"
        raise ValueError("abort without publishing")

    monkeypatch.setattr(enrichment_job, "load_prepared", preflight)
    with pytest.raises(ValueError, match="abort"):
        enrichment_job.publish(connection, None, tmp_path)
    assert not connection.locked
