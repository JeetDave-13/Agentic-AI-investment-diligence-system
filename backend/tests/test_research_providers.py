import asyncio

import httpx
import pytest

from app.core.config import Settings
from app.schemas.research import ResearchProviderResult
from app.services.response_cache import ResponseCache
from app.services.research_cache import ResearchResponseCache
from app.tools.base_provider import BaseResearchProvider
from app.tools.credibility import assess_credibility
from app.tools.providers import ResearchProviderRouter, build_research_providers
from app.tools.research_provider import (
    ResearchProvider,
    ResearchProviderError,
    ResearchProviderUnavailable,
)
from app.tools.safe_fetch import (
    FetchError,
    SafeHttpClient,
    UnsafeUrlError,
)
from app.tools.source_types import classify_source_type
from app.tools.sec_edgar import SecEdgarProvider
from app.tools.web_search_providers import (
    DuckDuckGoProvider,
    NewsRssProvider,
    TavilyProvider,
    WikidataProvider,
    WikipediaProvider,
)


async def public_resolver(host: str, port: int) -> list[str]:
    del host, port
    return ["93.184.216.34"]


class MockProvider(BaseResearchProvider):
    name = "mock"

    async def search(self, query: str, max_results: int) -> list[ResearchProviderResult]:
        del query, max_results
        return []


class SearchProvider(ResearchProvider):
    def __init__(self, results=None, error=None, configured=True):
        self.results = results or []
        self.error = error
        self.configured = configured
        self.calls = 0

    async def search(self, query: str, max_results: int) -> list[ResearchProviderResult]:
        del query
        self.calls += 1
        if self.error:
            raise self.error
        return self.results[:max_results]

    async def fetch(self, url: str) -> ResearchProviderResult:
        del url
        raise NotImplementedError


def test_safe_fetch_blocks_loopback_addresses():
    client = SafeHttpClient()
    with pytest.raises(UnsafeUrlError, match="Private, loopback"):
        asyncio.run(client.request("http://127.0.0.1/"))


def test_safe_fetch_revalidates_redirect_destination():
    requested_urls = []

    async def resolver(host: str, port: int) -> list[str]:
        del port
        if host == "public.example":
            return ["93.184.216.34"]
        return ["10.0.0.2"]

    async def handler(request: httpx.Request) -> httpx.Response:
        requested_urls.append(str(request.url))
        return httpx.Response(302, headers={"Location": "http://internal.local/"})

    client = SafeHttpClient(
        transport=httpx.MockTransport(handler),
        resolver=resolver,
    )
    with pytest.raises(UnsafeUrlError, match="Private, loopback"):
        asyncio.run(client.request("https://public.example/start"))
    assert requested_urls == ["https://public.example/start"]


def test_safe_fetch_rejects_oversized_content():
    async def handler(request: httpx.Request) -> httpx.Response:
        del request
        return httpx.Response(
            200,
            headers={"content-type": "text/plain"},
            content=b"123456",
        )

    client = SafeHttpClient(
        max_response_bytes=5,
        transport=httpx.MockTransport(handler),
        resolver=public_resolver,
    )
    with pytest.raises(FetchError, match="size limit"):
        asyncio.run(client.request("https://public.example/"))


def test_safe_fetch_pins_resolved_ip_and_preserves_tls_host(monkeypatch):
    sent_requests = []

    async def send(client, request, **kwargs):
        del client, kwargs
        sent_requests.append(request)
        return httpx.Response(
            200,
            headers={"content-type": "text/plain"},
            content=b"Pinned response",
            request=request,
        )

    monkeypatch.setattr(httpx.AsyncClient, "send", send)
    client = SafeHttpClient(resolver=public_resolver)
    page = asyncio.run(client.request("https://public.example/evidence"))

    assert page.url == "https://public.example/evidence"
    assert sent_requests[0].url.host == "93.184.216.34"
    assert sent_requests[0].headers["host"] == "public.example"
    assert sent_requests[0].extensions["sni_hostname"] == "public.example"


