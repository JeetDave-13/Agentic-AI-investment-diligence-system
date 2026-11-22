import json
from datetime import datetime, timezone
from html.parser import HTMLParser
from urllib.parse import parse_qs, quote, urlencode, urlsplit

from app.schemas.research import ResearchProviderResult
from app.tools.base_provider import BaseResearchProvider
from app.tools.research_provider import ResearchProviderError
from app.tools.source_types import classify_source_type


class TavilyProvider(BaseResearchProvider):
    name = "tavily"

    def __init__(self, *args, api_key: str | None, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.api_key = api_key
        self.configured = bool(api_key)

    async def search(self, query: str, max_results: int) -> list[ResearchProviderResult]:
        if not self.configured or not self.api_key:
            return []
        return await self._cached_search(
            query,
            max_results,
            lambda: self._search_uncached(query, max_results),
        )

    async def _search_uncached(
        self,
        query: str,
        max_results: int,
    ) -> list[ResearchProviderResult]:
        async def request():
            await self._rate_limit()
            return await self.http.request(
                "https://api.tavily.com/search",
                method="POST",
                headers={"Content-Type": "application/json"},
                json_body={
                    "api_key": self.api_key,
                    "query": query,
                    "max_results": max_results,
                    "include_answer": False,
                },
            )

        page = await self._retry(request)
        try:
            payload = json.loads(page.raw_text)
            results = payload.get("results", [])
            if not isinstance(results, list):
                raise ValueError("results must be a list")
        except (json.JSONDecodeError, AttributeError, ValueError) as exc:
            raise ResearchProviderError("Tavily returned an invalid response.") from exc

        return [
            ResearchProviderResult(
                title=str(result.get("title") or result.get("url") or "Untitled"),
                url=str(result["url"]),
                content=str(result.get("content") or ""),
                source_type=classify_source_type(str(result["url"])),
                publication_date=result.get("published_date"),
                retrieved_at=datetime.now(timezone.utc),
            )
            for result in results[:max_results]
            if isinstance(result, dict) and isinstance(result.get("url"), str)
        ]


class _DuckDuckGoParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.results: list[dict[str, str]] = []
        self._active: str | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = dict(attrs)
        classes = set((values.get("class") or "").split())
        if tag == "a" and "result__a" in classes:
            self.results.append(
                {"url": values.get("href") or "", "title": ""}
            )
            self._active = "title"
        elif "result__snippet" in classes:
            if not self.results:
                self.results.append({"url": "", "title": ""})
            self.results[-1]["content"] = ""
            self._active = "content"

    def handle_endtag(self, tag: str) -> None:
        if tag in {"a", "div", "td"}:
            self._active = None

    def handle_data(self, data: str) -> None:
        if self._active and self.results:
            key = self._active
            self.results[-1][key] = self.results[-1].get(key, "") + data.strip() + " "


class DuckDuckGoProvider(BaseResearchProvider):
    name = "duckduckgo"
    configured = True

    async def search(self, query: str, max_results: int) -> list[ResearchProviderResult]:
        return await self._cached_search(
            query,
            max_results,
            lambda: self._search_uncached(query, max_results),
        )

    async def _search_uncached(
        self,
        query: str,
        max_results: int,
    ) -> list[ResearchProviderResult]:
        url = f"https://html.duckduckgo.com/html/?{urlencode({'q': query})}"

        async def request():
            await self._rate_limit()
            return await self.http.request(url)

        page = await self._retry(request)
        parser = _DuckDuckGoParser()
        parser.feed(page.raw_text)
        now = datetime.now(timezone.utc)
        results: list[ResearchProviderResult] = []
        for item in parser.results:
            result_url = _unwrap_duckduckgo_url(item["url"])
            if not result_url or not item.get("title", "").strip():
                continue
            results.append(
                ResearchProviderResult(
                    title=" ".join(item["title"].split()),
                    url=result_url,
                    content=" ".join(item.get("content", "").split()),
                    source_type=classify_source_type(result_url),
                    retrieved_at=now,
                )
            )
            if len(results) >= max_results:
                break
        return results


class WikipediaProvider(BaseResearchProvider):
    name = "wikipedia"
    source_hint = "encyclopedia"

    async def search(self, query: str, max_results: int) -> list[ResearchProviderResult]:
        return await self._cached_search(
            query,
            max_results,
            lambda: self._search_uncached(query, max_results),
        )

    async def _search_uncached(
        self,
        query: str,
        max_results: int,
    ) -> list[ResearchProviderResult]:
        url = "https://en.wikipedia.org/w/api.php?" + urlencode(
            {
                "action": "query",
                "list": "search",
                "srsearch": query,
                "format": "json",
                "utf8": "1",
                "srlimit": max_results,
            }
        )

        async def request():
            await self._rate_limit()
            return await self.http.request(url)

        page = await self._retry(request)
        try:
            items = json.loads(page.raw_text)["query"]["search"]
        except (json.JSONDecodeError, KeyError, TypeError) as exc:
            raise ResearchProviderError("Wikipedia returned an invalid response.") from exc
        now = datetime.now(timezone.utc)
        return [
            ResearchProviderResult(
                title=item["title"],
                url=f"https://en.wikipedia.org/wiki/{quote(item['title'].replace(' ', '_'), safe='')}",
                content=_strip_html(item.get("snippet", "")),
                source_type="encyclopedia",
                retrieved_at=now,
            )
            for item in items[:max_results]
            if isinstance(item, dict) and isinstance(item.get("title"), str)
        ]


class WikidataProvider(BaseResearchProvider):
    name = "wikidata"
    source_hint = "encyclopedia"

    async def search(self, query: str, max_results: int) -> list[ResearchProviderResult]:
        return await self._cached_search(
            query,
            max_results,
            lambda: self._search_uncached(query, max_results),
        )

    async def _search_uncached(
        self,
        query: str,
        max_results: int,
    ) -> list[ResearchProviderResult]:
        url = "https://www.wikidata.org/w/api.php?" + urlencode(
            {
                "action": "wbsearchentities",
                "search": query,
                "language": "en",
                "format": "json",
                "limit": max_results,
            }
        )

        async def request():
            await self._rate_limit()
            return await self.http.request(url)

        page = await self._retry(request)
        try:
            items = json.loads(page.raw_text)["search"]
        except (json.JSONDecodeError, KeyError, TypeError) as exc:
            raise ResearchProviderError("Wikidata returned an invalid response.") from exc
        now = datetime.now(timezone.utc)
        return [
            ResearchProviderResult(
                title=item.get("label") or item["id"],
                url=f"https://www.wikidata.org/wiki/{item['id']}",
                content=item.get("description", ""),
                source_type="encyclopedia",
                retrieved_at=now,
            )
            for item in items[:max_results]
            if isinstance(item, dict) and isinstance(item.get("id"), str)
        ]


class _RssParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.items: list[dict[str, str]] = []
        self._active_tag: str | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        if tag == "item":
            self.items.append({})
        elif tag == "entry":
            self.items.append({})
        elif tag == "link" and self.items:
            values = dict(attrs)
            href = values.get("href")
            if href:
                self.items[-1]["link"] = href
            else:
                self._active_tag = "link"
        elif tag in {"title", "link", "description", "pubdate", "published", "updated"}:
            self._active_tag = tag

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag == self._active_tag:
            self._active_tag = None

    def handle_data(self, data: str) -> None:
        if self.items and self._active_tag:
            key = self._active_tag
            self.items[-1][key] = self.items[-1].get(key, "") + data.strip() + " "


class NewsRssProvider(BaseResearchProvider):
    name = "news_rss"
    source_hint = "news"

    async def search(self, query: str, max_results: int) -> list[ResearchProviderResult]:
        return await self._cached_search(
            query,
            max_results,
            lambda: self._search_uncached(query, max_results),
        )

    async def _search_uncached(
        self,
        query: str,
        max_results: int,
    ) -> list[ResearchProviderResult]:
        url = "https://news.google.com/rss/search?" + urlencode(
            {"q": query, "hl": "en-US", "gl": "US", "ceid": "US:en"}
        )

        async def request():
            await self._rate_limit()
            return await self.http.request(url)

        page = await self._retry(request)
        parser = _RssParser()
        parser.feed(page.raw_text)
        now = datetime.now(timezone.utc)
        return [
            ResearchProviderResult(
                title=" ".join(item.get("title", "").split()),
                url=item["link"].strip(),
                content=" ".join(item.get("description", "").split()),
                source_type=classify_source_type(
                    item["link"].strip(),
                    provider_hint=self.source_hint,
                ),
                publication_date=(
                    (item.get("pubdate") or item.get("published") or item.get("updated") or "")
                    .strip()
                    or None
                ),
                retrieved_at=now,
            )
            for item in parser.items[:max_results]
            if item.get("link", "").strip() and item.get("title", "").strip()
        ]


def _unwrap_duckduckgo_url(url: str) -> str:
    if not url:
        return ""
    parsed = urlsplit(url)
    if parsed.hostname and parsed.hostname.endswith("duckduckgo.com"):
        target = parse_qs(parsed.query).get("uddg", [""])[0]
        if target:
            return target
    return url if parsed.scheme in {"http", "https"} and parsed.hostname else ""


def _strip_html(value: str) -> str:
    parser = _PlainTextParser()
    parser.feed(value)
    return " ".join(" ".join(parser.parts).split())


class _PlainTextParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []

    def handle_data(self, data: str) -> None:
        self.parts.append(data)
