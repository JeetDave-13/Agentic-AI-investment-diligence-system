import json
import re
from typing import Any

from pydantic import ValidationError

from app.agents.base import BaseAgent
from app.schemas.claims import ClaimsExtractionResult
from app.schemas.deck import DeckContent
from app.services.model_providers.base import ProviderError

SYSTEM_PROMPT = (
    "You are an investment due-diligence claims extraction analyst. Your only "
    "responsibility is to identify atomic, verifiable business assertions in "
    "startup pitch decks. You must not verify, research, approve, reject, or "
    "assume the truth of any claim. Extract only statements supported by the "
    "provided document. Preserve exact quotes and slide references. Split "
    "compound claims into individual checkable assertions. Never invent facts, "
    "metrics, dates, or citations. Return output conforming to the supplied schema."
)


class ClaimsExtractionError(RuntimeError):
    """The model did not return valid, document-grounded claim data."""


class ClaimsAnalystAgent(BaseAgent):
    def __init__(
        self,
        model_router=None,
        correction_retries: int = 1,
    ) -> None:
        super().__init__(model_router=model_router)
        self.correction_retries = max(0, correction_retries)

    async def extract_claims(self, deck_content: DeckContent) -> ClaimsExtractionResult:
        if not isinstance(deck_content, DeckContent):
            deck_content = DeckContent.model_validate(deck_content)

        if not any(slide.text.strip() for slide in deck_content.slides):
            return ClaimsExtractionResult(
                document_name=deck_content.document_name,
                total_claims=0,
                claims=[],
            )

        schema = ClaimsExtractionResult.model_json_schema()
        prompt = (
            "Extract all factual or measurable business assertions from this deck. "
            "Return one JSON object matching this schema exactly:\n"
            f"{json.dumps(schema, ensure_ascii=False)}\n\n"
            "Deck content:\n"
            f"{deck_content.model_dump_json(ensure_ascii=False)}"
        )
        response_format = {"type": "json_schema", "json_schema": schema}
        last_error: Exception | None = None

        for attempt in range(self.correction_retries + 1):
            try:
                response = await self.model_router.generate(
                    prompt=prompt,
                    system_prompt=SYSTEM_PROMPT,
                    temperature=0.0,
                    response_format=response_format,
                )
            except ProviderError as exc:
                raise ClaimsExtractionError(
                    f"Claims extraction model request failed: {exc}"
                ) from exc

            response_text = getattr(response, "text", response)
            raw_text = response_text if isinstance(response_text, str) else ""
            try:
                result = self._validate_output(raw_text, deck_content)
                return self._remove_duplicates(result)
            except (ValueError, ValidationError, json.JSONDecodeError) as exc:
                last_error = exc
                if attempt >= self.correction_retries:
                    break
                prompt = (
                    "Your previous response did not pass validation. Correct it and "
                    "return only a JSON object matching the requested schema. "
                    "Do not add unsupported claims.\n"
                    f"Validation issue: {exc}\n"
                    f"Previous response:\n{raw_text}\n\n"
                    "Original extraction request and deck:\n"
                    f"{prompt}"
                )

        raise ClaimsExtractionError(
            f"Claims extraction returned invalid output after "
            f"{self.correction_retries + 1} attempt(s): {last_error}"
        ) from last_error

    async def run(self, deck_content: DeckContent) -> ClaimsExtractionResult:
        return await self.extract_claims(deck_content)

    @staticmethod
    def _parse_json(raw_text: str) -> dict[str, Any]:
        content = raw_text.strip()
        fenced = re.fullmatch(r"```(?:json)?\s*(.*?)\s*```", content, re.DOTALL | re.IGNORECASE)
        if fenced:
            content = fenced.group(1)
        parsed = json.loads(content)
        if not isinstance(parsed, dict):
            raise ValueError("Model response must be a JSON object")
        return parsed

    @classmethod
    def _validate_output(
        cls,
        raw_text: str,
        deck_content: DeckContent,
    ) -> ClaimsExtractionResult:
        result = ClaimsExtractionResult.model_validate(cls._parse_json(raw_text))
        if result.document_name != deck_content.document_name:
            raise ValueError("document_name must match the input deck")

        slides = {
            slide.slide_number: "\n".join(
                [
                    slide.text,
                    *(
                        "\n".join("\t".join(row) for row in table.rows)
                        for table in slide.tables
                    ),
                ]
            )
            for slide in deck_content.slides
        }
        for claim in result.claims:
            slide_text = slides.get(claim.slide_number)
            if slide_text is None:
                raise ValueError(
                    f"claim {claim.claim_id} references unknown slide "
                    f"{claim.slide_number}"
                )
            if claim.exact_quote not in slide_text:
                raise ValueError(
                    f"exact_quote for claim {claim.claim_id} is not an exact "
                    f"substring of slide {claim.slide_number}"
                )
        return result

    @staticmethod
    def _remove_duplicates(
        result: ClaimsExtractionResult,
    ) -> ClaimsExtractionResult:
        unique_claims = []
        seen: set[str] = set()
        for claim in result.claims:
            normalized = " ".join(claim.claim_text.casefold().split())
            if normalized in seen:
                continue
            seen.add(normalized)
            unique_claims.append(claim)
        return ClaimsExtractionResult(
            document_name=result.document_name,
            total_claims=len(unique_claims),
            claims=unique_claims,
        )
