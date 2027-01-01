"""Add or remove labelled sample trips, guide routes and inquiries for the demo accounts.

Every row has a fixed ID, belongs to demo@tripmind.vn or guide@tripmind.vn and is titled
"(mẫu)". Places come from the existing catalogue; none are created or marked as verified.
"""

from __future__ import annotations

import argparse
import json
import sys
import uuid
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import psycopg
from psycopg.rows import dict_row

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "services" / "api"))
sys.path.insert(0, str(ROOT))

from app.core.config import get_settings  # noqa: E402
from app.modules.finance.router import _recompute_category_budget_in_tx, _recompute_settlements_in_tx  # noqa: E402
from app.modules.finance.service import split_equal_vnd  # noqa: E402
from pipelines.tripmind_de.settings import get_pipeline_settings  # noqa: E402

TRAVELER_EMAIL = "demo@tripmind.vn"
GUIDE_EMAIL = "guide@tripmind.vn"
NAMESPACE = uuid.UUID("6f1d3c0e-3c7a-4b60-9a35-5d9f0c2f7a10")
LABEL = "(mẫu)"

# A stop is (day, time, minutes, place name, note).
DA_NANG = [
    (1, "08:30", 90, "Bảo tàng Đà Nẵng", "Bắt đầu ngày đầu tiên trong nhà"),
    (1, "11:30", 75, "Chợ Cồn", "Ăn trưa"),
    (1, "16:00", 120, "Bãi biển Mỹ Khê", "Tắm biển khi nắng dịu"),
    (1, "19:30", 60, "Cầu Rồng", "Đi dạo buổi tối"),
    (2, "08:00", 150, "Ngũ Hành Sơn", "Mang giày dễ đi bộ"),
    (2, "15:30", 120, "Chùa Cầu", "Dạo phố cổ Hội An"),
    (3, "09:00", 90, "Bảo tàng Nghệ thuật Điêu khắc Chăm Đà Nẵng", "Điểm cuối trước khi về"),
]
HUE = [
    (1, "09:00", 90, "Bảo tàng Cổ vật Cung đình Huế", None),
    (1, "15:00", 75, "Chợ Đông Ba", "Ăn vặt và mua quà"),
    (2, "08:00", 90, "Lăng Minh Mạng", "Đi sớm cho mát"),
    (2, "10:30", 75, "Lăng Khải Định", None),
    (2, "14:30", 90, "Lăng Tự Đức", None),
]
HA_NOI = [
    (1, "09:00", 120, "Bảo tàng Dân tộc học Việt Nam", None),
    (1, "14:00", 120, "Hoàng thành Thăng Long", None),
    (1, "17:00", 60, "Hồ Hoàn Kiếm", "Đi dạo buổi chiều"),
    (2, "09:00", 45, "Chùa Một Cột", None),
    (2, "10:30", 120, "Bảo tàng Mỹ thuật Việt Nam", None),
]
SAI_GON = [
    (1, "08:30", 90, "Dinh Độc Lập", None),
    (1, "10:15", 30, "Nhà thờ Đức Bà Sài Gòn", "Chụp ảnh bên ngoài"),
    (1, "10:50", 30, "Bưu điện Trung tâm Sài Gòn", None),
    (1, "11:45", 75, "Chợ Bến Thành", "Ăn trưa"),
    (1, "14:00", 120, "Bảo tàng Chứng tích Chiến tranh", None),
]
NHA_TRANG = [
    (1, "08:00", 75, "Tháp Po Nagar", None),
    (1, "10:00", 90, "Bảo tàng Hải dương học Nha Trang", None),
    (1, "15:00", 60, "Hội quán vịnh Nha Trang", None),
]

TEMPLATES = [
    ("da-nang", "48", f"Đà Nẵng và Hội An 3 ngày {LABEL}", DA_NANG),
    ("hue", "46", f"Huế 2 ngày: chợ và lăng tẩm {LABEL}", HUE),
    ("ha-noi", "01", f"Hà Nội 2 ngày: bảo tàng và hồ Gươm {LABEL}", HA_NOI),
    ("sai-gon", "79", f"Trung tâm Sài Gòn trong 1 ngày {LABEL}", SAI_GON),
    ("nha-trang", "56", f"Nha Trang 1 ngày {LABEL}", NHA_TRANG),
]

