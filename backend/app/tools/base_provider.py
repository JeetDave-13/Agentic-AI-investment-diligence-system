import asyncio
import time
from collections.abc import Awaitable, Callable
from datetime import datetime, timezone
from typing import Any, TypeVar

from app.schemas.research import ResearchProviderResult, SourceType
from app.services.research_cache import ResearchResponseCache
from app.tools.research_provider import (
    ResearchProvider,
    ResearchProviderError,
    TemporaryResearchProviderError,
)
from app.tools.safe_fetch import (
    FetchError,
    SafeHttpClient,
    TemporaryFetchError,
)
from app.tools.source_types import classify_source_type

T = TypeVar("T")


class BaseResearchProvider(ResearchProvider):
    source_hint: SourceType = "other"

    def __init__(
        self,
        http: SafeHttpClient,
        cache: ResearchResponseCache,
        *,
        rate_interval_seconds: float = 1.0,
        retry_count: int = 2,
        retry_backoff_seconds: float = 0.25,
    ) -> None:
        self.http = http
        self.cache = cache
        self.rate_interval_seconds = max(0.0, rate_interval_seconds)
        self.retry_count = max(0, retry_count)
        self.retry_backoff_seconds = max(0.0, retry_backoff_seconds)
        self._rate_lock = asyncio.Lock()
        self._next_request_at = 0.0

    async def _rate_limit(self) -> None:
        async with self._rate_lock:
            delay = self._next_request_at - time.monotonic()
            if delay > 0:
                await asyncio.sleep(delay)
            self._next_request_at = time.monotonic() + self.rate_interval_seconds

    async def _retry(self, operation: Callable[[], Awaitable[T]]) -> T:
        for attempt in range(self.retry_count + 1):
            try:
                return await operation()
            except TemporaryFetchError as exc:
                if attempt >= self.retry_count:
                    raise TemporaryResearchProviderError(str(exc)) from exc
                await asyncio.sleep(self.retry_backoff_seconds * (2**attempt))
            except FetchError as exc:
                raise ResearchProviderError(str(exc)) from exc
        raise ResearchProviderError("The provider request did not complete.")

    async def _cached_search(
        self,
        query: str,
        max_results: int,
        loader: Callable[[], Awaitable[list[ResearchProviderResult]]],
    ) -> list[ResearchProviderResult]:
        if max_results <= 0 or not query.strip():
            return []
        value = await self.cache.get_or_load(
            provider=self.name,
            operation="search",
            request={"query": query, "max_results": max_results},
            loader=lambda: self._serialized(loader),
        )
        return [ResearchProviderResult.model_validate(item) for item in value]

    async def _cached_fetch(self, url: str) -> ResearchProviderResult:
        value = await self.cache.get_or_load(
            provider=self.name,
            operation="fetch",
            request={"url": url},
            loader=lambda: self._serialized(lambda: self._fetch_uncached(url)),
        )
        return ResearchProviderResult.model_validate(value)

    async def _serialized(
        self,
        loader: Callable[[], Awaitable[ResearchProviderResult | list[ResearchProviderResult]]],
    ) -> Any:
        result = await loader()
        if isinstance(result, list):
            return [item.model_dump(mode="json") for item in result]
        return result.model_dump(mode="json")

    async def _fetch_uncached(self, url: str) -> ResearchProviderResult:
        async def request():
            await self._rate_limit()
            return await self.http.request(url, headers=self.headers)

        page = await self._retry(request)
        return ResearchProviderResult(
            title=page.title or page.url,
            url=page.url,
            content=page.content,
            source_type=classify_source_type(
                page.url,
                provider_hint=self.source_hint,
            ),
            retrieved_at=datetime.now(timezone.utc),
        )

    @property
    def headers(self) -> dict[str, str]:
        return {}

    async def fetch(self, url: str) -> ResearchProviderResult:
        return await self._cached_fetch(url)

    async def _get_page(
        self,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        max_response_bytes: int | None = None,
        allowed_content_types: set[str] | None = None,
    ):
        await self._rate_limit()
        return await self.http.request(
            url,
            headers={**self.headers, **(headers or {})},
            max_response_bytes=max_response_bytes,
            allowed_content_types=allowed_content_types,
        )
