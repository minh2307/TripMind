"""Sample data must stay recognisable, internally consistent and safe to remove."""

import pytest

from app.modules.finance.service import BUDGET_CATEGORIES
from scripts import seed_demo_data as seed


@pytest.mark.parametrize("stops", [*(t[3] for t in seed.TEMPLATES), *(t["stops"] for t in seed.TRIPS)])
def test_stops_are_in_order_without_overlap(stops):
    days = sorted({stop[0] for stop in stops})
    assert days == list(range(1, len(days) + 1))
    previous = (1, 0)
    for day, time, minutes, _, _ in stops:
        hour, minute = map(int, time.split(":"))
        start = (day, hour * 60 + minute)
        assert start >= previous
        previous = (day, start[1] + minutes)


def test_every_visible_sample_is_labelled():
    texts = [t[2] for t in seed.TEMPLATES] + [t["title"] for t in seed.TRIPS] + [i[4] for i in seed.INQUIRIES]
    assert all(seed.LABEL in text for text in texts)


def test_finance_samples_reference_known_categories_and_members():
    for trip in seed.TRIPS:
        assert set(trip["limits"]) <= set(BUDGET_CATEGORIES)
        assert {item[0] for item in trip["items"]} <= set(trip["limits"])
        assert {expense[0] for expense in trip["expenses"]} <= set(trip["members"])


def test_ids_are_fixed_and_distinct():
    ids = seed.TEMPLATE_IDS + seed.TRIP_IDS + seed.INQUIRY_IDS
    assert len(set(ids)) == len(ids)
    # Changing these would orphan rows that are already in somebody's database.
    assert seed.TEMPLATE_IDS[0] == "d94f652b-e95c-5b92-ad37-f9a8b9aa0a4f"
    assert seed.TRIP_IDS[0] == "95f76cc8-7e09-50a9-a3de-7f2d8231cb76"
    assert seed.INQUIRY_IDS[0] == "33f77342-7b73-58d2-8109-0158f9bc9687"


def test_production_is_refused(monkeypatch):
    monkeypatch.setattr(seed, "get_settings", lambda: type("S", (), {"environment": "Production"})())
    monkeypatch.setattr(seed.psycopg, "connect", lambda *_: pytest.fail("must not connect"))
    monkeypatch.setattr("sys.argv", ["seed_demo_data"])
    with pytest.raises(SystemExit):
        seed.main()
