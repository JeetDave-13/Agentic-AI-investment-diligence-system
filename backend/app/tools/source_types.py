import re
from urllib.parse import urlsplit

from app.schemas.research import SourceType

_NEWS_DOMAINS = {
    "apnews.com",
    "bbc.com",
    "bloomberg.com",
    "ft.com",
    "reuters.com",
    "techcrunch.com",
    "wsj.com",
}
_INDUSTRY_DOMAINS = {
    "gartner.com",
    "grandviewresearch.com",
    "idc.com",
    "mckinsey.com",
    "statista.com",
}
_BLOG_DOMAINS = {"medium.com", "reddit.com", "substack.com"}


def _host(url: str) -> str:
    return (urlsplit(url).hostname or "").lower().removeprefix("www.").rstrip(".")


def _is_domain_or_subdomain(host: str, domain: str) -> bool:
    return host == domain or host.endswith(f".{domain}")


def _normalized_words(value: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", value.casefold()))


def classify_source_type(
    url: str,
    *,
    entity: str | None = None,
    provider_hint: SourceType | None = None,
) -> SourceType:
    host = _host(url)
    if _is_domain_or_subdomain(host, "sec.gov"):
        return "regulatory_filing"
    if host.endswith(".gov") or host.endswith(".gov.uk") or host.endswith(".gc.ca"):
        return "government"
    if any(
        _is_domain_or_subdomain(host, domain)
        for domain in ("patents.google.com", "patentsview.org")
    ):
        return "patent_database"
    if any(
        _is_domain_or_subdomain(host, domain)
        for domain in ("wikipedia.org", "wikidata.org")
    ):
        return "encyclopedia"
    if host in _NEWS_DOMAINS or any(host.endswith(f".{domain}") for domain in _NEWS_DOMAINS):
        return "news"
    if host in _INDUSTRY_DOMAINS or any(
        host.endswith(f".{domain}") for domain in _INDUSTRY_DOMAINS
    ):
        return "industry_report"
    if host in _BLOG_DOMAINS or any(
        host.endswith(f".{domain}") for domain in _BLOG_DOMAINS
    ):
        return "blog_or_forum"
    if entity:
        host_words = _normalized_words(host.replace(".", " "))
        entity_words = _normalized_words(entity) - {
            "co",
            "company",
            "corp",
            "corporation",
            "inc",
            "limited",
            "llc",
            "ltd",
            "plc",
        }
        if host_words and entity_words and host_words.intersection(entity_words):
            return "company_website"
    return provider_hint or "other"
