import asyncio
import ipaddress
import socket
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

import httpx


class UnsafeUrlError(ValueError):
    """A URL resolves to a non-public address or uses an unsupported scheme."""


class FetchError(RuntimeError):
    """An HTTP fetch failed validation or could not be completed."""


class TemporaryFetchError(FetchError):
    """A temporary HTTP fetch failure eligible for retry."""


@dataclass(frozen=True)
class FetchedPage:
    url: str
    title: str
    content: str
    raw_text: str
    content_type: str


async def _resolve_host(host: str, port: int) -> list[str]:
    records = await asyncio.to_thread(
        socket.getaddrinfo,
        host,
        port,
        type=socket.SOCK_STREAM,
    )
    return list(dict.fromkeys(record[4][0] for record in records))


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.title_parts: list[str] = []
        self._in_title = False
        self._ignored_depth = 0

    def handle_starttag(self, tag: str, _attrs: list[tuple[str, str | None]]) -> None:
        del _attrs
        if tag in {"script", "style", "noscript", "svg"}:
            self._ignored_depth += 1
        if tag == "title":
            self._in_title = True

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style", "noscript", "svg"} and self._ignored_depth:
            self._ignored_depth -= 1
        if tag == "title":
            self._in_title = False

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self.title_parts.append(data)
        if not self._ignored_depth and data.strip():
            self.parts.append(data.strip())


