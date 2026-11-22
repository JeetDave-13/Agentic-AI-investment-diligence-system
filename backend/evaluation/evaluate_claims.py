"""Evaluate extracted claims against the authored synthetic-deck labels.

Claim matching requires an exact slide-number match and uses case-folded
alphanumeric token multisets and token F1 for claim text, with a default 0.72
threshold and one-to-one maximum-cardinality matching. It ignores punctuation,
token order and semantics, so paraphrases may be missed and unrelated claims
with overlapping words may be paired. Category and quote scores are computed
only over matched claim pairs; exact quote preservation is a strict string
comparison against the authored quote.
Mocked mode validates deterministic fixture responses through ClaimsAnalystAgent.
It is a pipeline/evaluator check, not a measure of real model quality.
"""

import argparse
import asyncio
import json
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any

from pydantic import BaseModel

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.agents.claims_analyst import ClaimsAnalystAgent
from app.schemas.claims import ClaimsExtractionResult
from app.services.deck_parser import parse_deck

DECK_DIR = BACKEND_DIR / "dataset" / "synthetic_decks"
GROUND_TRUTH_DIR = BACKEND_DIR / "dataset" / "ground_truth"
MOCK_FIXTURE_DIR = BACKEND_DIR / "tests" / "fixtures" / "mock_claims"
DEFAULT_REPORT_PATH = (
    BACKEND_DIR / "evaluation" / "reports" / "synthetic_claims_evaluation.json"
)
DEFAULT_MATCH_THRESHOLD = 0.72


class FixtureModelRouter:
    def __init__(self, response: str) -> None:
        self.response = response

    async def complete_json(
        self,
        system: str,
        prompt: str,
        Schema: type[BaseModel],
    ) -> BaseModel:
        payload = json.loads(self.response)
        if "claims" not in payload:
            raise ValueError("Fixture response has no claims")
        return Schema.model_validate({"claims": payload["claims"]})


def _tokens(text: str) -> Counter[str]:
    return Counter(re.findall(r"[a-z0-9]+", text.casefold()))


def claim_similarity(left: str, right: str) -> float:
    """Return multiset token F1 for two claim strings."""
    left_tokens = _tokens(left)
    right_tokens = _tokens(right)
    if not left_tokens or not right_tokens:
        return 0.0
    overlap = sum((left_tokens & right_tokens).values())
    return 2 * overlap / (sum(left_tokens.values()) + sum(right_tokens.values()))


def match_claims(
    expected: list[dict[str, Any]],
    predicted: list[dict[str, Any]],
    threshold: float = DEFAULT_MATCH_THRESHOLD,
) -> list[tuple[int, int, float]]:
    """Match claims one-to-one, maximizing match count above the threshold."""
    candidate_scores = {
        expected_index: sorted(
            (
                (predicted_index, claim_similarity(
                    expected_claim["claim_text"],
                    predicted_claim["claim_text"],
                ))
                for predicted_index, predicted_claim in enumerate(predicted)
                if (
                    "slide_number" not in expected_claim
                    or "slide_number" not in predicted_claim
                    or expected_claim["slide_number"]
                    == predicted_claim["slide_number"]
                )
            ),
            key=lambda item: (-item[1], item[0]),
        )
        for expected_index, expected_claim in enumerate(expected)
    }

    prediction_owner: dict[int, int] = {}

    def assign(expected_index: int, visited: set[int]) -> bool:
        for predicted_index, score in candidate_scores[expected_index]:
            if score < threshold or predicted_index in visited:
                continue
            visited.add(predicted_index)
            owner = prediction_owner.get(predicted_index)
            if owner is None or assign(owner, visited):
                prediction_owner[predicted_index] = expected_index
                return True
        return False

    expected_order = sorted(
        range(len(expected)),
        key=lambda index: (
            sum(score >= threshold for _, score in candidate_scores[index]),
            -max(
                (score for _, score in candidate_scores[index]),
                default=0.0,
            ),
            index,
        ),
    )
    for expected_index in expected_order:
        assign(expected_index, set())

    matches = [
        (
            expected_index,
            predicted_index,
            claim_similarity(
                expected[expected_index]["claim_text"],
                predicted[predicted_index]["claim_text"],
            ),
        )
        for predicted_index, expected_index in prediction_owner.items()
    ]
    return sorted(matches)


