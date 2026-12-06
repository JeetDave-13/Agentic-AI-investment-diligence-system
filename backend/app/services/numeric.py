import re
from decimal import Decimal, InvalidOperation

from app.core.config import get_settings
from app.schemas.verification import NumericComparison, NumericValue

_VALUE_PATTERN = re.compile(
    r"(?<![\w.])"
    r"(?P<prefix>US\$|USD|INR|Rs\.?|₹|EUR|€|GBP|£|\$)?\s*"
    r"(?P<number>[+-]?\d[\d,]*(?:\.\d+)?)\s*"
    r"(?P<magnitude>trillions?|billions?|millions?|thousands?|"
    r"crores?|lakhs?|cr|lakh|mn|bn|k|m|b)?\s*"
    r"(?P<percent>%|percent)?\s*"
    r"(?P<suffix_currency>US\$|USD|INR|Rs\.?|₹|EUR|€|GBP|£|\$)?\s*"
    r"(?P<unit>users?|customers?|clinics?|employees?|companies|companies'?)?",
    re.IGNORECASE,
)
_PERIOD_PATTERNS = (
    (re.compile(r"\bQ([1-4])\s*[- ]?\s*(20\d{2})\b", re.IGNORECASE), "quarter"),
    (re.compile(r"\bFY\s?(\d{2,4})\b", re.IGNORECASE), "fiscal_year"),
    (
        re.compile(r"\bcalendar\s+year\s+(20\d{2})\b", re.IGNORECASE),
        "calendar_year",
    ),
    (
        re.compile(r"\b(?:from\s+)?(20\d{2})\s*(?:to|-|through)\s*(20\d{2})\b", re.IGNORECASE),
        "year_range",
    ),
)
_ANNUAL_PATTERN = re.compile(
    r"\b(?:annual(?:ly)?|per\s+year|each\s+year|yearly|per\s+annum)\b",
    re.IGNORECASE,
)
_QUARTERLY_PATTERN = re.compile(r"\b(?:quarterly|per\s+quarter)\b", re.IGNORECASE)
_MONTHLY_PATTERN = re.compile(r"\b(?:monthly|per\s+month)\b", re.IGNORECASE)
_YOY_PATTERN = re.compile(r"\b(?:YoY|year[- ]over[- ]year)\b", re.IGNORECASE)
_YEAR_PATTERN = re.compile(r"\b(20\d{2})\b")

_CURRENCIES = {
    "us$": "USD",
    "usd": "USD",
    "$": "USD",
    "inr": "INR",
    "rs": "INR",
    "rs.": "INR",
    "₹": "INR",
    "eur": "EUR",
    "€": "EUR",
    "gbp": "GBP",
    "£": "GBP",
}
_MAGNITUDES = {
    "k": Decimal("1000"),
    "thousand": Decimal("1000"),
    "thousands": Decimal("1000"),
    "m": Decimal("1000000"),
    "mn": Decimal("1000000"),
    "million": Decimal("1000000"),
    "millions": Decimal("1000000"),
    "b": Decimal("1000000000"),
    "bn": Decimal("1000000000"),
    "billion": Decimal("1000000000"),
    "billions": Decimal("1000000000"),
    "trillion": Decimal("1000000000000"),
    "trillions": Decimal("1000000000000"),
    "lakh": Decimal("100000"),
    "lakhs": Decimal("100000"),
    "crore": Decimal("10000000"),
    "crores": Decimal("10000000"),
    "cr": Decimal("10000000"),
}
_KNOWN_UNITS = {
    "user": "users",
    "users": "users",
    "customer": "customers",
    "customers": "customers",
    "clinic": "clinics",
    "clinics": "clinics",
    "employee": "employees",
    "employees": "employees",
    "companies": "companies",
    "companies'": "companies",
}


def normalize_period(value: str | None) -> str | None:
    if not value:
        return None
    text = " ".join(value.strip().split())
    for pattern, kind in _PERIOD_PATTERNS:
        match = pattern.search(text)
        if match:
            if kind == "quarter":
                return f"quarter:{match.group(2)}:Q{match.group(1)}"
            if kind == "year_range":
                return f"range:{match.group(1)}-{match.group(2)}"
            return f"{kind}:{match.group(1)}"
    if _YOY_PATTERN.search(text):
        return "year_over_year"
    if _ANNUAL_PATTERN.search(text):
        return "annual"
    if _QUARTERLY_PATTERN.search(text):
        return "quarterly"
    if _MONTHLY_PATTERN.search(text):
        return "monthly"
    year = _YEAR_PATTERN.search(text)
    if year:
        return f"calendar_year:{year.group(1)}"
    return None


