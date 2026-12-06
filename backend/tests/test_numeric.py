from decimal import Decimal

import pytest

from app.schemas.verification import NumericValue
from app.services.numeric import (
    compare_numeric_values,
    normalize_period,
    parse_numeric_value,
)


@pytest.mark.parametrize(
    ("text", "value", "currency", "unit", "period"),
    [
        ("$2.1M", Decimal("2100000"), "USD", "amount", None),
        ("2,100,000", Decimal("2100000"), None, None, None),
        ("2.1 million USD", Decimal("2100000"), "USD", "amount", None),
        ("INR 40 crore", Decimal("400000000"), "INR", "amount", None),
        ("40,00,00,000 INR", Decimal("400000000"), "INR", "amount", None),
        ("Rs 5 lakh", Decimal("500000"), "INR", "amount", None),
        ("15% YoY", Decimal("15"), None, "percent", "year_over_year"),
        ("2.5 billion", Decimal("2500000000"), None, "amount", None),
        ("5 lakh users", Decimal("500000"), None, "users", None),
        (
            "Revenue reached $2.1M in FY2025",
            Decimal("2100000"),
            "USD",
            "amount",
            "fiscal_year:2025",
        ),
    ],
)
def test_numeric_value_normalization(text, value, currency, unit, period):
    normalized = parse_numeric_value(text)
    assert isinstance(normalized, NumericValue)
    assert normalized.value == value
    assert normalized.currency == currency
    assert normalized.unit == unit
    assert normalized.period == period
    assert normalized.original_text


@pytest.mark.parametrize(
    ("text", "currency"),
    [
        ("₹100", "INR"),
        ("€100", "EUR"),
        ("£100", "GBP"),
    ],
)
def test_currency_symbols_parse_to_expected_currencies(text, currency):
    normalized = parse_numeric_value(text)
    assert normalized is not None
    assert normalized.value == Decimal("100")
    assert normalized.currency == currency
    assert normalized.unit == "amount"


@pytest.mark.parametrize(
    ("left", "right", "expected"),
    [
        ("INR 40 crore", "40,00,00,000 INR", "match"),
        ("$100", "$110", "match"),
        ("$100", "$111", "mismatch"),
        ("15% YoY", "15 percent year-over-year", "match"),
        ("5 lakh users", "500,000 users", "match"),
    ],
)
def test_numeric_comparison(left, right, expected):
    result = compare_numeric_values(left, right)
    assert result.status == expected


def test_comparison_uses_configured_market_size_tolerance():
    ordinary = compare_numeric_values("$100M", "$120M")
    market = compare_numeric_values(
        "$100M",
        "$120M",
        approximate_market_size=True,
    )
    assert ordinary.status == "mismatch"
    assert market.status == "match"


@pytest.mark.parametrize(
    ("left", "right", "kwargs"),
    [
        ("$2.1M", "2,100,000 INR", {}),
        ("$2.1M", "2,100,000", {}),
        ("$1M FY2024", "$1M calendar year 2024", {}),
        ("$1M", "$1M FY2024", {}),
        ("$1M", "$1M", {"claim_entity": "Northstar", "finding_entity": "OtherCo"}),
        ("Revenue annual $1M", "Revenue quarterly $1M", {}),
    ],
)
def test_incompatible_currency_period_or_entity_is_not_comparable(
    left, right, kwargs
):
    result = compare_numeric_values(left, right, **kwargs)
    assert result.status == "not_comparable"


@pytest.mark.parametrize(
    ("period", "normalized"),
    [
        ("annual", "annual"),
        ("FY 2025", "fiscal_year:2025"),
        ("calendar year 2025", "calendar_year:2025"),
        ("Q2 2025", "quarter:2025:Q2"),
        ("monthly", "monthly"),
        ("year over year", "year_over_year"),
    ],
)
def test_period_normalization(period, normalized):
    assert normalize_period(period) == normalized


def test_missing_or_unparseable_numbers_are_not_comparable():
    result = compare_numeric_values("market is large", "the market is growing")
    assert result.status == "not_comparable"


def test_unqualified_numbers_are_not_compared_as_if_they_shared_a_unit():
    result = compare_numeric_values("2,100,000", "2,100,000")
    assert result.status == "not_comparable"
    assert "do not identify a currency or a measurable unit" in result.reason