def _ratio(numerator: int, denominator: int) -> float:
    return numerator / denominator if denominator else 0.0


def score_claims(
    expected: list[dict[str, Any]],
    predicted: list[dict[str, Any]],
    threshold: float = DEFAULT_MATCH_THRESHOLD,
) -> dict[str, Any]:
    matches = match_claims(expected, predicted, threshold)
    true_positives = len(matches)
    precision = _ratio(true_positives, len(predicted))
    recall = _ratio(true_positives, len(expected))
    f1 = (
        2 * precision * recall / (precision + recall)
        if precision + recall
        else 0.0
    )
    category_correct = sum(
        expected[expected_index]["category"]
        == predicted[predicted_index]["category"]
        for expected_index, predicted_index, _ in matches
    )
    slide_correct = sum(
        expected[expected_index]["slide_number"]
        == predicted[predicted_index]["slide_number"]
        for expected_index, predicted_index, _ in matches
    )
    quote_correct = sum(
        expected[expected_index]["exact_quote"]
        == predicted[predicted_index]["exact_quote"]
        for expected_index, predicted_index, _ in matches
    )

    matched_expected = {expected_index for expected_index, _, _ in matches}
    matched_predicted = {predicted_index for _, predicted_index, _ in matches}
    return {
        "expected_claims": len(expected),
        "predicted_claims": len(predicted),
        "matched_claims": true_positives,
        "claim_precision": precision,
        "claim_recall": recall,
        "claim_f1": f1,
        "category_accuracy": _ratio(category_correct, true_positives),
        "slide_reference_accuracy": _ratio(slide_correct, true_positives),
        "quote_preservation": _ratio(quote_correct, true_positives),
        "mean_match_similarity": _ratio(
            round(sum(score for _, _, score in matches), 8),
            true_positives,
        ),
        "unmatched_expected": [
            claim["claim_text"]
            for index, claim in enumerate(expected)
            if index not in matched_expected
        ],
        "unmatched_predicted": [
            claim["claim_text"]
            for index, claim in enumerate(predicted)
            if index not in matched_predicted
        ],
    }


def _read_ground_truth(document_name: str) -> list[dict[str, Any]]:
    path = GROUND_TRUTH_DIR / f"{Path(document_name).stem}.json"
    payload = json.loads(path.read_text(encoding="utf-8"))
    if payload["document_name"] != document_name:
        raise ValueError(f"{path} has an unexpected document_name")
    return payload["expected_claims"]


def _load_mock_response(document_name: str) -> dict[str, Any]:
    path = MOCK_FIXTURE_DIR / f"{Path(document_name).stem}.json"
    payload = json.loads(path.read_text(encoding="utf-8"))
    if payload["document_name"] != document_name:
        raise ValueError(f"{path} has an unexpected document_name")
    return payload


async def _extract_live(document_path: Path) -> ClaimsExtractionResult:
    deck = parse_deck(document_path)
    return await ClaimsAnalystAgent().extract_claims(deck)


async def _extract_mocked(
    document_path: Path,
    fixture: dict[str, Any],
) -> ClaimsExtractionResult:
    deck = parse_deck(document_path)
    router = FixtureModelRouter(json.dumps(fixture, ensure_ascii=False))
    return await ClaimsAnalystAgent(model_router=router).extract_claims(deck)


