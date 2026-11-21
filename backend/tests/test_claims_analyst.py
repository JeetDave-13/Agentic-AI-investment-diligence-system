import asyncio
import json

import pytest

from app.agents.claims_analyst import (
    SYSTEM_PROMPT,
    ClaimsAnalystAgent,
    ClaimsExtractionError,
)
from app.schemas.claims import DeckContent
from app.schemas.deck import ExtractedTable
from app.services.model_providers.base import ProviderError


class MockModelRouter:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    async def generate(self, **kwargs):
        self.calls.append(kwargs)
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return type("MockResponse", (), {"text": response})()


def claim(
    claim_id,
    claim_text,
    category,
    slide_number,
    exact_quote,
    context=None,
):
    return {
        "claim_id": claim_id,
        "claim_text": claim_text,
        "category": category,
        "slide_number": slide_number,
        "exact_quote": exact_quote,
        "context": context,
    }


def result_json(claims, document_name="Northstar Seed Pitch.pdf"):
    return json.dumps(
        {
            "document_name": document_name,
            "total_claims": len(claims),
            "claims": claims,
        }
    )


def sample_deck():
    return DeckContent(
        document_name="Northstar Seed Pitch.pdf",
        slides=[
            {
                "slide_number": 1,
                "text": "Northstar helps clinics automate patient scheduling.",
            },
            {
                "slide_number": 4,
                "text": (
                    "Annual recurring revenue reached $2.4M in 2025, up 80% "
                    "year over year. We serve 120 clinics."
                ),
            },
        ],
    )


def test_extracts_single_claim():
    quote = "Northstar helps clinics automate patient scheduling."
    router = MockModelRouter(
        [result_json([claim("c1", "Northstar automates patient scheduling for clinics.", "technology", 1, quote)])]
    )

    extracted = asyncio.run(ClaimsAnalystAgent(router).extract_claims(sample_deck()))

    assert extracted.total_claims == 1
    assert extracted.claims[0].claim_text == "Northstar automates patient scheduling for clinics."
    assert router.calls[0]["system_prompt"] == SYSTEM_PROMPT


def test_extracts_multiple_claims():
    router = MockModelRouter(
        [
            result_json(
                [
                    claim("c1", "ARR reached $2.4M in 2025.", "financials", 4, "Annual recurring revenue reached $2.4M in 2025"),
                    claim("c2", "ARR increased 80% year over year.", "financials", 4, "up 80% year over year"),
                    claim("c3", "Northstar serves 120 clinics.", "traction", 4, "We serve 120 clinics"),
                ]
            )
        ]
    )

    extracted = asyncio.run(ClaimsAnalystAgent(router).extract_claims(sample_deck()))

    assert extracted.total_claims == 3
    assert [item.category for item in extracted.claims] == [
        "financials",
        "financials",
        "traction",
    ]


def test_splits_compound_statement_into_atomic_claims():
    quote = "Annual recurring revenue reached $2.4M in 2025, up 80% year over year."
    router = MockModelRouter(
        [
            result_json(
                [
                    claim("c1", "ARR reached $2.4M in 2025.", "financials", 4, quote),
                    claim("c2", "ARR grew 80% year over year.", "financials", 4, quote),
                ]
            )
        ]
    )
    extracted = asyncio.run(ClaimsAnalystAgent(router).extract_claims(sample_deck()))

    assert extracted.total_claims == 2
    assert extracted.claims[0].claim_text != extracted.claims[1].claim_text
    assert all(item.exact_quote == quote for item in extracted.claims)


def test_preserves_exact_quote_and_slide_number():
    quote = "We serve 120 clinics."
    router = MockModelRouter(
        [
            result_json(
                [claim("c1", "Northstar serves 120 clinics.", "traction", 4, quote)]
            )
        ]
    )
    extracted = asyncio.run(ClaimsAnalystAgent(router).extract_claims(sample_deck()))

    assert extracted.claims[0].exact_quote == quote
    assert extracted.claims[0].slide_number == 4


