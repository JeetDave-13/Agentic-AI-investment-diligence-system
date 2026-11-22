import asyncio

import pytest
from pydantic import BaseModel

from app.core.config import Settings
from app.services.model_providers.base import (
    InvalidCredentialsError,
    ProviderError,
    ProviderResponse,
    RateLimitError,
    TemporaryProviderError,
)
from app.services.model_providers.gemini import GeminiProvider
from app.services.model_router import ModelRouter
from app.services.response_cache import ResponseCache


class MockProvider:
    name = "mock"

    def __init__(self, name, model, result=None, errors=None, results=None):
        self.name = name
        self._model = model
        self.result = result
        self.errors = list(errors or [])
        self.results = list(results or [])
        self.calls = 0

    @property
    def model(self):
        return self._model

    async def generate(
        self,
        prompt,
        system_prompt=None,
        temperature=0.0,
        response_format=None,
    ):
        self.calls += 1
        if self.errors:
            error = self.errors.pop(0)
            raise error
        result = self.results.pop(0) if self.results else self.result
        return ProviderResponse(
            text=result or "mock response",
            provider=self.name,
            model=self._model,
        )


class JsonResult(BaseModel):
    answer: str


class OtherJsonResult(BaseModel):
    value: str


def make_settings(tmp_path, primary="gemini", fallbacks=None, cache_enabled=False):
    return Settings(
        llm_provider=primary,
        llm_fallback_providers=fallbacks or [],
        gemini_api_key="test-gemini",
        gemini_model="gemini-test",
        groq_api_key="test-groq",
        groq_model="groq-test",
        ollama_model="ollama-test",
        model_cache_enabled=cache_enabled,
        model_cache_directory=tmp_path / "cache",
        model_cache_ttl=60,
    )


def test_correct_provider_selection_and_success(tmp_path):
    gemini = MockProvider("gemini", "gemini-test", "selected answer")
    settings = make_settings(tmp_path)
    router = ModelRouter(settings=settings, providers={"gemini": gemini})
    result = asyncio.run(router.generate("hello"))
    assert result.text == "selected answer"
    assert result.provider == "gemini"
    assert result.model == "gemini-test"
    assert not result.cache_hit
    assert gemini.calls == 1


def test_temporary_rate_limit_is_retried(tmp_path):
    gemini = MockProvider(
        "gemini",
        "gemini-test",
        "recovered",
        errors=[RateLimitError("limited"), RateLimitError("limited")],
    )
    settings = make_settings(tmp_path)
    router = ModelRouter(
        settings=settings,
        providers={"gemini": gemini},
        retries=2,
        retry_backoff_seconds=0,
    )
    result = asyncio.run(router.generate("hello"))
    assert result.text == "recovered"
    assert gemini.calls == 3


def test_temporary_server_error_is_retried(tmp_path):
    gemini = MockProvider(
        "gemini",
        "gemini-test",
        "recovered",
        errors=[TemporaryProviderError("server error")],
    )
    router = ModelRouter(
        settings=make_settings(tmp_path),
        providers={"gemini": gemini},
        retries=1,
        retry_backoff_seconds=0,
    )
    result = asyncio.run(router.generate("hello"))
    assert result.text == "recovered"
    assert gemini.calls == 2


def test_fallback_gemini_to_groq(tmp_path):
    gemini = MockProvider("gemini", "gemini-test", errors=[ProviderError("down")])
    groq = MockProvider("groq", "groq-test", "groq answer")
    settings = make_settings(tmp_path, fallbacks=["groq"])
    router = ModelRouter(
        settings=settings,
        providers={"gemini": gemini, "groq": groq},
    )
    result = asyncio.run(router.generate("hello"))
    assert result.provider == "groq"
    assert result.text == "groq answer"


def test_fallback_groq_to_ollama(tmp_path):
    groq = MockProvider("groq", "groq-test", errors=[ProviderError("down")])
    ollama = MockProvider("ollama", "ollama-test", "ollama answer")
    settings = make_settings(tmp_path, primary="groq", fallbacks=["ollama"])
    router = ModelRouter(
        settings=settings,
        providers={"groq": groq, "ollama": ollama},
    )
    result = asyncio.run(router.generate("hello"))
    assert result.provider == "ollama"


