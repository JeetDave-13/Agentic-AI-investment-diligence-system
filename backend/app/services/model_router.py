import asyncio
import json
import logging
from dataclasses import dataclass
from typing import TypeVar

from pydantic import BaseModel, ValidationError
from app.core.config import Settings, get_settings
from app.services.model_providers.base import (
    BaseModelProvider,
    InvalidCredentialsError,
    ModelUnavailableError,
    ProviderError,
    TemporaryProviderError,
)
from app.services.model_providers.gemini import GeminiProvider
from app.services.model_providers.groq import GroqProvider
from app.services.model_providers.ollama import OllamaProvider
from app.services.response_cache import ResponseCache

logger = logging.getLogger(__name__)
T = TypeVar("T", bound=BaseModel)


class InvalidModelResponseError(ProviderError):
    """The model did not return JSON matching the requested schema."""


@dataclass(frozen=True)
class ModelResponse:
    text: str
    provider: str
    model: str
    cache_hit: bool = False


class ModelRouter:
    def __init__(
        self,
        settings: Settings | None = None,
        providers: dict[str, BaseModelProvider] | None = None,
        cache: ResponseCache | None = None,
        retries: int = 2,
        retry_backoff_seconds: float = 0.25,
    ) -> None:
        self.settings = settings or get_settings()
        self.retries = max(0, retries)
        self.retry_backoff_seconds = max(0.0, retry_backoff_seconds)

        if providers is None:
            providers = self._create_default_providers()
        self.providers = providers
        if cache is None:
            cache = ResponseCache(
                directory=self.settings.model_cache_directory,
                ttl_seconds=self.settings.model_cache_ttl,
                enabled=self.settings.model_cache_enabled,
            )
        self.cache = cache

    def _create_default_providers(self) -> dict[str, BaseModelProvider]:
        return {
            "gemini": GeminiProvider(
                getattr(self.settings, "gemini_api_key", None),
                getattr(self.settings, "gemini_model", "gemini-2.0-flash"),
            ),
            "groq": GroqProvider(
                getattr(self.settings, "groq_api_key", None),
                getattr(self.settings, "groq_model", "llama-3.3-70b-versatile"),
            ),
            "ollama": OllamaProvider(
                getattr(self.settings, "ollama_base_url", "http://localhost:11434"),
                getattr(self.settings, "ollama_model", "llama3.2"),
            ),
        }

    def _provider_order(self) -> list[str]:
        primary = self.settings.llm_provider.lower()
        fallback = [
            name.lower()
            for name in getattr(self.settings, "llm_fallback_providers", [])
            if name.lower() != primary
        ]
        order = [primary, *fallback]
        return list(dict.fromkeys(order))

    @staticmethod
    def _provider_is_configured(provider: BaseModelProvider) -> bool:
        configured = getattr(provider, "configured", None)
        if configured is not None:
            return bool(configured)
        if isinstance(provider, (GeminiProvider, GroqProvider)):
            return bool(getattr(provider, "api_key", None))
        if isinstance(provider, OllamaProvider):
            return bool(getattr(provider, "base_url", None))
        return True

    async def generate(
        self,
        prompt: str,
        system_prompt: str | None = None,
        temperature: float = 0.0,
        response_format: dict | None = None,
    ) -> ModelResponse:
        failures: list[str] = []

        for provider_name in self._provider_order():
            provider = self.providers.get(provider_name)
            if provider is None:
                logger.debug("Skipping unconfigured model provider %s", provider_name)
                continue
            if not self._provider_is_configured(provider):
                logger.debug("Skipping unconfigured model provider %s", provider_name)
                continue

            key = self.cache.build_key(
                prompt,
                system_prompt,
                provider.name,
                provider.model,
                temperature,
                response_format,
            )
            cached = await self.cache.get(key)
            if cached is not None:
                return ModelResponse(
                    text=cached["text"],
                    provider=cached["provider"],
                    model=cached["model"],
                    cache_hit=True,
                )

            lock = await self.cache.lock(key)
            async with lock:
                cached = await self.cache.get(key)
                if cached is not None:
                    return ModelResponse(
                        text=cached["text"],
                        provider=cached["provider"],
                        model=cached["model"],
                        cache_hit=True,
                    )

                try:
                    provider_response = await self._generate_with_retries(
                        provider,
                        prompt,
                        system_prompt,
                        temperature,
                        response_format,
                    )
                except InvalidCredentialsError as exc:
                    failures.append(f"{provider.name}: invalid credentials")
                    logger.warning("Model provider credentials rejected: %s", provider.name)
                    continue
                except (ModelUnavailableError, ProviderError) as exc:
                    failures.append(f"{provider.name}: {exc}")
                    continue

                await self.cache.set(
                    key,
                    {
                        "text": provider_response.text,
                        "provider": provider_response.provider,
                        "model": provider_response.model,
                    },
                )
                return ModelResponse(
                    text=provider_response.text,
                    provider=provider_response.provider,
                    model=provider_response.model,
                    cache_hit=False,
                )

        details = "; ".join(failures) if failures else "no providers configured"
        raise ProviderError(f"All configured model providers failed: {details}")

    async def complete_json(
        self,
        system: str,
        prompt: str,
        Schema: type[T],
    ) -> T:
        schema = Schema.model_json_schema()
        request = (
            f"{prompt}\n\nReturn one JSON object matching this schema:\n"
            f"{json.dumps(schema, ensure_ascii=False)}"
        )
        response_format = {"type": "json_schema", "json_schema": schema}
        last_error: Exception | None = None

        for attempt in range(2):
            if attempt:
                request = (
                    "Correct the previous response. Return only valid JSON that "
                    "matches the requested schema. Preserve supported content and "
                    "do not invent information.\n"
                    f"Validation error: {last_error}\n"
                    f"Previous response:\n{response.text}\n\n"
                    f"Original request:\n{request}"
                )
            response = await self.generate(
                prompt=request,
                system_prompt=system,
                temperature=0.0,
                response_format=response_format,
            )
            content = response.text.strip()
            if content.startswith("```"):
                lines = content.splitlines()
                if len(lines) >= 3 and lines[-1].strip() == "```":
                    content = "\n".join(lines[1:-1]).strip()
                    if content.lower().startswith("json\n"):
                        content = content[5:]
            try:
                payload = json.loads(content)
                return Schema.model_validate(payload)
            except (ValidationError, ValueError) as exc:
                last_error = exc

        raise InvalidModelResponseError(
            f"Model response did not match {Schema.__name__} after one repair retry: "
            f"{last_error}"
        ) from last_error

    async def _generate_with_retries(
        self,
        provider: BaseModelProvider,
        prompt: str,
        system_prompt: str | None,
        temperature: float,
        response_format: dict | None,
    ):
        last_error: Exception | None = None
        for attempt in range(self.retries + 1):
            try:
                return await provider.generate(
                    prompt,
                    system_prompt,
                    temperature,
                    response_format,
                )
            except InvalidCredentialsError:
                raise
            except (TemporaryProviderError, ModelUnavailableError) as exc:
                last_error = exc
                if isinstance(exc, ModelUnavailableError) or attempt >= self.retries:
                    raise
                await asyncio.sleep(self.retry_backoff_seconds * (2**attempt))
        if last_error is not None:
            raise last_error
