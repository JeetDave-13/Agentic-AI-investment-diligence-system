import hashlib
import re
import uuid
from datetime import datetime, timezone

from app.schemas.claims import ExtractedClaim
from app.schemas.research import ClaimType, ResearchTaskInput

_CATEGORY_TO_AGENT = {
    "market": "market",
    "market_size": "market",
    "financial": "financial",
    "financials": "financial",
    "traction": "traction",
    "technology": "product",
    "product": "product",
    "competition": "competition",
    "team": "team",
    "business_model": "financial",
}
_METRICS = {
    "market": "market size or growth",
    "financial": "revenue, costs, cash, or funding",
    "traction": "customers, usage, retention, or growth",
    "product": "product, technology, or intellectual property",
    "competition": "competitors, alternatives, or market position",
    "team": "founder or team experience",
}
_VALUE_PATTERN = re.compile(
    r"(?<!\w)(?:[$€£]\s*)?\d[\d,]*(?:\.\d+)?\s*"
    r"(?:%|percent|million|billion|thousand|k|m|b)?",
    re.IGNORECASE,
)
_PERIOD_PATTERN = re.compile(
    r"\b(?:FY\s?\d{2,4}|Q[1-4]\s?\d{4}|(?:in|by|during|over)\s+"
    r"(?:the\s+)?(?:next\s+)?(?:\d+\s+(?:years?|quarters?|months?)|20\d{2})|"
    r"\d{4}\s*(?:-\s*\d{2,4})?|20\d{2})\b",
    re.IGNORECASE,
)
_FORWARD_LOOKING_PATTERN = re.compile(
    r"\b(?:will|expects?|forecast|forecasts|project(?:s|ed)?|plans?\s+to|"
    r"aims?\s+to|target(?:s|ing)?|intend(?:s|ed)?\s+to)\b",
    re.IGNORECASE,
)


def normalize_research_category(category: str) -> str | None:
    """Map stored claim categories to the six specialist groups."""
    return _CATEGORY_TO_AGENT.get(category)


def build_research_task(
    analysis_id: str,
    company_name: str,
    claim: ExtractedClaim,
    *,
    today: datetime | None = None,
) -> ResearchTaskInput:
    agent = normalize_research_category(claim.category)
    claim_type: ClaimType = (
        "forward_looking"
        if _FORWARD_LOOKING_PATTERN.search(claim.claim_text)
        else "factual"
    )
    digest = hashlib.sha256(
        f"{analysis_id}:{claim.claim_id}:{claim.category}:{claim.claim_text}".encode(
            "utf-8"
        )
    ).hexdigest()
    entity = company_name.strip() or "the company described in the pitch deck"
    metric = _METRICS.get(agent) if agent else None
    value_match = _VALUE_PATTERN.search(claim.claim_text)
    period_match = _PERIOD_PATTERN.search(claim.claim_text)
    agent_name = agent or "not_researchable"
    instructions = (
        _SPECIALIST_INSTRUCTIONS[agent]
        if agent
        else (
            f"No supported research specialist exists for claim category "
            f"{claim.category!r}; this claim was stored as not_researchable."
        )
    )
    return ResearchTaskInput(
        task_id=str(uuid.uuid5(uuid.NAMESPACE_URL, digest)),
        claim_id=claim.claim_id,
        claim_text=claim.claim_text,
        category=agent_name,
        agent=agent_name,
        entity=entity,
        metric=metric,
        value=value_match.group(0).strip() if value_match else None,
        time_period=period_match.group(0).strip() if period_match else None,
        source_slide=claim.slide_number,
        source_quote=claim.exact_quote,
        claim_type=claim_type,
        research_instructions=instructions,
        today=(today or datetime.now(timezone.utc)).date().isoformat(),
    )


def research_task_dedupe_key(task: ResearchTaskInput) -> str:
    return hashlib.sha256(
        f"{task.claim_id}:{task.agent}:{task.claim_text}".encode("utf-8")
    ).hexdigest()


_SPECIALIST_INSTRUCTIONS = {
    "market": (
        "Investigate the addressable market, market size, growth, adoption, and "
        "business-model assumptions. Prefer dated, independent sources and report "
        "the geography, segment, methodology, and denominator behind market figures."
    ),
    "financial": (
        "Investigate revenue, expenses, funding, cash, and financial performance. "
        "Prefer regulatory filings and clearly distinguish audited or filed data "
        "from company-reported statements and estimates."
    ),
    "traction": (
        "Investigate customers, users, deployments, retention, partnerships, and "
        "growth. Seek dated and independently corroborated evidence; distinguish "
        "paid customers from pilots, sign-ups, and announced partnerships."
    ),
    "product": (
        "Investigate product capabilities, technical claims, intellectual property, "
        "and regulatory status. Prefer technical documentation, patents, and "
        "independent evaluations over marketing language."
    ),
    "competition": (
        "Investigate named competitors, substitutes, pricing, and market position. "
        "Compare like-for-like products and dated evidence; do not treat a company's "
        "own competitive claims as independent confirmation."
    ),
    "team": (
        "Investigate founders' and executives' identities, roles, and relevant "
        "professional histories. Prefer primary biographies and independently "
        "verifiable records; distinguish verified employment from self-reported claims."
    ),
}
