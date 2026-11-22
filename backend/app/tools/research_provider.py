from abc import ABC, abstractmethod

from app.schemas.research import ResearchProviderResult


class ResearchProviderError(RuntimeError):
    """A source provider failed to complete a research request."""


class ResearchProviderUnavailable(ResearchProviderError):
    """A source provider is not configured or could not be reached."""


class TemporaryResearchProviderError(ResearchProviderError):
    """A temporary source-provider error eligible for retry."""


class ResearchProvider(ABC):
    name: str
    configured: bool = True

    @abstractmethod
    async def search(
        self,
        query: str,
        max_results: int,
    ) -> list[ResearchProviderResult]:
        """Return source references for a query."""

    @abstractmethod
    async def fetch(self, url: str) -> ResearchProviderResult:
        """Retrieve and return content from one source URL."""
