def osm_record(identifier, name, tags, version=1, **extra_payload):
    return {
        "source_name": "OSM_OVERPASS_GEOFABRIK",
        "source_record_id": f"node/{identifier}",
        "source_updated_at": f"2026-12-{version:02}T00:00:00Z",
        "province_code": "48",
        "raw_name": name,
        "latitude": 16.0,
        "longitude": 108.0,
        "raw_payload": {"version": version, "tags": tags, **extra_payload},
    }


def test_curation_prioritizes_supported_hours_and_exact_fees():
    from scripts.golden_seed import select_pois

    rows = [
        osm_record(1, "Chợ", {"opening_hours": "Mo-Su 08:00-17:00", "charge": "20.000 VND"}),
        osm_record(2, "Bảo tàng", {"fee": "no"}),
        osm_record(3, "Di tích", {"fee": "yes", "charge": "20000", "opening_hours": "sunrise-sunset"}),
        osm_record(4, "Công viên", {"fee": "no", "fee:conditional": "yes @ weekends"}),
        osm_record(5, "Bãi biển", {}, estimated_ticket_price_vnd=0),
        osm_record(6, "Vườn hoa", {"fee": "donation", "charge": "20,000 VND"}),
    ]
    pois = select_pois(rows, limit=6)
    assert [p["source_record_id"] for p in pois][:2] == ["node/1", "node/2"]
    assert [p["ticket_price_vnd"] for p in pois] == [20000, 0, None, None, None, None]
    assert pois[0]["opening_hours_raw"] == "Mo-Su 08:00-17:00"
    assert pois[0]["attribute_tags"]["charge"] == "20.000 VND"
    assert all(p["opening_hours_raw"] is None for p in pois[1:])


def test_curation_does_not_restore_old_fees_or_choose_a_conflicting_amount():
    from scripts.golden_seed import select_pois

    rows = [
        osm_record(1, "Nhà hát", {"fee": "no"}),
        osm_record(1, "Nhà hát", {"opening_hours": "24/7"}, version=2),
        osm_record(2, "Di tích", {"fee": "no", "opening_hours": "09:00-17:00"}),
        osm_record(3, "Di tích", {"charge": "20.000 VND"}),
    ]
    pois = select_pois(rows, limit=3)
    assert len(pois) == 2
    assert {p["source_record_id"]: p["ticket_price_vnd"] for p in pois} == {"node/1": None, "node/2": None}
    assert {p["opening_hours_raw"] for p in pois} == {"24/7", "09:00-17:00"}


def test_curation_normalizes_unambiguous_clock_spelling_and_keeps_raw_evidence():
    from scripts.golden_seed import select_pois

    rows = [
        osm_record(1, "Chợ", {"opening_hours": "8:00 - 22:00"}),
        osm_record(2, "Bảo tàng", {"opening_hours": "5h - 17h"}),
        osm_record(3, "Di tích", {"opening_hours": "10:00 - late"}),
    ]
    pois = select_pois(rows, limit=3)
    assert [p["opening_hours_raw"] for p in pois] == ["08:00-22:00", "05:00-17:00", None]
    assert pois[1]["attribute_tags"]["opening_hours"] == "5h - 17h"


def test_linked_ticket_office_prices_the_attraction_and_keeps_separate_provenance():
    from scripts.golden_seed import apply_osm_updates, select_pois

    entrance = osm_record(1, "Động Âm Phủ", {"natural": "cave_entrance", "fee": "yes"})
    office = osm_record(2, "Động Âm Phủ", {"shop": "ticket", "fee": "yes", "charge": "20 000 VND"}, version=5)
    office["ticket_for"] = "node/1"

    [poi] = select_pois([entrance, office], limit=2)
    assert poi["source_record_id"] == "node/1"
    assert poi["ticket_price_vnd"] == 20_000
    assert poi["attribute_tags"] == {"fee": "yes"}
    assert poi["ticket_price_source"]["source_url"] == "https://www.openstreetmap.org/node/2/history/5"

    entrance["raw_payload"]["tags"]["fee:conditional"] = "no @ Su"
    [poi] = select_pois([entrance, office], limit=2)
    assert poi["ticket_price_vnd"] is None
    assert "ticket_price_source" not in poi

    del entrance["raw_payload"]["tags"]["fee:conditional"]
    [poi] = select_pois(apply_osm_updates([entrance, office], {"node/2": {"action": "delete"}}), limit=2)
    assert poi["ticket_price_vnd"] is None


def test_osm_delta_removes_deleted_poi_and_replaces_superseded_tags():
    from scripts.golden_seed import apply_osm_updates, select_pois

    rows = [
        osm_record(1, "Bảo tàng", {"opening_hours": "08:00-17:00", "fee": "no"}),
        osm_record(2, "Di tích", {"fee": "no"}),
    ]
    updates = {
        "node/1": {
            "sequence": 5012, "action": "modify", "version": 2, "updated_at": "2026-12-15T10:00:00Z",
            "attribute_tags": {"fee": "yes", "charge": "60,000 VND"},
        },
        "node/2": {"sequence": 5010, "action": "delete", "version": 1, "updated_at": "2026-12-17T10:00:00Z"},
    }
    pois = select_pois(apply_osm_updates(rows, updates), limit=2)
    assert [p["source_record_id"] for p in pois] == ["node/1"]
    assert pois[0]["opening_hours_raw"] is None
    assert pois[0]["ticket_price_vnd"] == 60_000
    assert pois[0]["source_version"] == 2
    assert pois[0]["osm_update_sequence"] == 5012
    assert pois[0]["location_source_version"] == 1
