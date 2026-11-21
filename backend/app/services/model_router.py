import asyncio
import logging
from dataclasses import dataclass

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
                failures.append(f"{provider_name}: provider is not configured")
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