TRIPS: list[dict[str, Any]] = [
    {
        "key": "da-nang", "title": f"Gia đình đi Đà Nẵng {LABEL}", "starts_in": 5, "mode": "CAR",
        "province": "48", "stops": DA_NANG,
        "limits": {"ACCOMMODATION": 3_000_000, "FOOD": 2_000_000, "ACTIVITY": 1_000_000, "TRANSPORT": 1_500_000},
        "items": [("ACCOMMODATION", "Đặt cọc phòng", 1_200_000), ("FOOD", "Đồ ăn mang theo", 1_700_000),
                  ("TRANSPORT", "Đổ xăng", 600_000)],
        "members": ["An", "Bình", "Chi"],
        "expenses": [("An", "Thuê xe", 1_500_000), ("Bình", "Ăn tối ngày đầu", 690_000)],
    },
    {
        "key": "hue", "title": f"Hai ngày ở Huế {LABEL}", "starts_in": 10, "mode": "MOTORCYCLE",
        "province": "46", "stops": HUE,
        "limits": {"ACCOMMODATION": 800_000, "FOOD": 600_000, "ACTIVITY": 500_000, "TRANSPORT": 300_000},
        "items": [], "members": [], "expenses": [],
    },
    {
        "key": "sai-gon", "title": f"Dạo trung tâm Sài Gòn {LABEL}", "starts_in": -20, "mode": "WALKING",
        "province": "79", "stops": SAI_GON,
        "limits": {"FOOD": 300_000, "ACTIVITY": 200_000},
        "items": [("FOOD", "Ăn trưa và cà phê", 340_000), ("ACTIVITY", "Vé tham quan", 105_000)],
        "members": [], "expenses": [],
    },
]

# (key, province, days from today, people, message, status, guide reply)
INQUIRIES = [
    ("new", "48", 6, 4, f"Nhà mình có 2 trẻ nhỏ, bạn dẫn đi Hội An buổi chiều được không? {LABEL}", "PENDING", None),
    ("contacted", "46", 11, 2, f"Mình muốn đi thăm các lăng ở Huế trong một ngày. {LABEL}", "CONTACTED",
     "Mình đã nhận tin, sẽ gửi lịch gợi ý."),
    ("accepted", "79", 15, 3, f"Nhóm mình cần người dẫn đi bộ quanh trung tâm Sài Gòn. {LABEL}", "ACCEPTED",
     "Hẹn 8 giờ 15 trước cổng Dinh Độc Lập."),
]


def sample_id(kind: str, *parts: object) -> str:
    return str(uuid.uuid5(NAMESPACE, "/".join([kind, *map(str, parts)])))


TEMPLATE_IDS = [sample_id("template", key) for key, *_ in TEMPLATES]
TRIP_IDS = [sample_id("trip", trip["key"]) for trip in TRIPS]
INQUIRY_IDS = [sample_id("inquiry", key) for key, *_ in INQUIRIES]


def _user_id(cur: Any, email: str) -> str:
    cur.execute("SELECT id::text AS id FROM users WHERE email = %s AND status = 'ACTIVE'", (email,))
    row = cur.fetchone()
    if not row:
        raise SystemExit(f"Missing demo account {email}; run `make bootstrap` on a local stack first.")
    return row["id"]


def _places(cur: Any) -> dict[tuple[str, str], dict[str, Any]]:
    wanted = {(province, stop[3]) for _, province, _, stops in TEMPLATES for stop in stops}
    wanted |= {(trip["province"], stop[3]) for trip in TRIPS for stop in trip["stops"]}
    cur.execute(
        """
        SELECT DISTINCT ON (province_code, canonical_name)
               id::text AS id, province_code, canonical_name, category
        FROM destinations
        WHERE serving_active AND canonical_name = ANY(%s)
        ORDER BY province_code, canonical_name, data_quality_score DESC, id
        """,
        (sorted({name for _, name in wanted}),),
    )
    found = {(row["province_code"], row["canonical_name"]): row for row in cur.fetchall()}
    missing = sorted(wanted - found.keys())
    if missing:
        raise SystemExit(
            "The sample places come from the nationwide province crawl, not from `make bootstrap` alone "
            f"(see README, scripts.crawl_provinces). Missing: {missing}"
        )
    return found


def _add_template(cur: Any, guide: str, places: dict, key: str, province: str, title: str, stops: list) -> int:
    enriched = [
        {
            "stop_index": index, "destination_id": places[province, name]["id"], "canonical_name": name,
            "category": places[province, name]["category"], "day_number": day, "time_slot": time, "note": note,
        }
        for index, (day, time, _, name, note) in enumerate(stops)
    ]
    cur.execute(
        """
        INSERT INTO guide_itinerary_templates
            (id, creator_guide_id, province_code, title, description, stops_json, is_published)
        VALUES (%s, %s, %s, %s, %s, %s::jsonb, TRUE)
        ON CONFLICT (id) DO NOTHING
        """,
        (sample_id("template", key), guide, province, title,
         "Dữ liệu mẫu để xem thử. Hãy kiểm tra giờ mở cửa và giá vé trước khi đi.", json.dumps(enriched)),
    )
    return cur.rowcount


