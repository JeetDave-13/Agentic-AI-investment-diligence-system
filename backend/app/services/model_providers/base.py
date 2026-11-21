from abc import ABC, abstractmethod
from dataclasses import dataclass


class ProviderError(Exception):
    """Base error returned by a model provider."""


class TemporaryProviderError(ProviderError):
    """Temporary provider failure that may succeed after retry."""


class RateLimitError(TemporaryProviderError):
    """Provider request was temporarily rate limited."""


class InvalidCredentialsError(ProviderError):
    """Provider credentials are missing or rejected."""


class ModelUnavailableError(ProviderError):
    """The requested model is unavailable."""


@dataclass(frozen=True)
class ProviderResponse:
    text: str
    provider: str
    model: str


class BaseModelProvider(ABC):
    name: str

    @property
    @abstractmethod
    def model(self) -> str:
        """Return the configured model name."""

    @abstractmethod
    async def generate(
        self,
        prompt: str,
        system_prompt: str | None = None,
        temperature: float = 0.0,
        response_format: dict | None = None,
    ) -> ProviderResponse:
        """Generate normalized provider output."""