def test_provider_retries_temporary_http_errors():
    attempts = 0

    async def handler(request: httpx.Request) -> httpx.Response:
        del request
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            return httpx.Response(429, headers={"content-type": "text/plain"})
        return httpx.Response(
            200,
            headers={"content-type": "text/html"},
            text="<html><title>Source</title><body>Verified text</body></html>",
        )

    client = SafeHttpClient(
        transport=httpx.MockTransport(handler),
        resolver=public_resolver,
    )
    provider = MockProvider(
        client,
        ResearchResponseCache(ResponseCache("unused", enabled=False)),
        retry_count=1,
        retry_backoff_seconds=0,
    )
    result = asyncio.run(provider.fetch("https://public.example/source"))
    assert result.title == "Source"
    assert result.content == "Source Verified text"
    assert attempts == 2


def test_provider_fetch_is_cached(tmp_path):
    attempts = 0

    async def handler(request: httpx.Request) -> httpx.Response:
        del request
        nonlocal attempts
        attempts += 1
        return httpx.Response(
            200,
            headers={"content-type": "text/plain"},
            text="cached source content",
        )

    provider = MockProvider(
        SafeHttpClient(
            transport=httpx.MockTransport(handler),
            resolver=public_resolver,
        ),
        ResearchResponseCache(ResponseCache(tmp_path, ttl_seconds=60)),
        rate_interval_seconds=0,
    )
    async def fetch_twice():
        return (
            await provider.fetch("https://public.example/source"),
            await provider.fetch("https://public.example/source"),
        )

    first, second = asyncio.run(fetch_twice())
    assert first.content == second.content == "cached source content"
    assert attempts == 1


def test_search_providers_parse_mocked_results(tmp_path):
    async def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/search" and request.url.host == "api.tavily.com":
            payload = {
                "results": [
                    {
                        "title": "Tavily result",
                        "url": "https://reuters.com/company",
                        "content": "Company evidence",
                    }
                ]
            }
            return httpx.Response(
                200,
                headers={"content-type": "application/json"},
                json=payload,
            )
        if request.url.host == "html.duckduckgo.com":
            return httpx.Response(
                200,
                headers={"content-type": "text/html"},
                text=(
                    '<a class="result__a" href="https://reuters.com/ddg">DDG title</a>'
                    '<a class="result__snippet">DDG evidence</a>'
                ),
            )
        if request.url.host == "news.google.com":
            return httpx.Response(
                200,
                headers={"content-type": "application/rss+xml"},
                text=(
                    "<rss><channel><item><title>News title</title>"
                    "<link>https://news.example/story</link>"
                    "<description>News evidence</description>"
                    "<pubDate>Wed, 01 Jan 2025 00:00:00 GMT</pubDate>"
                    "</item></channel></rss>"
                ),
            )
        if request.url.host == "en.wikipedia.org":
            return httpx.Response(
                200,
                headers={"content-type": "application/json"},
                json={
                    "query": {
                        "search": [
                            {"title": "Acme", "snippet": "<span>Wiki evidence</span>"}
                        ]
                    }
                },
            )
        if request.url.host == "www.wikidata.org":
            return httpx.Response(
                200,
                headers={"content-type": "application/json"},
                json={
                    "search": [
                        {
                            "id": "Q42",
                            "label": "Acme",
                            "description": "Wikidata evidence",
                        }
                    ]
                },
            )
        if request.url.path == "/files/company_tickers.json":
            return httpx.Response(
                200,
                headers={"content-type": "application/json"},
                json={"0": {"cik_str": 1, "ticker": "ACM", "title": "Acme Corp"}},
            )
        if request.url.path == "/submissions/CIK0000000001.json":
            return httpx.Response(
                200,
                headers={"content-type": "application/json"},
                json={
                    "filings": {
                        "recent": {
                            "form": ["10-K"],
                            "accessionNumber": ["0000000001-25-000001"],
                            "filingDate": ["2025-01-02"],
                            "primaryDocument": ["annual.html"],
                        }
                    }
                },
            )
        raise AssertionError(f"Unexpected mocked URL: {request.url}")

    cache = ResearchResponseCache(ResponseCache(tmp_path, enabled=False))
    http = SafeHttpClient(
        transport=httpx.MockTransport(handler),
        resolver=public_resolver,
        max_response_bytes=20_000,
    )

    async def search_all():
        tavily = TavilyProvider(http, cache, api_key="test-key", rate_interval_seconds=0)
        duckduckgo = DuckDuckGoProvider(http, cache, rate_interval_seconds=0)
        news = NewsRssProvider(http, cache, rate_interval_seconds=0)
        wikipedia = WikipediaProvider(http, cache, rate_interval_seconds=0)
        wikidata = WikidataProvider(http, cache, rate_interval_seconds=0)
        sec = SecEdgarProvider(
            http,
            cache,
            user_agent="TestResearch/1.0 contact@example.com",
            rate_interval_seconds=0,
        )
        return (
            await tavily.search("Acme", 2),
            await duckduckgo.search("Acme", 2),
            await news.search("Acme", 2),
            await wikipedia.search("Acme", 2),
            await wikidata.search("Acme", 2),
            await sec.search("Acme Corp revenue", 2),
        )

    tavily, duckduckgo, news, wikipedia, wikidata, sec = asyncio.run(search_all())
    assert tavily[0].title == "Tavily result"
    assert duckduckgo[0].content == "DDG evidence"
    assert news[0].source_type == "news"
    assert news[0].publication_date == "Wed, 01 Jan 2025 00:00:00 GMT"
    assert wikipedia[0].content == "Wiki evidence"
    assert wikidata[0].url == "https://www.wikidata.org/wiki/Q42"
    assert sec[0].source_type == "regulatory_filing"
    assert sec[0].publication_date == "2025-01-02"


