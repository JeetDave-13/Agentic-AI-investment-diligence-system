import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field

from app.database.models import (
    ClaimRecord,
    ResearchFindingRecord,
    ResearchSourceRecord,
    ResearchTaskRecord,
    VerificationResultRecord,
)
from app.schemas.consistency import (
    ConsistencyAssessment,
    ConsistencyEvidenceReference,
    ConsistencyFinding,
)


class RedFlagRuleConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    enabled: bool = True
    severity: Literal["low", "medium", "high", "critical"]
    title: str
    explanation: str
    why_it_matters: str
    human_action: str
    categories: list[str] = Field(default_factory=list)
    minimum_claim_count: int = Field(default=1, ge=1)


class RedFlagRegistry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int = Field(ge=1)
    rules: list[RedFlagRuleConfig] = Field(min_length=1)


@dataclass(frozen=True)
class RedFlagMatch:
    rule: RedFlagRuleConfig
    claims: tuple[ClaimRecord, ...]
    evidence: tuple[ResearchFindingRecord, ...]
    verification_results: tuple[VerificationResultRecord, ...]


_NO_COMPETITION = re.compile(
    r"\b(?:no|zero|without)\s+(?:direct\s+|known\s+)?competitors?\b|"
    r"\bno\s+competition\b",
    re.IGNORECASE,
)
_PROPRIETARY_AI = re.compile(
    r"\bproprietary\b.{0,50}\b(?:ai|artificial intelligence|model|algorithm)\b|"
    r"\b(?:ai|artificial intelligence|model|algorithm)\b.{0,50}\bproprietary\b",
    re.IGNORECASE,
)
_SUPERLATIVE = re.compile(
    r"\b(?:best|world[- ]class|unmatched|unparalleled|revolutionary|"
    r"game[- ]changing|industry[- ]leading|market leader|number one|"
    r"most advanced|unique|first[- ]of[- ]its[- ]kind)\b",
    re.IGNORECASE,
)
_FOUNDER_CREDENTIAL = re.compile(
    r"\b(?:founder|co-founder|CEO|CTO)\b.{0,100}\b(?:PhD|doctorate|"
    r"graduat(?:e|ed) from|alumn(?:us|a|i)|former|ex-|previously|"
    r"acquired|exit|award|patent|certified)\b|"
    r"\b(?:PhD|doctorate|graduat(?:e|ed) from|alumn(?:us|a|i)|"
    r"former|ex-|previously|acquired|exit|award|patent|certified)\b.{0,100}"
    r"\b(?:founder|co-founder|CEO|CTO)\b",
    re.IGNORECASE,
)
_CUSTOMER_TRACTION = re.compile(
    r"\b(?:customers?|clients?|users?|subscribers?|clinics?|deployments?|"
    r"active accounts?|paying accounts?|transactions?)\b",
    re.IGNORECASE,
)
_PROJECTION = re.compile(
    r"\b(?:project(?:ed|s|ion)?|forecast(?:ed|s)?|will reach|"
    r"expected to|target(?:s|ed)?|by 20\d{2}|grow(?:th)? to)\b",
    re.IGNORECASE,
)
_ASSUMPTIONS = re.compile(
    r"\b(?:assumptions?|scenario|sensitivity|pricing|conversion|"
    r"retention|churn|growth rate|cost structure|unit economics|"
    r"bottom[- ]up|top[- ]down|calculation)\b",
    re.IGNORECASE,
)
_MARKET_SIZE = re.compile(
    r"\b(?:TAM|SAM|SOM|market size|addressable market|market opportunity)\b",
    re.IGNORECASE,
)
_MARKET_METHOD = re.compile(
    r"\b(?:methodology|method|bottom[- ]up|top[- ]down|"
    r"survey|sample size|calculated|calculation|data source|"
    r"assumption|assumptions)\b",
    re.IGNORECASE,
)
_TECH_DIFFERENTIATION = re.compile(
    r"\b(?:proprietary|unique|first|only|differentiated|"
    r"patent(?:ed)?|novel|breakthrough|superior)\b",
    re.IGNORECASE,
)
_METRIC_CATEGORIES = {
    "financial",
    "financials",
    "traction",
    "market",
    "market_size",
}
_IMPORTANT_CATEGORIES = {
    "financial",
    "financials",
    "traction",
    "market",
    "market_size",
    "technology",
    "team",
}


@lru_cache(maxsize=1)
def load_red_flag_registry() -> RedFlagRegistry:
    path = Path(__file__).parents[1] / "tools" / "red_flags.yaml"
    with path.open(encoding="utf-8") as file:
        registry = RedFlagRegistry.model_validate(yaml.safe_load(file))
    ids = [rule.id for rule in registry.rules]
    if len(ids) != len(set(ids)):
        raise ValueError("Red-flag rule identifiers must be unique.")
    return registry


