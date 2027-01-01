"""The planner has to use what the traveler asked for: the town, the kind of place, the days and the hours."""
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.config import Settings, get_settings
from app.core.errors import register_exception_handlers
from app.core.security import AuthContext, get_current_user
from app.modules.demo_ai import router as planner
from app.modules.demo_ai.intent import choose_area, compose_days, wanted_categories
from app.modules.demo_ai.tools import GroundedTravelTools, can_be_visited


def _unit(label, code, province_code=None, name=None, places=0):
    return {"label": label, "id": code, "unit_code": code, "name": name or label, "places": places,
            "level_type": "COMMUNE_WARD_SPECIAL" if province_code else "PROVINCE_CITY",
            "province_id": province_code or code, "province_code": province_code or code,
            "province_name": f"province {province_code or code}"}


UNITS = [
    _unit("Thành phố Hồ Chí Minh", "79"), _unit("Vũng Tàu", "79"), _unit("Tỉnh Bình Dương", "79"),
    _unit("Phường Vũng Tàu", "26506", "79", places=292),
    _unit("Thành phố Hà Nội", "01"), _unit("Hà Nội", "01"),
    _unit("Thành phố Đà Nẵng", "48"), _unit("Đà Nẵng", "48"), _unit("Hội An", "48"), _unit("Tỉnh Quảng Nam", "48"),
    _unit("Phường Hội An", "20410", "48", places=513), _unit("Phường Hội An Đông", "20413", "48", places=151),
    _unit("Xã Hội An", "30600", "91"),
    _unit("Phường Sa Pa", "03006", "15", places=176), _unit("Phường Mũi Né", "22900", "68", places=259),
    _unit("Xã An Toàn", "21600", "52", places=3),
    _unit("Xã Tân Thành", "00001", "24", places=4), _unit("Phường Tân Thành", "00002", "37", places=5),
    _unit("Xã Đồng Văn", "00715", "08", places=54), _unit("Phường Đồng Văn", "13300", "37", places=1),
    _unit("Thành phố Huế", "46"),
]


@pytest.mark.parametrize(("prompt", "province", "town"), [
    ("Vũng Tàu cuối tuần đi biển", "79", "Vũng Tàu"),
    ("vung tau 2 ngay", "79", "Vũng Tàu"),
    ("Sapa 2 ngày", "15", "Sa Pa"),
    ("3 ngày đi biển Mũi Né", "68", "Mũi Né"),
    ("đi sa pa ngắm ruộng bậc thang", "15", "Sa Pa"),
    ("Gợi ý lịch trình Đà Nẵng - Hội An 1 ngày", "48", "Hội An"),
    ("Từ Hà Nội đi Sa Pa 3 ngày", "15", "Sa Pa"),
    ("Xã Đồng Văn 2 ngày", "08", "Đồng Văn"),
    ("Bảo tàng Hồ Chí Minh ở Hà Nội", "01", None),
    ("TPHCM 1 ngày ăn gì", "79", None),
    ("Quảng Nam 2 ngày", "48", None),
    ("Huế 2 ngày", "46", None),
])
def test_the_area_is_the_place_named_in_the_prompt(prompt, province, town):
    area = choose_area(prompt, UNITS)
    assert (area["unit_code"], area["town"]) == (province, town)


@pytest.mark.parametrize("prompt", [
    "Một chuyến đi vui và an toàn cho gia đình", "chuyến đi an toàn cho gia đình", "Tân Thành 2 ngày", "Đi đâu đó vui vui",
])
def test_an_unclear_area_is_not_guessed(prompt):
    assert choose_area(prompt, UNITS) is None


@pytest.mark.parametrize(("prompt", "expected"), [
    ("Phú Quốc 3 ngày đi biển", ["BEACH"]),
    ("Ăn gì ở Huế", ["FOOD"]),
    ("Hà Nội thích bảo tàng và leo núi", ["CULTURE", "MOUNTAIN"]),
    ("vung tau di bien", ["BEACH"]),
    ("Hà Nội 2 ngày", []),
    ("Chưa đến Huế bao giờ", []),
])
def test_wanted_categories(prompt, expected):
    assert wanted_categories(prompt) == expected


def _poi(name, category, lat=16.0, lng=108.0, score=70, hours=None):
    return {"destination_id": str(uuid4()), "canonical_name": name, "category": category, "latitude": lat,
            "longitude": lng, "data_quality_score": score, "opening_hours_json": hours}


def _pool():
    return ([_poi(f"Quán {i}", "FOOD", 16 + i / 100, score=90) for i in range(60)]
            + [_poi(f"Bảo tàng {i}", "CULTURE", 16 + i / 100, score=80) for i in range(60)]
            + [_poi(f"Bãi {i}", "BEACH", 16 + i / 100, score=60) for i in range(4)])