def test_all_providers_unavailable(tmp_path):
    gemini = MockProvider("gemini", "gemini-test", errors=[ProviderError("down")])
    groq = MockProvider("groq", "groq-test", errors=[ProviderError("down")])
    settings = make_settings(tmp_path, fallbacks=["groq"])
    router = ModelRouter(
        settings=settings,
        providers={"gemini": gemini, "groq": groq},
        retries=0,
    )
    with pytest.raises(ProviderError, match="All configured model providers failed"):
        asyncio.run(router.generate("hello"))


def test_invalid_credentials_are_not_retried(tmp_path):
    gemini = MockProvider(
        "gemini",
        "gemini-test",
        errors=[InvalidCredentialsError("bad key")],
    )
    groq = MockProvider("groq", "groq-test", "fallback")
    settings = make_settings(tmp_path, fallbacks=["groq"])
    router = ModelRouter(
        settings=settings,
        providers={"gemini": gemini, "groq": groq},
        retries=5,
    )
    result = asyncio.run(router.generate("hello"))
    assert result.provider == "groq"
    assert gemini.calls == 1


def test_cache_hit(tmp_path):
    gemini = MockProvider("gemini", "gemini-test", "first")
    settings = make_settings(tmp_path, cache_enabled=True)
    router = ModelRouter(settings=settings, providers={"gemini": gemini})

    first = asyncio.run(router.generate("cache me"))
    gemini.result = "changed"
    second = asyncio.run(router.generate("cache me"))

    assert first.cache_hit is False
    assert second.cache_hit is True
    assert second.text == "first"
    assert gemini.calls == 1


def test_failed_responses_are_not_cached(tmp_path):
    gemini = MockProvider("gemini", "gemini-test", errors=[ProviderError("down")])
    settings = make_settings(tmp_path, cache_enabled=True)
    router = ModelRouter(
        settings=settings,
        providers={"gemini": gemini},
        retries=0,
    )
    with pytest.raises(ProviderError):
        asyncio.run(router.generate("not cached"))
    assert gemini.calls == 1


def test_unconfigured_provider_is_skipped(tmp_path):
    groq = MockProvider("groq", "groq-test", "fallback")
    settings = make_settings(tmp_path, fallbacks=["groq"])
    router = ModelRouter(
        settings=settings,
        providers={
            "gemini": GeminiProvider(None, "gemini-test"),
            "groq": groq,
        },
    )
    result = asyncio.run(router.generate("hello"))
    assert result.provider == "groq"
    assert groq.calls == 1


def test_complete_json_repairs_invalid_json_once(tmp_path):
    provider = MockProvider(
        "gemini",
        "gemini-test",
        results=["not json", '{"answer":"repaired"}'],
    )
    router = ModelRouter(
        settings=make_settings(tmp_path),
        providers={"gemini": provider},
        retry_backoff_seconds=0,
    )
    result = asyncio.run(router.complete_json("system", "prompt", JsonResult))
    assert result == JsonResult(answer="repaired")
    assert provider.calls == 2


def test_complete_json_repairs_schema_mismatch(tmp_path):
    provider = MockProvider(
        "gemini",
        "gemini-test",
        results=['{"wrong":"shape"}', '{"answer":"fixed"}'],
    )
    router = ModelRouter(
        settings=make_settings(tmp_path),
        providers={"gemini": provider},
        retry_backoff_seconds=0,
    )
    result = asyncio.run(router.complete_json("system", "prompt", JsonResult))
    assert result.answer == "fixed"
    assert provider.calls == 2


def test_complete_json_cache_key_includes_schema(tmp_path):
    provider = MockProvider(
        "gemini",
        "gemini-test",
        results=['{"answer":"one"}', '{"value":"two"}'],
    )
    router = ModelRouter(
        settings=make_settings(tmp_path, cache_enabled=True),
        providers={"gemini": provider},
    )
    first = asyncio.run(router.complete_json("system", "same prompt", JsonResult))
    second = asyncio.run(
        router.complete_json("system", "same prompt", OtherJsonResult)
    )
    assert first.answer == "one"
    assert second.value == "two"
    assert provider.calls == 2
