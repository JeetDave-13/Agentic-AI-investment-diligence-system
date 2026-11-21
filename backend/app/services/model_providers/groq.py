from app.services.model_providers.base import (
    BaseModelProvider,
    InvalidCredentialsError,
    ProviderResponse,
    RateLimitError,
    TemporaryProviderError,
)


class GroqProvider(BaseModelProvider):
    name = "groq"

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
            raise InvalidCredentialsError("Groq API key is not configured.")

        try:
            from groq import AsyncGroq
        except ImportError as exc:
            raise TemporaryProviderError("The groq package is not installed.") from exc

        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})

        try:
            client = AsyncGroq(api_key=self.api_key)
            kwargs: dict = {
                "model": self._model,
                "messages": messages,
                "temperature": temperature,
            }
            if response_format is not None:
                kwargs["response_format"] = {"type": "json_object"}
            result = await client.chat.completions.create(**kwargs)
            text = result.choices[0].message.content
            if not text:
                raise TemporaryProviderError("Groq returned an empty response.")
            return ProviderResponse(text=text, provider=self.name, model=self._model)
        except Exception as exc:
            status = getattr(exc, "status_code", None)
            message = str(exc).lower()
            if status in (401, 403) or "api key" in message or "invalid credentials" in message:
                raise InvalidCredentialsError("Groq credentials were rejected.") from exc
            if status == 429 or "rate limit" in message:
                raise RateLimitError("Groq request was rate limited.") from exc
            if "model" in message and ("does not exist" in message or "not found" in message):
                raise TemporaryProviderError(f"Groq model '{self._model}' is unavailable.") from exc
            if "timeout" in message or "connection" in message:
                raise TemporaryProviderError("Groq temporarily unavailable.") from exc
            raise TemporaryProviderError(f"Groq generation failed: {exc}") from exc