def parse_numeric_value(text: str) -> NumericValue | None:
    """Parse the first measurable value while preserving its source token."""
    for match in _VALUE_PATTERN.finditer(text):
        token = match.group(0).strip()
        number_text = match.group("number")
        try:
            value = Decimal(number_text.replace(",", ""))
        except InvalidOperation:
            continue

        prefix = (match.group("prefix") or "").casefold()
        suffix_currency = (match.group("suffix_currency") or "").casefold()
        currency_token = prefix or suffix_currency
        currency = _CURRENCIES.get(currency_token)
        magnitude_token = (match.group("magnitude") or "").casefold()
        magnitude = _MAGNITUDES.get(magnitude_token, Decimal(1))
        value *= magnitude

        percent = match.group("percent")
        unit_token = (match.group("unit") or "").casefold()
        if percent:
            unit = "percent"
        elif unit_token:
            unit = _KNOWN_UNITS[unit_token]
        elif currency or magnitude_token:
            unit = "amount"
        else:
            unit = None

        if (
            currency is None
            and magnitude_token == ""
            and percent is None
            and unit is None
            and value == value.to_integral_value()
            and Decimal("1900") <= value <= Decimal("2099")
        ):
            continue

        return NumericValue(
            original_text=token,
            value=value,
            currency=currency,
            unit=unit,
            period=normalize_period(text),
        )
    return None


def _normalized_entity(entity: str | None) -> str | None:
    if not entity:
        return None
    return " ".join(re.findall(r"[a-z0-9]+", entity.casefold()))


def compare_numeric_values(
    claimed_text: str,
    found_text: str,
    *,
    claim_entity: str | None = None,
    finding_entity: str | None = None,
    claim_period: str | None = None,
    finding_period: str | None = None,
    tolerance: Decimal | None = None,
    approximate_market_size: bool = False,
) -> NumericComparison:
    config = get_settings().verification
    claimed = parse_numeric_value(claimed_text)
    found = parse_numeric_value(found_text)
    if claimed is None or found is None:
        return NumericComparison(
            status="not_comparable",
            reason="A measurable value could not be parsed from both texts.",
            claimed=claimed,
            found=found,
        )

    left_entity = _normalized_entity(claim_entity)
    right_entity = _normalized_entity(finding_entity)
    if left_entity and right_entity and left_entity != right_entity:
        return NumericComparison(
            status="not_comparable",
            reason="The claimed value and found value refer to different entities.",
            claimed=claimed,
            found=found,
        )

    left_period = normalize_period(claim_period) or claimed.period
    right_period = normalize_period(finding_period) or found.period
    if left_period != right_period and (left_period or right_period):
        return NumericComparison(
            status="not_comparable",
            reason="The claim and finding use different or unspecified periods.",
            claimed=claimed,
            found=found,
        )

    if claimed.currency != found.currency:
        return NumericComparison(
            status="not_comparable",
            reason="Currencies differ or one value has no identified currency; no conversion was applied.",
            claimed=claimed,
            found=found,
        )
    if claimed.unit != found.unit:
        return NumericComparison(
            status="not_comparable",
            reason="The values use incompatible units.",
            claimed=claimed,
            found=found,
        )
    if claimed.currency is None and claimed.unit in {None, "amount"}:
        return NumericComparison(
            status="not_comparable",
            reason="The values do not identify a currency or a measurable unit.",
            claimed=claimed,
            found=found,
        )

    threshold = tolerance
    if threshold is None:
        threshold = (
            config.approximate_market_tolerance
            if approximate_market_size
            else config.numeric_tolerance
        )
    difference = abs(claimed.value - found.value)
    allowed_difference = abs(claimed.value) * threshold
    if claimed.value == 0:
        matches = found.value == 0
    else:
        matches = difference <= allowed_difference

    if matches:
        return NumericComparison(
            status="match",
            reason=(
                f"The values differ by {difference}, within the configured "
                f"{threshold * 100}% tolerance."
            ),
            claimed=claimed,
            found=found,
        )
    return NumericComparison(
        status="mismatch",
        reason=(
            f"The values differ by {difference}, exceeding the configured "
            f"{threshold * 100}% tolerance."
        ),
        claimed=claimed,
        found=found,
    )