def red_flag_rule(rule_id: str) -> RedFlagRuleConfig:
    for rule in load_red_flag_registry().rules:
        if rule.id == rule_id:
            return rule
    raise KeyError(f"Unknown red-flag rule: {rule_id}")


def evaluate_claim_rules(
    claims: list[ClaimRecord],
    tasks: dict[str, ResearchTaskRecord],
    findings_by_claim: dict[str, list[ResearchFindingRecord]],
    sources_by_finding: dict[str, ResearchSourceRecord],
    verification_by_claim: dict[str, VerificationResultRecord],
) -> list[RedFlagMatch]:
    matches: list[RedFlagMatch | None] = []
    evidence_by_source: dict[str, dict[str, ResearchFindingRecord]] = {}
    source_claims: dict[str, set[str]] = {}
    for claim in claims:
        for finding in findings_by_claim.get(claim.claim_id, []):
            evidence_by_source.setdefault(finding.source_id, {})[
                finding.claim_id
            ] = finding
            source_claims.setdefault(finding.source_id, set()).add(finding.claim_id)

    for claim in claims:
        text = f"{claim.claim_text}\n{claim.context or ''}"
        category = claim.category.casefold()
        evidence = findings_by_claim.get(claim.claim_id, [])
        result = verification_by_claim.get(claim.claim_id)
        task = tasks.get(claim.claim_id)
        finding_text = "\n".join(
            item.evidence_text
            for item in evidence
            if item.finding_id in sources_by_finding
        )
        all_text = f"{text}\n{finding_text}"
        evidence_ids = set(result.evidence_ids) if result is not None else set()
        cited_evidence = [
            item for item in evidence if item.finding_id in evidence_ids
        ]
        supported = (
            result is not None
            and result.status == "supported"
            and bool(cited_evidence)
        )

        if (
            category in {"market", "market_size"}
            and _MARKET_SIZE.search(text)
            and not cited_evidence
        ):
            matches.append(_match("unsourced_market_size", [claim], evidence, [result]))
        if _NO_COMPETITION.search(text):
            matches.append(_match("no_competition", [claim], evidence, [result]))
        if _PROPRIETARY_AI.search(text) and not supported:
            matches.append(
                _match("unsupported_proprietary_ai", [claim], evidence, [result])
            )
        if _SUPERLATIVE.search(text):
            matches.append(_match("vague_superlative", [claim], evidence, [result]))

        numeric_metric = _contains_number(text) and category in _METRIC_CATEGORIES
        has_period = bool(
            (task is not None and task.time_period)
            or re.search(
                r"\b(?:FY\s?20\d{2}|Q[1-4]\s*20\d{2}|20\d{2}|"
                r"annual(?:ly)?|quarterly|monthly|year[- ]over[- ]year)\b",
                text,
                re.IGNORECASE,
            )
        )
        if numeric_metric and not has_period:
            matches.append(
                _match("metric_without_reporting_period", [claim], evidence, [result])
            )

        if category == "team" and _FOUNDER_CREDENTIAL.search(text) and not supported:
            matches.append(
                _match("unverified_founder_credentials", [claim], evidence, [result])
            )
        if (
            category == "traction"
            and _CUSTOMER_TRACTION.search(text)
            and _contains_number(text)
            and not supported
        ):
            matches.append(
                _match("unsupported_customer_traction", [claim], evidence, [result])
            )

        assumptions_disclosed = bool(_ASSUMPTIONS.search(all_text))
        if (
            (_PROJECTION.search(text) or (task and task.claim_type == "forward_looking"))
            and _contains_number(text)
            and not assumptions_disclosed
        ):
            matches.append(
                _match("projection_without_assumptions", [claim], evidence, [result])
            )
        if (
            category in {"market", "market_size"}
            and _MARKET_SIZE.search(text)
            and _contains_number(text)
            and not _MARKET_METHOD.search(all_text)
        ):
            matches.append(
                _match("market_number_without_methodology", [claim], evidence, [result])
            )
        if (
            category in {"technology", "product"}
            and _TECH_DIFFERENTIATION.search(text)
            and not supported
        ):
            matches.append(
                _match(
                    "unsupported_technology_differentiation",
                    [claim],
                    evidence,
                    [result],
                )
            )
        if (
            category in _IMPORTANT_CATEGORIES
            and (
                result is None
                or result.status == "unverifiable"
                or not cited_evidence
            )
        ):
            matches.append(
                _match(
                    "important_claim_insufficient_evidence",
                    [claim],
                    evidence,
                    [result],
                )
            )

    source_threshold = red_flag_rule("repeated_reliance_on_one_source").minimum_claim_count
    claim_by_id = {claim.claim_id: claim for claim in claims}
    for source_id, claim_ids in source_claims.items():
        if len(claim_ids) < source_threshold:
            continue
        evidence = list(evidence_by_source[source_id].values())
        matches.append(
            _match(
                "repeated_reliance_on_one_source",
                [claim_by_id[claim_id] for claim_id in sorted(claim_ids)],
                evidence,
                [verification_by_claim.get(claim_id) for claim_id in claim_ids],
            )
        )
    return [match for match in matches if match is not None]


