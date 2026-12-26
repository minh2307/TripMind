"""Pagination must not depend on the database's physical row order."""

import sqlite3
from types import SimpleNamespace

from app.modules.destinations.router import search_destinations


class SearchDatabase:
    def __init__(self, identifiers):
        self.connection = sqlite3.connect(":memory:")
        self.connection.row_factory = sqlite3.Row
        self.connection.create_function("ST_X", 1, lambda _: 108.22)
        self.connection.create_function("ST_Y", 1, lambda _: 16.06)
        self.connection.execute("""CREATE TABLE destinations (
            id TEXT, canonical_name TEXT, category TEXT, location TEXT, province_code TEXT,
            administrative_unit_id TEXT, opening_hours_json TEXT, estimated_ticket_price_vnd INTEGER,
            verification_status TEXT, data_quality_score INTEGER, primary_source TEXT,
            is_stale BOOLEAN, updated_at TEXT, serving_active BOOLEAN, description TEXT,
            redistribution_policy TEXT DEFAULT 'PUBLIC_OK')""")
        self.connection.executemany("""INSERT INTO destinations VALUES (?, 'Same cafe', 'FOOD', '', '48',
            NULL, NULL, NULL, 'UNVERIFIED', 55, 'OSM', FALSE, '2026-12-14', TRUE, 'Quán cà phê tại Đà Nẵng.', 'PUBLIC_OK')""", [(value,) for value in identifiers])

    def execute(self, sql, params):
        # Translate only PostgreSQL parameter/cast syntax; SQLite executes the real ordering.
        return self.connection.execute(sql.replace("%s", "?").replace("::text", "").replace("::geometry", ""), params)

    def fetch_one(self, sql, params=()):
        row = self.execute(sql, params).fetchone()
        return dict(row) if row else None

    def fetch_all(self, sql, params=()):
        return [dict(row) for row in self.execute(sql, params).fetchall()]


def test_destination_pages_are_stable_across_physical_row_order():
    identifiers = [f"00000000-0000-4000-8000-{index:012d}" for index in range(1, 21)]
    results = []
    for order in (identifiers, list(reversed(identifiers))):
        db = SearchDatabase(order)
        request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(db=db, redis=None)))
        pages = []
        for page in range(1, 5):
            response = search_destinations(request, q=None, admin_unit=None, category=None,
                min_dq_score=None, page=page, page_size=5, _caller=None)
            assert response["total"] == 20
            assert all(row.get("description") == "Quán cà phê tại Đà Nẵng." for row in response["items"])
            pages.append([row["destination_id"] for row in response["items"]])
        assert {identifier for batch in pages for identifier in batch} == set(identifiers)
        results.append(pages)
        db.connection.close()
    assert results[0] == results[1]