class SafeHttpClient:
    """Bounded HTTP fetcher with public-address validation at each redirect."""

    def __init__(
        self,
        timeout_seconds: float = 10.0,
        max_response_bytes: int = 1_000_000,
        max_redirects: int = 4,
        transport: httpx.AsyncBaseTransport | None = None,
        resolver: Callable[[str, int], Awaitable[list[str]]] = _resolve_host,
    ) -> None:
        self.timeout_seconds = timeout_seconds
        self.max_response_bytes = max(1, max_response_bytes)
        self.max_redirects = max(0, max_redirects)
        self.transport = transport
        self.resolver = resolver

    async def _validate_public_url(self, url: str) -> list[str]:
        try:
            if len(url) > 2048:
                raise UnsafeUrlError("Source URLs longer than 2048 characters are blocked.")
            parsed = urlsplit(url)
            if (
                parsed.scheme.lower() not in {"http", "https"}
                or not parsed.hostname
                or parsed.username is not None
                or parsed.password is not None
            ):
                raise UnsafeUrlError("Only public HTTP and HTTPS URLs are allowed.")
            port = parsed.port or (443 if parsed.scheme.lower() == "https" else 80)
            expected_port = 443 if parsed.scheme.lower() == "https" else 80
            if port != expected_port:
                raise UnsafeUrlError("Non-standard HTTP and HTTPS ports are blocked.")
            addresses = await asyncio.wait_for(
                self.resolver(parsed.hostname, port),
                timeout=self.timeout_seconds,
            )
        except UnsafeUrlError:
            raise
        except (ValueError, OSError, asyncio.TimeoutError) as exc:
            raise UnsafeUrlError("The source host could not be safely resolved.") from exc

        if not addresses:
            raise UnsafeUrlError("The source host returned no IP addresses.")
        for address in addresses:
            try:
                ip = ipaddress.ip_address(address)
            except ValueError as exc:
                raise UnsafeUrlError("The source host returned an invalid IP address.") from exc
            if not ip.is_global:
                raise UnsafeUrlError("Private, loopback, and link-local addresses are blocked.")
        return addresses

    async def request(
        self,
        url: str,
        *,
        method: str = "GET",
        headers: Mapping[str, str] | None = None,
        json_body: dict | None = None,
        max_response_bytes: int | None = None,
        allowed_content_types: set[str] | None = None,
    ) -> FetchedPage:
        requested_limit = (
            self.max_response_bytes
            if max_response_bytes is None
            else max_response_bytes
        )
        limit = min(max(1, requested_limit), self.max_response_bytes)
        current_url = url
        request_headers = {"User-Agent": "InvestmentIntelligence/0.1"}
        request_headers.update(headers or {})
        allowed = allowed_content_types or {
            "text/html",
            "application/xhtml+xml",
            "text/plain",
            "application/json",
            "application/ld+json",
            "application/xml",
            "text/xml",
            "application/rss+xml",
            "application/atom+xml",
            "application/sparql-results+json",
        }

        async with httpx.AsyncClient(
            timeout=httpx.Timeout(self.timeout_seconds),
            follow_redirects=False,
            trust_env=False,
            transport=self.transport,
        ) as client:
            for redirect_count in range(self.max_redirects + 1):
                addresses = await self._validate_public_url(current_url)
                try:
                    if self.transport is None:
                        parsed_url = urlsplit(current_url)
                        original_host = parsed_url.hostname or ""
                        request_url = httpx.URL(current_url).copy_with(
                            host=addresses[0]
                        )
                        request = client.build_request(
                            method,
                            request_url,
                            headers=request_headers,
                            json=json_body,
                        )
                        ascii_host = original_host.encode("idna").decode("ascii")
                        host_header = (
                            f"[{ascii_host}]"
                            if ":" in ascii_host
                            else ascii_host
                        )
                        request.headers["Host"] = host_header
                        request.headers["Connection"] = "close"
                        if parsed_url.scheme.lower() == "https":
                            request.extensions["sni_hostname"] = ascii_host
                    else:
                        request = client.build_request(
                            method,
                            current_url,
                            headers=request_headers,
                            json=json_body,
                        )
                    response = await client.send(
                        request,
                        stream=True,
                        follow_redirects=False,
                    )
                    try:
                        if response.status_code in {301, 302, 303, 307, 308}:
                            location = response.headers.get("location")
                            if not location or redirect_count >= self.max_redirects:
                                raise FetchError("The source exceeded the redirect limit.")
                            if method.upper() != "GET":
                                raise FetchError("Redirects for non-GET requests are blocked.")
                            current_url = urljoin(current_url, location)
                            continue

                        response.raise_for_status()
                        content_type = (
                            response.headers.get("content-type", "")
                            .split(";", maxsplit=1)[0]
                            .strip()
                            .lower()
                        )
                        if content_type not in allowed:
                            raise FetchError(
                                f"Unsupported source content type: {content_type or 'unknown'}."
                            )
                        declared_size = response.headers.get("content-length")
                        if declared_size:
                            try:
                                size = int(declared_size)
                            except ValueError as exc:
                                raise FetchError(
                                    "The source declared an invalid response size."
                                ) from exc
                            if size < 0 or size > limit:
                                raise FetchError("The source response exceeded the size limit.")

                        body = bytearray()
                        async for chunk in response.aiter_bytes():
                            body.extend(chunk)
                            if len(body) > limit:
                                raise FetchError("The source response exceeded the size limit.")
                        try:
                            encoding = response.encoding or "utf-8"
                        except LookupError:
                            encoding = "utf-8"
                        raw_text = bytes(body).decode(encoding, errors="replace")
                        title, content = _extract_page_content(raw_text, content_type)
                        return FetchedPage(
                            url=current_url,
                            title=title,
                            content=content,
                            raw_text=raw_text,
                            content_type=content_type,
                        )
                    finally:
                        await response.aclose()
                except (httpx.TimeoutException, httpx.TransportError) as exc:
                    raise TemporaryFetchError(
                        "The source request timed out or failed."
                    ) from exc
                except httpx.HTTPStatusError as exc:
                    status_code = exc.response.status_code
                    if status_code == 429 or status_code >= 500:
                        raise TemporaryFetchError(
                            f"The source temporarily failed with HTTP {status_code}."
                        ) from exc
                    raise FetchError(
                        f"The source rejected the request with HTTP {status_code}."
                    ) from exc

        raise FetchError("The source could not be retrieved.")


def _extract_page_content(raw_text: str, content_type: str) -> tuple[str, str]:
    if "html" not in content_type:
        return "", raw_text.strip()
    parser = _TextExtractor()
    parser.feed(raw_text)
    title = " ".join(" ".join(parser.title_parts).split())
    content = " ".join(" ".join(parser.parts).split())
    return title, content