def test_empty_deck_returns_empty_without_calling_model():
    router = MockModelRouter([])
    deck = DeckContent(document_name="empty.pptx", slides=[{"slide_number": 1, "text": ""}])

    extracted = asyncio.run(ClaimsAnalystAgent(router).extract_claims(deck))

    assert extracted.model_dump() == {
        "document_name": "empty.pptx",
        "total_claims": 0,
        "claims": [],
    }
    assert router.calls == []


def test_retries_malformed_json_and_accepts_valid_correction():
    corrected = result_json(
        [claim("c1", "Northstar serves 120 clinics.", "traction", 4, "We serve 120 clinics")]
    )
    router = MockModelRouter(["not json", corrected])

    extracted = asyncio.run(ClaimsAnalystAgent(router).extract_claims(sample_deck()))

    assert extracted.total_claims == 1
    assert len(router.calls) == 2


def test_persistent_malformed_json_is_not_accepted():
    router = MockModelRouter(["{bad json", "{still bad"])

    with pytest.raises(ClaimsExtractionError, match="invalid output"):
        asyncio.run(ClaimsAnalystAgent(router).extract_claims(sample_deck()))
    assert len(router.calls) == 2


def test_invalid_category_is_rejected_after_bounded_correction():
    invalid = result_json(
        [claim("c1", "Northstar serves 120 clinics.", "customers", 4, "We serve 120 clinics")]
    )
    router = MockModelRouter([invalid, invalid])

    with pytest.raises(ClaimsExtractionError, match="invalid output"):
        asyncio.run(ClaimsAnalystAgent(router).extract_claims(sample_deck()))
    assert len(router.calls) == 2


def test_duplicate_claims_are_removed():
    quote = "We serve 120 clinics."
    router = MockModelRouter(
        [
            result_json(
                [
                    claim("c1", "Northstar serves 120 clinics.", "traction", 4, quote),
                    claim("c2", "  NORTHSTAR serves 120 clinics. ", "traction", 4, quote),
                ]
            )
        ]
    )

    extracted = asyncio.run(ClaimsAnalystAgent(router).extract_claims(sample_deck()))

    assert extracted.total_claims == 1
    assert extracted.claims[0].claim_id == "c1"


def test_model_provider_failure_is_reported():
    router = MockModelRouter([ProviderError("all providers unavailable")])

    with pytest.raises(ClaimsExtractionError, match="model request failed"):
        asyncio.run(ClaimsAnalystAgent(router).extract_claims(sample_deck()))


def test_quote_must_be_present_verbatim_on_referenced_slide():
    invalid = result_json(
        [
            claim(
                "c1",
                "Northstar serves 120 clinics.",
                "traction",
                4,
                "Northstar serves 120 clinics",
            )
        ]
    )
    router = MockModelRouter([invalid, invalid])

    with pytest.raises(ClaimsExtractionError, match="exact_quote"):
        asyncio.run(ClaimsAnalystAgent(router).extract_claims(sample_deck()))


def test_exact_quote_can_be_preserved_from_a_table_cell():
    deck = DeckContent(
        document_name="Northstar Seed Pitch.pdf",
        slides=[
            {
                "slide_number": 3,
                "text": "Revenue by year:",
                "tables": [
                    ExtractedTable(
                        rows=[
                            ["Year", "Revenue"],
                            ["2025", "$2.4M"],
                        ]
                    )
                ],
            }
        ],
    )
    router = MockModelRouter(
        [
            result_json(
                [
                    claim(
                        "c-table",
                        "Revenue reached $2.4M in 2025.",
                        "financials",
                        3,
                        "$2.4M",
                    )
                ]
            )
        ]
    )

    extracted = asyncio.run(ClaimsAnalystAgent(router).extract_claims(deck))

    assert extracted.claims[0].exact_quote == "$2.4M"
