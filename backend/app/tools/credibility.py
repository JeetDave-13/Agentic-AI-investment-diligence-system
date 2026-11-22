from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Literal, cast

import yaml

from app.schemas.research import SourceType

Credibility = Literal["high", "medium", "low", "unrated"]
_TIERS = ("unrated", "low", "medium", "high")


def _load_rules() -> dict:
    path = Path(__file__).with_name("credibility_rules.yaml")
    with path.open(encoding="utf-8") as source:
        rules = yaml.safe_load(source)
    if not isinstance(rules, dict) or not isinstance(rules.get("source_types"), dict):
        raise ValueError("Credibility rules are missing a source_types mapping.")
    return rules


_RULES = _load_rules()


def assess_credibility(
    source_type: SourceType,
    publication_date: str | None,
    *,
    primary_for_claim: bool,
    claim_category: str,
    now: datetime | None = None,
) -> tuple[Credibility, str]:
    rule = _RULES["source_types"].get(source_type)
    if not isinstance(rule, dict):
        return "unrated", "No credibility rule is configured for this source type."

    rating: Credibility = rule["rating"]
    reasons = [str(rule["reason"])]
    if source_type == "company_website":
        if primary_for_claim and claim_category not in {"market", "market_size"}:
            rating = "medium"
            reasons.append("The company is a primary source for its own claims.")
        else:
            rating = "low"
            reasons.append("Company marketing is not independent market evidence.")
    elif source_type in {"regulatory_filing", "government", "patent_database"}:
        if primary_for_claim:
            rating = "high"
            reasons.append("The source is primary for this claim.")
        else:
            rating = "medium"
            reasons.append("The source is authoritative but not primary for this claim.")

    recency_limit = _RULES.get("recency_years", {}).get(source_type)
    published = _parse_publication_date(publication_date)
    if recency_limit and published:
        current = now or datetime.now(timezone.utc)
        age_years = (current - published).days / 365.25
        if age_years > float(recency_limit):
            rating = _lower_tier(rating)
            reasons.append(f"The source is older than the {recency_limit}-year recency window.")

    return rating, " ".join(reasons)


def _parse_publication_date(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        try:
            parsed = parsedate_to_datetime(value)
        except (ValueError, TypeError, IndexError):
            try:
                parsed = datetime(int(value[:4]), 1, 1, tzinfo=timezone.utc)
            except (ValueError, TypeError):
                return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _lower_tier(rating: Credibility) -> Credibility:
    return cast(Credibility, _TIERS[max(0, _TIERS.index(rating) - 1)])