def test_a_beach_trip_starts_every_day_at_a_beach_and_has_one_meal():
    days = compose_days(_pool(), ["BEACH"], 2)
    assert [stop["day_number"] for stop in days].count(1) == 3
    assert {stop["category"] for stop in days if stop["category"] != "FOOD"} == {"BEACH"}
    assert [stop["category"] for stop in days].count("FOOD") == 2


def test_map_notes_that_cannot_be_visited_are_left_out():
    pool = [_poi(name, "CULTURE") for name in ("Access prohibited - military area", "100 (2)", "Abandoned building", "Cổng Tò Vò")]
    assert [stop["canonical_name"] for stop in compose_days(pool, [], 1)] == ["Cổng Tò Vò"]


def test_a_place_open_only_late_at_night_is_not_offered():
    assert can_be_visited(_poi("Bar", "FOOD", hours={"raw": "20:00-24:00"})) is False
    assert can_be_visited(_poi("Chợ", "FOOD")) is True


@pytest.mark.parametrize("num_days", [1, 5, 10, 14])
def test_no_day_of_a_long_trip_is_empty(num_days):
    stops = compose_days(_pool(), [], num_days)
    assert {stop["day_number"] for stop in stops} == set(range(1, num_days + 1))
    assert len({stop["destination_id"] for stop in stops}) == len(stops)


def _check(pois, num_days=1):
    return GroundedTravelTools(db=None, valhalla_url="").check_opening_hours_feasibility(pois, num_days=num_days)


def test_visits_are_moved_inside_the_opening_hours():
    result = _check([_poi("Chợ đêm", "FOOD", hours={"raw": "17:30-23:00"}), _poi("Bánh cuốn sáng", "FOOD", hours={"raw": "07:00-10:30"})])
    assert [(stop["canonical_name"], stop["planned_time"]) for stop in result["scheduled_stops"]] == [
        ("Bánh cuốn sáng", "08:30"), ("Chợ đêm", "18:30")]
    assert result["feasible"] is True
    assert result["warnings"] == []


def test_a_visit_that_never_fits_is_reported():
    result = _check([_poi("Bánh Cuốn Sáng", "FOOD", hours={"raw": "05:00-08:30"})])
    assert result["feasible"] is False
    assert "Bánh Cuốn Sáng" in result["warnings"][0] and "05:00-08:30" in result["warnings"][0]


def test_a_weekly_closing_day_is_reported():
    result = _check([_poi("Bảo tàng", "CULTURE", hours={"raw": "Mo off; Tu-Su 08:00-17:00"})])
    assert result["feasible"] is True
    assert "T2" in result["warnings"][0]


def test_stops_are_listed_in_the_order_they_are_visited():
    result = _check([_poi(str(i), "CULTURE") for i in range(6)], num_days=2)
    order = [(stop["day_number"], stop["planned_time"]) for stop in result["scheduled_stops"]]
    assert order == sorted(order)


def test_two_different_wishes_do_not_share_a_cached_plan(monkeypatch):
    asked = []

    class Tools(GroundedTravelTools):
        def resolve_admin_unit(self, query):
            return {"id": "91", "unit_code": "91", "name": "Tỉnh An Giang"}

        def search_gold_destinations(self, **kwargs):
            asked.append(kwargs)
            return [_poi("Bãi Sao", "BEACH"), _poi("Cafe", "FOOD")]

        def validate_itinerary(self, destination_ids):
            return True

        def find_plan_b_alternatives(self, **kwargs):
            return []

        def route_segment(self, **kwargs):
            return {"routing_status": "ROUTING_UNAVAILABLE"}

    class Redis(dict):
        def get_json(self, key):
            return self.get(key)

        def set_json(self, key, value, ttl_seconds=60):
            self[key] = value

    monkeypatch.setattr(planner, "GroundedTravelTools", Tools)
    app = FastAPI()
    app.state.redis = Redis()
    app.state.db = SimpleNamespace(fetch_one=lambda *_: None, execute=lambda *_: 1)
    register_exception_handlers(app)
    app.include_router(planner.router)
    app.dependency_overrides[get_current_user] = lambda: AuthContext("USER", str(uuid4()), "TRAVELER")
    app.dependency_overrides[get_settings] = lambda: Settings(_env_file=None, llm_provider="mock")
    client = TestClient(app)

    def plan(prompt):
        response = client.post("/api/v1/demo/agent/plan", json={"prompt": prompt, "num_days": 1})
        assert response.status_code == 200, response.text
        return response.json()

    assert plan("An Giang đi biển")["cache_hit"] is False
    assert plan("An Giang ăn gì")["cache_hit"] is False
    assert plan("An Giang đi biển")["cache_hit"] is True
    assert len(asked) == 2
