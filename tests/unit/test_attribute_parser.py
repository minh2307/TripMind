"""DE-3-03: optional source attributes must never become invented defaults."""

import pytest

from pipelines.tripmind_de.attribute_parser import (
    parse_destination_attributes,
    parse_opening_hours,
    parse_vnd_price,
)

DAYS = ["Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"]


def test_hours_preserve_order_split_intervals_and_exceptions():
    result = parse_opening_hours("Mo-Fr 08:00-12:00,13:00-17:00; We off; Sa-Su 22:00-02:00")
    assert result["timezone"] == "Asia/Ho_Chi_Minh"
    assert result["rules"] == [
        {
            "days": DAYS[:5],
            "state": "open",
            "intervals": [
                {"start": "08:00", "end": "12:00", "ends_next_day": False},
                {"start": "13:00", "end": "17:00", "ends_next_day": False},
            ],
        },
        {"days": ["We"], "state": "closed", "intervals": []},
        {
            "days": ["Sa", "Su"],
            "state": "open",
            "intervals": [
                {"start": "22:00", "end": "02:00", "ends_next_day": True},
            ],
        },
    ]


@pytest.mark.parametrize("value", ["24/7", "00:00-24:00", {"daily": "00:00-24:00"}])
def test_explicit_all_day_is_supported(value):
    assert parse_opening_hours(value)["rules"] == [
        {
            "days": DAYS,
            "state": "open",
            "intervals": [
                {"start": "00:00", "end": "24:00", "ends_next_day": False},
            ],
        },
    ]


def test_legacy_raw_weekday_list_wraparound_and_closure():
    result = parse_opening_hours({"raw": "Fr-Mo 08:30-18:00; Tu,Th closed"})
    assert result["raw"] == "Fr-Mo 08:30-18:00; Tu,Th closed"
    assert result["rules"][0]["days"] == ["Fr", "Sa", "Su", "Mo"]
    assert result["rules"][1] == {"days": ["Tu", "Th"], "state": "closed", "intervals": []}


@pytest.mark.parametrize(
    "value",
    [
        None,
        "",
        "unknown",
        {},
        {"daily": None},
        True,
        24,
        "Mo-Fr 08:00-18:00; PH off",
        "sunrise-sunset",
        "Apr-Oct 08:00-18:00",
        'Mo 08:00-18:00 "by appointment"',
        "Mo 08:00-18:00 || off",
        "25:00-26:00",
        "24:00-08:00",
        "08:60-17:00",
        "08:00-08:00",
        "Mo 08:00-18:00;",
        "Mo 08:00-18:00; nonsense",
    ],
)
def test_unsupported_hours_remain_null_atomically(value):
    assert parse_opening_hours(value) is None


@pytest.mark.parametrize(
    "value",
    [
        {"daily": "08:00-17:00", "PH": "off"},
        {"daily": "24/7", "raw": "Mo-Fr 08:00-17:00; PH off"},
        {"raw": "24/7", "season": "Apr-Oct"},
    ],
)
def test_hours_envelopes_cannot_hide_exceptions(value):
    assert parse_opening_hours(value) is None


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (0, 0),
        (50000, 50000),
        ("50000", 50000),
        ("50.000 đ", 50000),
        ("50,000 VND", 50000),
        ("VND 50 000", 50000),
        ("50\u00a0000 ₫", 50000),
        ("free", 0),
        ("miễn phí", 0),
        ("0 VND", 0),
        (2**63 - 1, 2**63 - 1),
    ],
)
def test_exact_vnd_values(value, expected):
    assert parse_vnd_price(value) == expected


@pytest.mark.parametrize(
    "value",
    [
        None,
        "",
        True,
        False,
        -1,
        1.5,
        50000.0,
        2**63,
        "-50000",
        "50.50 VND",
        "50,00 VND",
        "50,000.000 VND",
        "5 USD",
        "50k",
        "50000-100000 VND",
        "50000 VND/person",
        "yes",
        "donation",
        "1" * 5000,
    ],
)
def test_ambiguous_or_invalid_vnd_remains_null(value):
    assert parse_vnd_price(value) is None


def test_osm_charge_requires_currency_and_does_not_convert_foreign_money():
    assert parse_vnd_price("50000", currency_required=True) is None
    assert parse_vnd_price("50000 VND", currency_required=True) == 50000
    assert parse_destination_attributes({"tags": {"charge": "5 USD", "fee": "yes"}}) == (None, None)


def test_nested_osm_and_legacy_sources():
    hours, price = parse_destination_attributes({"tags": {"opening_hours": "24/7", "charge": "20.000 VND"}})
    assert hours["rules"][0]["days"] == DAYS
    assert price == 20000
    hours, price = parse_destination_attributes(
        {"opening_hours_json": {"daily": "06:00-22:00"}, "ticket_price_vnd_raw": "65.000 đ"}
    )
    assert hours["rules"][0]["intervals"][0]["start"] == "06:00"
    assert price == 65000
    assert parse_destination_attributes({"estimated_ticket_price_vnd": 0}) == (None, 0)


@pytest.mark.parametrize(
    "tags",
    [
        {},
        {"fee": "yes"},
        {"charge": "50000"},
        {"fee": "no", "charge": "50000 VND"},
        {"fee": "no", "fee:conditional": "yes @ (PH)"},
        {"charge": "50000 VND", "charge:conditional": "0 @ (Su)"},
    ],
)
def test_osm_uncertain_fees_never_default_to_free(tags):
    assert parse_destination_attributes({"tags": tags}) == (None, None)


def test_only_explicit_free_osm_yields_zero():
    assert parse_destination_attributes({"tags": {"fee": "no"}}) == (None, 0)


@pytest.mark.parametrize("price", [True, False, -1, 1.5, "50000", 2**63])
def test_invalid_normalized_price_is_a_dq_error(price):
    with pytest.raises(ValueError, match="INVALID_TICKET_PRICE"):
        parse_destination_attributes({"estimated_ticket_price_vnd": price})


@pytest.mark.parametrize("price", [-1, True, 1.5])
def test_invalid_typed_legacy_price_remains_a_dq_error(price):
    with pytest.raises(ValueError, match="INVALID_TICKET_PRICE"):
        parse_destination_attributes({"ticket_price_vnd_raw": price})
