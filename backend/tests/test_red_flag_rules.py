import pytest

from app.database.models import (
    ClaimRecord,
    ResearchFindingRecord,
    ResearchSourceRecord,
    ResearchTaskRecord,
    VerificationResultRecord,
)
from app.services.red_flag_rules import (
    assessment_for_rule,
    build_rule_finding,
    evaluate_claim_rules,
    load_red_flag_registry,
)


def _claim(claim_id, text, category):
    return ClaimRecord(
        analysis_id="analysis-1",
        claim_id=claim_id,
        claim_text=text,
        exact_quote=text,
        category=category,
        slide_number=1,
    )


def _finding(claim_id, finding_id, source_id="source-1"):
    return ResearchFindingRecord(
        finding_id=finding_id,
        analysis_id="analysis-1",
        claim_id=claim_id,
        source_id=source_id,
        source_url="https://filings.example.com/report",
        evidence_text="Northstar's audited filing reported revenue of $5 million for FY2025.",
    )


def _source(source_id="source-1", content="Audited filing; methodology and assumptions disclosed."):
    return ResearchSourceRecord(
        id=source_id,
        url="https://filings.example.com/report",
        content=content,
    )


def _supported_result(claim_id, finding_id):
    return VerificationResultRecord(
        id=f"verification-{claim_id}",
        analysis_id="analysis-1",
        claim_id=claim_id,
        status="supported",
        confidence=0.9,
        rationale="Stored source supports the claim.",
        evidence_ids=[finding_id],
    )


def _evaluate(
    claims,
    *,
    tasks=None,
    findings=None,
    sources=None,
    verification=None,
):
    findings = findings or []
    return evaluate_claim_rules(
        claims,
        tasks or {},
        {
            claim.claim_id: [
                finding for finding in findings if finding.claim_id == claim.claim_id
            ]
            for claim in claims
        },
        {
            finding.finding_id: _source(finding.source_id)
            for finding in findings
        }
        | (sources or {}),
        verification or {},
    )


@pytest.mark.parametrize(
    ("rule_id", "claim_text", "category", "task"),
    [
        (
            "unsourced_market_size",
            "Our TAM is $50 billion in FY2025.",
            "market",
            None,
        ),
        (
            "no_competition",
            "We have no competitors.",
            "competition",
            None,
        ),
        (
            "unsupported_proprietary_ai",
            "Our proprietary AI model predicts demand.",
            "technology",
            None,
        ),
        (
            "vague_superlative",
            "We are the world's best platform.",
            "market",
            None,
        ),
        (
            "metric_without_reporting_period",
            "Revenue reached $5 million.",
            "financial",
            None,
        ),
        (
            "unverified_founder_credentials",
            "Our founder Jane Doe graduated from Stanford.",
            "team",
            None,
        ),
        (
            "unsupported_customer_traction",
            "We serve 300 paying customers.",
            "traction",
            None,
        ),
        (
            "projection_without_assumptions",
            "Revenue will reach $10 million by 2030.",
            "financial",
            ResearchTaskRecord(claim_type="forward_looking"),
        ),
        (
            "market_number_without_methodology",
            "The addressable market is $50 billion in FY2025.",
            "market_size",
            None,
        ),
        (
            "unsupported_technology_differentiation",
            "Our unique neural platform outperforms alternatives.",
            "technology",
            None,
        ),
        (
            "important_claim_insufficient_evidence",
            "Revenue reached $5 million in FY2025.",
            "financial",
            None,
        ),
    ],
)
def test_registry_claim_rule_fires(rule_id, claim_text, category, task):
    claim = _claim("claim-1", claim_text, category)
    tasks = {"claim-1": task} if task is not None else {}
    matches = _evaluate([claim], tasks=tasks)
    assert rule_id in {match.rule.id for match in matches}
    rule = next(match.rule for match in matches if match.rule.id == rule_id)
    assert rule.severity in {"low", "medium", "high", "critical"}
    assert rule.explanation
    assert claim.slide_number == 1
    assert claim.exact_quote == claim_text
    assert assessment_for_rule(rule_id) in {
        "confirmed_inconsistency",
        "possible_inconsistency",
        "coverage_warning",
    }
    match = next(match for match in matches if match.rule.id == rule_id)
    finding = build_rule_finding(
        match,
        assessment_status=assessment_for_rule(rule_id),
    )
    assert finding.is_red_flag
    assert finding.slide_numbers == [1]
    assert finding.quoted_text == [claim_text]
    assert finding.related_claim_ids == ["claim-1"]
    assert finding.evidence_ids == finding.supporting_finding_ids


def test_repeated_reliance_rule_fires_for_three_claims_sharing_one_source():
    claims = [
        _claim(f"claim-{index}", f"Northstar claim {index}.", "competition")
        for index in range(1, 4)
    ]
    findings = [
        _finding(claim.claim_id, f"finding-{claim.claim_id}")
        for claim in claims
    ]
    matches = _evaluate(claims, findings=findings)
    repeated = [
        match for match in matches
        if match.rule.id == "repeated_reliance_on_one_source"
    ]
    assert len(repeated) == 1
    assert len(repeated[0].claims) == 3
    assert len(repeated[0].evidence) == 3
    built = build_rule_finding(
        repeated[0],
        assessment_status=assessment_for_rule(
            "repeated_reliance_on_one_source"
        ),
    )
    assert built.related_claim_ids == ["claim-1", "claim-2", "claim-3"]
    assert len(built.evidence_ids) == 3


def test_all_claim_rules_do_not_fire_on_clean_supported_fixture():
    claim = _claim(
        "claim-clean",
        "Northstar reported revenue of $5 million for FY2025.",
        "financial",
    )
    finding = _finding("claim-clean", "finding-clean")
    task = ResearchTaskRecord(
        claim_id="claim-clean",
        metric="revenue",
        time_period="FY2025",
        claim_type="factual",
    )
    matches = _evaluate(
        [claim],
        tasks={"claim-clean": task},
        findings=[finding],
        verification={"claim-clean": _supported_result("claim-clean", "finding-clean")},
    )
    assert matches == []


def test_unrelated_source_content_does_not_satisfy_market_methodology():
    claim = _claim(
        "claim-market",
        "Our TAM is $50 billion in FY2025.",
        "market",
    )
    finding = _finding(
        "claim-market",
        "finding-market",
    )
    unrelated_full_source = _source(
        content="This report explains its methodology for a different market."
    )
    matches = _evaluate(
        [claim],
        findings=[finding],
        sources={"finding-market": unrelated_full_source},
        verification={
            "claim-market": _supported_result("claim-market", "finding-market")
        },
    )
    assert "market_number_without_methodology" in {
        match.rule.id for match in matches
    }


def test_registry_contains_requested_rules_and_unique_ids():
    registry = load_red_flag_registry()
    rule_ids = [rule.id for rule in registry.rules]
    required = {
        "unsourced_market_size",
        "no_competition",
        "unsupported_proprietary_ai",
        "vague_superlative",
        "metric_without_reporting_period",
        "unverified_founder_credentials",
        "unsupported_customer_traction",
        "projection_without_assumptions",
        "market_number_without_methodology",
        "unsupported_technology_differentiation",
        "contradictory_traction_figures",
        "important_claim_insufficient_evidence",
        "repeated_reliance_on_one_source",
    }
    assert required <= set(rule_ids)
    assert len(rule_ids) == len(set(rule_ids))