def test_provider_router_skips_unconfigured_and_falls_back():
    unavailable = SearchProvider(configured=False)
    broken = SearchProvider(error=ResearchProviderError("offline"))
    working_result = ResearchProviderResult(
        title="Result",
        url="https://example.com",
        content="Evidence",
        source_type="other",
        retrieved_at="2025-01-01T00:00:00Z",
    )
    working = SearchProvider(results=[working_result])
    router = ResearchProviderRouter(
        {"unavailable": unavailable, "broken": broken, "working": working},
        ["unavailable", "broken", "working"],
    )
    results = asyncio.run(router.search("query", 3))
    assert results == [working_result]
    assert unavailable.calls == 0
    assert working.calls == 1


def test_provider_router_reports_all_provider_errors():
    provider = SearchProvider(error=ResearchProviderError("offline"))
    router = ResearchProviderRouter({"broken": provider}, ["broken"])
    with pytest.raises(ResearchProviderUnavailable, match="broken: offline"):
        asyncio.run(router.search("query", 3))


def test_research_provider_factory_skips_optional_credentials():
    settings = Settings(
        tavily_api_key=None,
        sec_user_agent=None,
        research_cache_enabled=False,
    )
    providers = build_research_providers(settings)
    assert providers["tavily"].configured is False
    assert providers["sec_edgar"].configured is False
    assert providers["duckduckgo"].configured is True


def test_source_classification_and_credibility_use_primary_context():
    assert (
        classify_source_type("https://www.sec.gov/Archives/filing")
        == "regulatory_filing"
    )
    assert (
        classify_source_type(
            "https://acme.example/investors",
            entity="Acme",
        )
        == "company_website"
    )
    rating, reason = assess_credibility(
        "company_website",
        None,
        primary_for_claim=True,
        claim_category="market",
    )
    assert rating == "low"
    assert "not independent market evidence" in reason
    rating, _ = assess_credibility(
        "regulatory_filing",
        None,
        primary_for_claim=True,
        claim_category="financials",
    )
    assert rating == "high"


def test_news_credibility_is_downgraded_when_stale():
    from datetime import datetime, timezone

    rating, reason = assess_credibility(
        "news",
        "2020-01-01",
        primary_for_claim=False,
        claim_category="traction",
        now=datetime(2025, 1, 1, tzinfo=timezone.utc),
    )
    assert rating == "low"
    assert "recency window" in reason


def test_nonstandard_ports_are_blocked():
    client = SafeHttpClient(resolver=public_resolver)
    with pytest.raises(UnsafeUrlError, match="Non-standard"):
        asyncio.run(client.request("https://public.example:8443/"))


def test_source_url_length_is_bounded():
    client = SafeHttpClient(resolver=public_resolver)
    with pytest.raises(UnsafeUrlError, match="2048 characters"):
        asyncio.run(client.request(f"https://public.example/{'a' * 2048}"))

