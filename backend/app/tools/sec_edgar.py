import json
import re
from datetime import datetime, timezone
from urllib.parse import quote

from app.schemas.research import ResearchProviderResult
from app.tools.base_provider import BaseResearchProvider
from app.tools.research_provider import ResearchProviderError
from app.tools.source_types import classify_source_type


class SecEdgarProvider(BaseResearchProvider):
    name = "sec_edgar"
    source_hint = "regulatory_filing"

    def __init__(self, *args, user_agent: str | None, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.user_agent = user_agent.strip() if user_agent else ""
        self.configured = bool(self.user_agent)

    @property
    def headers(self) -> dict[str, str]:
        if not self.user_agent:
            return {}
        return {"User-Agent": self.user_agent, "Accept-Encoding": "gzip, deflate"}

    async def search(self, query: str, max_results: int) -> list[ResearchProviderResult]:
        if not self.configured:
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
        async def ticker_request():
            return await self._get_page("https://www.sec.gov/files/company_tickers.json")

        ticker_page = await self._retry(ticker_request)
        try:
            companies = json.loads(ticker_page.raw_text)
        except json.JSONDecodeError as exc:
            raise ResearchProviderError("SEC company ticker data was invalid.") from exc

        normalized_query = _normalize(query)
        matches = [
            item
            for item in companies.values()
            if isinstance(item, dict)
            and item.get("title")
            and _normalize(str(item["title"])) in normalized_query
        ]
        if not matches:
            return []
        company = max(matches, key=lambda item: len(_normalize(str(item["title"]))))
        cik = int(company["cik_str"])

        async def submissions_request():
            return await self._get_page(
                f"https://data.sec.gov/submissions/CIK{cik:010d}.json"
            )

        submissions_page = await self._retry(submissions_request)
        try:
            filings = json.loads(submissions_page.raw_text)["filings"]["recent"]
        except (json.JSONDecodeError, KeyError, TypeError) as exc:
            raise ResearchProviderError("SEC filing data was invalid.") from exc

        now = datetime.now(timezone.utc)
        results: list[ResearchProviderResult] = []
        forms = filings.get("form", [])
        accession_numbers = filings.get("accessionNumber", [])
        dates = filings.get("filingDate", [])
        documents = filings.get("primaryDocument", [])
        for index, form in enumerate(forms):
            if form not in {"10-K", "10-Q", "8-K", "20-F", "6-K"}:
                continue
            if index >= len(accession_numbers) or index >= len(documents):
                continue
            accession = accession_numbers[index]
            document = documents[index]
            filing_date = dates[index] if index < len(dates) else None
            accession_path = str(accession).replace("-", "")
            url = (
                f"https://www.sec.gov/Archives/edgar/data/{cik}/"
                f"{accession_path}/{quote(str(document), safe='')}"
            )
            results.append(
                ResearchProviderResult(
                    title=f"{company['title']} {form} filing ({filing_date or 'undated'})",
                    url=url,
                    content=(
                        f"SEC {form} filing for {company['title']}; "
                        f"filed {filing_date or 'on an unknown date'}."
                    ),
                    source_type=classify_source_type(url),
                    publication_date=filing_date,
                    retrieved_at=now,
                )
            )
            if len(results) >= max_results:
                break
        return results


def _normalize(value: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9]+", " ", value.casefold()).split())