async def evaluate_dataset(
    mode: str = "mocked",
    threshold: float = DEFAULT_MATCH_THRESHOLD,
) -> dict[str, Any]:
    deck_paths = sorted(
        path
        for path in DECK_DIR.iterdir()
        if path.suffix.casefold() in {".pdf", ".pptx"}
    )
    if not deck_paths:
        raise ValueError(f"No PDF or PPTX decks found in {DECK_DIR}")

    per_deck: dict[str, dict[str, Any]] = {}
    totals = {
        "expected_claims": 0,
        "predicted_claims": 0,
        "matched_claims": 0,
        "category_correct": 0,
        "slide_correct": 0,
        "quote_correct": 0,
        "match_similarity_sum": 0.0,
    }
    for document_path in deck_paths:
        expected = _read_ground_truth(document_path.name)
        if mode == "mocked":
            fixture = _load_mock_response(document_path.name)
            result = await _extract_mocked(document_path, fixture)
        else:
            result = await _extract_live(document_path)
        predicted = [claim.model_dump() for claim in result.claims]
        scores = score_claims(expected, predicted, threshold)
        per_deck[document_path.name] = scores

        totals["expected_claims"] += scores["expected_claims"]
        totals["predicted_claims"] += scores["predicted_claims"]
        totals["matched_claims"] += scores["matched_claims"]
        totals["category_correct"] += round(
            scores["category_accuracy"] * scores["matched_claims"]
        )
        totals["slide_correct"] += round(
            scores["slide_reference_accuracy"] * scores["matched_claims"]
        )
        totals["quote_correct"] += round(
            scores["quote_preservation"] * scores["matched_claims"]
        )
        totals["match_similarity_sum"] += (
            scores["mean_match_similarity"] * scores["matched_claims"]
        )

    true_positives = totals["matched_claims"]
    precision = _ratio(true_positives, totals["predicted_claims"])
    recall = _ratio(true_positives, totals["expected_claims"])
    report = {
        "mode": mode,
        "interpretation": (
            "Mocked responses validate parsing, claim schema validation and "
            "evaluation plumbing only; these scores are not real model-quality "
            "measurements."
            if mode == "mocked"
            else "Scores reflect one live model run and are not a stable benchmark."
        ),
        "matching": {
            "method": (
                "exact slide-number match plus one-to-one maximum-cardinality "
                "claim-text matching by token-multiset F1"
            ),
            "normalization": (
                "Case-fold text and retain ASCII letters and digits as tokens; "
                "punctuation, currency symbols and token order are ignored. "
                "Slide numbers must match exactly."
            ),
            "similarity_threshold": threshold,
            "limitations": (
                "Lexical overlap is not semantic entailment; paraphrases may be "
                "missed, unrelated claims may match, and threshold selection "
                "affects the scores. Category, slide and strict quote accuracy "
                "are calculated only for text-matched pairs."
            ),
        },
        "overall": {
            "expected_claims": totals["expected_claims"],
            "predicted_claims": totals["predicted_claims"],
            "matched_claims": true_positives,
            "claim_precision": precision,
            "claim_recall": recall,
            "claim_f1": (
                2 * precision * recall / (precision + recall)
                if precision + recall
                else 0.0
            ),
            "category_accuracy": _ratio(
                totals["category_correct"], true_positives
            ),
            "slide_reference_accuracy": _ratio(
                totals["slide_correct"], true_positives
            ),
            "quote_preservation": _ratio(
                totals["quote_correct"], true_positives
            ),
            "mean_match_similarity": _ratio(
                round(totals["match_similarity_sum"], 8), true_positives
            ),
        },
        "per_deck": per_deck,
    }
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--mode",
        choices=("mocked", "live"),
        default="mocked",
        help="Use deterministic mock fixtures by default, or call the configured model.",
    )
    parser.add_argument(
        "--threshold",
        type=float,
        default=DEFAULT_MATCH_THRESHOLD,
        help="Minimum token F1 similarity for a claim match (0 to 1).",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_REPORT_PATH,
        help="Path for the generated JSON report; use '-' to print only.",
    )
    args = parser.parse_args()
    if not 0 <= args.threshold <= 1:
        parser.error("--threshold must be between 0 and 1")

    report = asyncio.run(evaluate_dataset(args.mode, args.threshold))
    rendered = json.dumps(report, indent=2, ensure_ascii=False) + "\n"
    if str(args.output) == "-":
        print(rendered, end="")
    else:
        output_path = args.output.resolve()
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(rendered, encoding="utf-8")
        print(f"Wrote {output_path}")
        print(json.dumps(report["overall"], indent=2))
        print(f"Mode: {report['mode']} - {report['interpretation']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
