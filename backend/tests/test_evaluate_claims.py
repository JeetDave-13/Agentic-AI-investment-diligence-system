import asyncio
import json
from pathlib import Path

import pytest

from app.agents.claims_analyst import ClaimsAnalystAgent
from app.services.deck_parser import parse_deck
from evaluation.evaluate_claims import (
    DEFAULT_MATCH_THRESHOLD,
    FixtureModelRouter,
    match_claims,
    score_claims,
)

BACKEND_DIR = Path(__file__).resolve().parents[1]
DECK_DIR = BACKEND_DIR / "dataset" / "synthetic_decks"
GROUND_TRUTH_DIR = BACKEND_DIR / "dataset" / "ground_truth"
FIXTURE_DIR = Path(__file__).parent / "fixtures" / "mock_claims"


@pytest.mark.parametrize(
    "filename",
    [
        "cedarstack.pdf",
        "korugrow.pdf",
        "lumenledger.pptx",
        "pulseharbor.pptx",
        "relayforge.pdf",
    ],
)
def test_synthetic_deck_parses_and_mocked_claims_validate(filename):
    deck = parse_deck(DECK_DIR / filename)
    fixture = json.loads(
        (FIXTURE_DIR / f"{Path(filename).stem}.json").read_text(
            encoding="utf-8"
        )
    )
    labels = json.loads(
        (GROUND_TRUTH_DIR / f"{Path(filename).stem}.json").read_text(
            encoding="utf-8"
        )
    )

    extracted = asyncio.run(
        ClaimsAnalystAgent(
            model_router=FixtureModelRouter(json.dumps(fixture))
        ).extract_claims(deck)
    )

    assert len(deck.slides) == 5
    assert extracted.document_name == filename
    assert extracted.total_claims == fixture["total_claims"]
    assert len(labels["expected_claims"]) > extracted.total_claims


def test_claim_matching_is_one_to_one():
    expected = [
        {"claim_text": "The company serves 18 clinics."},
        {"claim_text": "The company serves 18 clinics in 2025."},
    ]
    predicted = [{"claim_text": "The company serves 18 clinics."}]

    matches = match_claims(expected, predicted, threshold=0.5)

    assert len(matches) == 1
    assert matches[0][1] == 0


def test_scores_include_unmatched_claims_and_strict_metadata():
    expected = [
        {
            "claim_text": "Revenue was $2 million in 2025.",
            "category": "financials",
            "slide_number": 2,
            "exact_quote": "Revenue reached $2 million in 2025.",
        }
    ]
    predicted = [
        {
            "claim_text": "Revenue was $2 million in 2025.",
            "category": "other",
            "slide_number": 2,
            "exact_quote": "Revenue of $2 million during 2025",
        },
        {
            "claim_text": "The company operates in Europe.",
            "category": "other",
            "slide_number": 1,
            "exact_quote": "Company overview",
        },
    ]

    scores = score_claims(expected, predicted)

    assert scores["claim_precision"] == 0.5
    assert scores["claim_recall"] == 1.0
    assert scores["claim_f1"] == pytest.approx(2 / 3)
    assert scores["category_accuracy"] == 0.0
    assert scores["slide_reference_accuracy"] == 1.0
    assert scores["quote_preservation"] == 0.0
    assert len(scores["unmatched_predicted"]) == 1
    assert DEFAULT_MATCH_THRESHOLD == 0.72


def test_wrong_slide_number_does_not_match_even_with_identical_text():
    scores = score_claims(
        [
            {
                "claim_text": "The company serves 18 clinics.",
                "slide_number": 2,
                "category": "traction",
                "exact_quote": "Serves 18 clinics.",
            }
        ],
        [
            {
                "claim_text": "The company serves 18 clinics.",
                "slide_number": 3,
                "category": "traction",
                "exact_quote": "Serves 18 clinics.",
            }
        ],
    )
    assert scores["matched_claims"] == 0
    assert scores["claim_precision"] == 0.0
    assert scores["claim_recall"] == 0.0
    assert scores["claim_f1"] == 0.0