def _add_trip(cur: Any, owner: str, places: dict, trip: dict[str, Any], today: date) -> int:
    trip_id = sample_id("trip", trip["key"])
    start = today + timedelta(days=trip["starts_in"])
    end = start + timedelta(days=max(stop[0] for stop in trip["stops"]) - 1)
    cur.execute(
        """
        INSERT INTO demo_trips (id, owner_user_id, title, start_date, end_date, transport_mode)
        VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT (id) DO NOTHING
        """,
        (trip_id, owner, trip["title"], start, end, trip["mode"]),
    )
    if not cur.rowcount:
        return 0  # Keep whatever the demo user changed in an existing sample trip.
    for order, (day, time, minutes, name, note) in enumerate(trip["stops"], 1):
        cur.execute(
            """
            INSERT INTO trip_stops (trip_id, destination_id, day_number, stop_order, planned_time, duration_minutes, note)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            """,
            (trip_id, places[trip["province"], name]["id"], day, order, time, minutes, note),
        )
    for category, limit in trip["limits"].items():
        cur.execute(
            "INSERT INTO trip_budgets (trip_id, category, limit_vnd) VALUES (%s, %s, %s)", (trip_id, category, limit)
        )
    for category, title, amount in trip["items"]:
        cur.execute(
            "INSERT INTO budget_items (trip_id, user_id, category, title, amount_vnd) VALUES (%s, %s, %s, %s, %s)",
            (trip_id, owner, category, title, amount),
        )
    for category in trip["limits"]:
        _recompute_category_budget_in_tx(cur, trip_id, category)
    members = {name: sample_id("member", trip["key"], name) for name in trip["members"]}
    for name, member_id in members.items():
        cur.execute(
            "INSERT INTO trip_group_members (id, trip_id, display_name) VALUES (%s, %s, %s)", (member_id, trip_id, name)
        )
    for payer, title, amount in trip["expenses"]:
        expense_id = sample_id("expense", trip["key"], title)
        cur.execute(
            """
            INSERT INTO trip_group_expenses (id, trip_id, payer_member_id, title, amount_vnd, split_mode, created_by)
            VALUES (%s, %s, %s, %s, %s, 'EQUAL', %s)
            """,
            (expense_id, trip_id, members[payer], title, amount, owner),
        )
        for member_id, share in split_equal_vnd(amount, list(members.values()), members[payer]).items():
            cur.execute(
                "INSERT INTO trip_expense_splits (expense_id, member_id, amount_vnd) VALUES (%s, %s, %s)",
                (expense_id, member_id, share),
            )
    if members:
        _recompute_settlements_in_tx(cur, trip_id)
    return 1


def add_samples(conn: psycopg.Connection, today: date) -> dict[str, int]:
    """Insert missing sample rows in one transaction; existing ones are left untouched."""
    with conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
        traveler, guide = _user_id(cur, TRAVELER_EMAIL), _user_id(cur, GUIDE_EMAIL)
        places = _places(cur)
        added = {
            "guide_routes": sum(_add_template(cur, guide, places, *template) for template in TEMPLATES),
            "trips": sum(_add_trip(cur, traveler, places, trip, today) for trip in TRIPS),
            "inquiries": 0,
        }
        for key, province, days, people, message, status, reply in INQUIRIES:
            cur.execute(
                """
                INSERT INTO micro_tour_inquiries (id, guide_user_id, traveler_user_id, province_code,
                    preferred_date, group_size, message, status, guide_response_note)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT (id) DO NOTHING
                """,
                (sample_id("inquiry", key), guide, traveler, province, today + timedelta(days=days), people,
                 message, status, reply),
            )
            added["inquiries"] += cur.rowcount
        return added


def remove_samples(conn: psycopg.Connection) -> dict[str, int]:
    """Delete only the fixed sample IDs; copies made from a sample route stay with their owners."""
    with conn.transaction(), conn.cursor() as cur:
        removed = {}
        # Splits restrict member deletion, so group expenses go before the trips that own both.
        cur.execute("DELETE FROM trip_group_expenses WHERE trip_id = ANY(%s::uuid[])", (TRIP_IDS,))
        for name, table, ids in (
            ("guide_routes", "guide_itinerary_templates", TEMPLATE_IDS),
            ("trips", "demo_trips", TRIP_IDS),
            ("inquiries", "micro_tour_inquiries", INQUIRY_IDS),
        ):
            cur.execute(f"DELETE FROM {table} WHERE id = ANY(%s::uuid[])", (ids,))
            removed[name] = cur.rowcount
        return removed


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--remove", action="store_true", help="delete the sample rows instead of adding them")
    args = parser.parse_args()
    if get_settings().environment.strip().lower() in {"production", "prod"}:
        raise SystemExit("Sample data is for local and demo environments only.")
    with psycopg.connect(get_pipeline_settings().database_url) as conn:
        result = remove_samples(conn) if args.remove else add_samples(conn, date.today())
    print(("Removed" if args.remove else "Added"), result)


if __name__ == "__main__":
    main()
