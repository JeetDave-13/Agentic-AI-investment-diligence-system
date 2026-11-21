import asyncio

from app.services.model_providers.base import (
    BaseModelProvider,
    InvalidCredentialsError,
    ProviderResponse,
    RateLimitError,
    TemporaryProviderError,
)


class GeminiProvider(BaseModelProvider):
    name = "gemini"

    def __init__(self, api_key: str | None, model: str) -> None:
        self.api_key = api_key
        self._model = model

    @property
    def model(self) -> str:
        return self._model

    async def generate(
        self,
        prompt: str,
        system_prompt: str | None = None,
        temperature: float = 0.0,
        response_format: dict | None = None,
    ) -> ProviderResponse:
        if not self.api_key:
            raise InvalidCredentialsError("Gemini API key is not configured.")

        try:
            from google import genai
            from google.genai import types
        except ImportError as exc:
            raise TemporaryProviderError(
                "The google-genai package is not installed."
            ) from exc

        try:
            client = genai.Client(api_key=self.api_key)
            config = types.GenerateContentConfig(
                system_instruction=system_prompt,
                temperature=temperature,
                response_mime_type=(
                    "application/json" if response_format is not None else None
                ),
            )
            result = await asyncio.to_thread(
                client.models.generate_content,
                model=self._model,
                contents=prompt,
                config=config,
            )
            text = getattr(result, "text", None)
            if not text:
                raise TemporaryProviderError("Gemini returned an empty response.")
            return ProviderResponse(text=text, provider=self.name, model=self._model)
        except InvalidCredentialsError:
            raise
        except Exception as exc:
            message = str(exc).lower()
            if "api key" in message or "unauthenticated" in message or "401" in message or "403" in message:
                raise InvalidCredentialsError("Gemini credentials were rejected.") from exc
            if "429" in message or "resource exhausted" in message or "rate" in message:
                raise RateLimitError("Gemini request was rate limited.") from exc
            if "timeout" in message or "connection" in message or "unavailable" in message:
                raise TemporaryProviderError("Gemini temporarily unavailable.") from exc
            raise TemporaryProviderError(f"Gemini generation failed: {exc}") from exc
