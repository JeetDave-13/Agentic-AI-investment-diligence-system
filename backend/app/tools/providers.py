import logging
from collections.abc import Sequence

from app.core.config import Settings
from app.services.response_cache import ResponseCache
from app.services.research_cache import ResearchResponseCache
from app.tools.research_provider import (
    ResearchProvider,
    ResearchProviderError,
    ResearchProviderUnavailable,
)
from app.tools.safe_fetch import SafeHttpClient
from app.tools.sec_edgar import SecEdgarProvider
from app.tools.web_search_providers import (
    DuckDuckGoProvider,
    NewsRssProvider,
    TavilyProvider,
    WikidataProvider,
    WikipediaProvider,
)

logger = logging.getLogger(__name__)


def build_research_providers(
    settings: Settings,
    research_cache: ResponseCache | None = None,
    *,
    transport=None,
) -> dict[str, ResearchProvider]:
    http = SafeHttpClient(
        timeout_seconds=settings.research_task_timeout_seconds,
        max_response_bytes=settings.research_max_response_bytes,
        max_redirects=settings.research_max_redirects,
        transport=transport,
    )
    if research_cache is None:
        research_cache = ResponseCache(
            settings.research_cache_directory,
            ttl_seconds=settings.research_cache_ttl,
            enabled=settings.research_cache_enabled,
        )
    cache = ResearchResponseCache(research_cache)

    def common(rate_seconds: float = settings.research_rate_limit_seconds) -> dict:
        return {
            "http": http,
            "cache": cache,
            "rate_interval_seconds": rate_seconds,
            "retry_count": settings.research_retry_count,
        }

    return {
        "sec_edgar": SecEdgarProvider(
            **common(settings.sec_min_request_interval_seconds),
            user_agent=settings.sec_user_agent,
        ),
        "tavily": TavilyProvider(**common(), api_key=settings.tavily_api_key),
        "duckduckgo": DuckDuckGoProvider(**common()),
        "news_rss": NewsRssProvider(**common()),
        "wikidata": WikidataProvider(**common()),
        "wikipedia": WikipediaProvider(**common()),
    }


class ResearchProviderRouter:
    """Apply configured source order and fall back after empty/error responses."""

    def __init__(
        self,
        providers: dict[str, ResearchProvider],
        provider_order: Sequence[str],
    ) -> None:
        self.providers = providers
        self.provider_order = list(
            dict.fromkeys(name.lower() for name in provider_order)
        )

    async def search(
        self,
        query: str,
        max_results: int,
        *,
        preferred: Sequence[str] | None = None,
    ):
        errors: list[str] = []
        requested_order = self.provider_order if preferred is None else preferred
        order = list(dict.fromkeys(name.lower() for name in requested_order))
        for name in order:
            provider = self.providers.get(name)
            if provider is None or not provider.configured:
                continue
            try:
                results = await provider.search(query, max_results)
            except ResearchProviderError as exc:
                errors.append(f"{name}: {exc}")
                logger.warning(
                    "Research provider %s failed; trying the next provider: %s",
                    name,
                    exc,
                )
                continue
            if results:
                return results
        if errors:
            raise ResearchProviderUnavailable(
                "No configured research provider succeeded: " + "; ".join(errors)
            )
        return []