def build_rule_finding(
    match: RedFlagMatch,
    *,
    assessment_status: ConsistencyAssessment,
) -> ConsistencyFinding:
    rule = match.rule
    claims = match.claims
    evidence = match.evidence
    references = [
        ConsistencyEvidenceReference(
            kind="pitch_deck_claim",
            claim_id=claim.claim_id,
            excerpt=claim.exact_quote,
            slide_number=claim.slide_number,
        )
        for claim in claims
    ]
    for finding in evidence:
        references.append(
            ConsistencyEvidenceReference(
                kind="research_finding",
                claim_id=finding.claim_id,
                finding_id=finding.finding_id,
                source_id=finding.source_id,
                source_url=finding.source_url,
                excerpt=finding.evidence_text,
            )
        )
    claim_ids = sorted({claim.claim_id for claim in claims})
    verification_ids = sorted(
        {
            result.id
            for result in match.verification_results
            if result is not None
        }
    )
    evidence_ids = sorted({finding.finding_id for finding in evidence})
    finding_id = _stable_id(rule.id, claim_ids, evidence_ids)
    return ConsistencyFinding(
        finding_id=finding_id,
        rule_id=rule.id,
        is_red_flag=True,
        kind="inconsistency" if assessment_status != "coverage_warning" else "coverage_warning",
        assessment_status=assessment_status,
        category=_rule_category(rule.id),
        severity=rule.severity,
        title=rule.title,
        description=rule.explanation,
        related_claim_ids=claim_ids,
        related_verification_result_ids=verification_ids,
        supporting_finding_ids=evidence_ids,
        evidence_ids=evidence_ids,
        slide_numbers=sorted(
            {claim.slide_number for claim in claims if claim.slide_number is not None}
        ),
        quoted_text=sorted({claim.exact_quote for claim in claims}),
        evidence_references=references,
        why_it_matters=rule.why_it_matters,
        confidence=0.8 if assessment_status != "coverage_warning" else 0.9,
        recommended_human_review_action=rule.human_action,
    )


def _match(
    rule_id: str,
    claims: list[ClaimRecord],
    findings: list[ResearchFindingRecord],
    results: list[VerificationResultRecord | None],
) -> RedFlagMatch | None:
    rule = red_flag_rule(rule_id)
    if not rule.enabled:
        return None
    return RedFlagMatch(
        rule=rule,
        claims=tuple(claims),
        evidence=tuple(findings),
        verification_results=tuple(
            result for result in results if result is not None
        ),
    )


def _contains_number(text: str) -> bool:
    return bool(re.search(r"(?<!\w)\d[\d,.]*(?:\s*(?:%|percent|million|billion|bn|mn|k))?", text, re.I))


def _stable_id(rule_id: str, claim_ids: list[str], evidence_ids: list[str]) -> str:
    import hashlib
    import json

    payload = json.dumps(
        [rule_id, claim_ids, evidence_ids],
        ensure_ascii=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _rule_category(rule_id: str) -> str:
    if rule_id in {
        "unsourced_market_size",
        "market_number_without_methodology",
    }:
        return "market_size_inconsistency"
    if rule_id == "contradictory_traction_figures":
        return "traction_inconsistency"
    if rule_id in {
        "important_claim_insufficient_evidence",
        "unsupported_customer_traction",
        "unsupported_proprietary_ai",
        "unsupported_technology_differentiation",
        "unverified_founder_credentials",
        "projection_without_assumptions",
        "metric_without_reporting_period",
    }:
        return "unsupported_material_claim"
    if rule_id in {
        "vague_superlative",
        "no_competition",
        "stored_research_conflict",
        "contradictory_financial_figures",
        "contradictory_market_size_figures",
        "inconsistent_milestone_dates",
    }:
        return "conflicting_evidence"
    return "research_coverage_limitation"


_COVERAGE_RULES = {
    "unsourced_market_size",
    "unsupported_proprietary_ai",
    "metric_without_reporting_period",
    "unverified_founder_credentials",
    "unsupported_customer_traction",
    "projection_without_assumptions",
    "market_number_without_methodology",
    "unsupported_technology_differentiation",
    "important_claim_insufficient_evidence",
}


def assessment_for_rule(rule_id: str) -> ConsistencyAssessment:
    if rule_id in {
        "contradictory_financial_figures",
        "contradictory_traction_figures",
        "contradictory_market_size_figures",
        "inconsistent_milestone_dates",
    }:
        return "confirmed_inconsistency"
    if rule_id in _COVERAGE_RULES:
        return "coverage_warning"
    return "possible_inconsistency"
