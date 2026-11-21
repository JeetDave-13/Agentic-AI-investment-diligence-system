import httpx

from app.services.model_providers.base import (
    BaseModelProvider,
    ModelUnavailableError,
    ProviderResponse,
    TemporaryProviderError,
)


class OllamaProvider(BaseModelProvider):
    name = "ollama"

    def __init__(self, base_url: str, model: str) -> None:
        self.base_url = base_url.rstrip("/")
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
        payload: dict = {
            "model": self._model,
            "prompt": prompt,
            "stream": False,
            "options": {"temperature": temperature},
        }
        if system_prompt:
            payload["system"] = system_prompt
        if response_format is not None:
            payload["format"] = "json"

        try:
            async with httpx.AsyncClient(timeout=120.0) as client:
                response = await client.post(f"{self.base_url}/api/generate", json=payload)
                response.raise_for_status()
                data = response.json()
        except httpx.ConnectError as exc:
            raise TemporaryProviderError(
                f"Cannot connect to Ollama at {self.base_url}. "
                "Start Ollama or check OLLAMA_BASE_URL."
            ) from exc
        except httpx.TimeoutException as exc:
            raise TemporaryProviderError("Ollama request timed out.") from exc
        except httpx.HTTPStatusError as exc:
            detail = exc.response.text[:300]
            if exc.response.status_code == 404:
                raise ModelUnavailableError(
                    f"Ollama model '{self._model}' is unavailable. "
                    f"Install it with: ollama pull {self._model}"
                ) from exc
            raise TemporaryProviderError(
                f"Ollama generation failed ({exc.response.status_code}): {detail}"
            ) from exc
        except (httpx.RequestError, ValueError) as exc:
            raise TemporaryProviderError(f"Ollama generation failed: {exc}") from exc

        text = data.get("response")
        if not isinstance(text, str) or not text:
            raise TemporaryProviderError("Ollama returned an empty response.")
        return ProviderResponse(text=text, provider=self.name, model=self._model)
