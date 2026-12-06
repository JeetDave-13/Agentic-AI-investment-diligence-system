from functools import lru_cache
from pathlib import Path
from pydantic import Field, field_validator

from pydantic_settings import BaseSettings, SettingsConfigDict
from app.core.verification_config import VerificationConfig


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_nested_delimiter="__",
        extra="ignore",
    )

    app_name: str = "Investment Intelligence API"
    app_version: str = "0.1.0"
    app_env: str = "development"
    log_level: str = "INFO"
    database_url: str = "sqlite:///../data/investment_intelligence.db"
    upload_dir: Path = Path("../data/uploads")
    max_upload_mb: int = 25
    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]
    debug: bool = False

    llm_provider: str = "ollama"
    llm_fallback_providers: list[str] = ["groq", "ollama"]
    gemini_api_key: str | None = None
    gemini_model: str = "gemini-2.0-flash"
    groq_api_key: str | None = None
    groq_model: str = "llama-3.3-70b-versatile"
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "llama3.2"
    anthropic_api_key: str | None = None
    openai_api_key: str | None = None
    google_api_key: str | None = None
    chroma_persist_dir: Path = Path("../data/chroma")
    model_cache_enabled: bool = True
    model_cache_directory: Path = Path("../data/cache/llm")
    model_cache_ttl: int = 86400
    research_cache_enabled: bool = True
    research_cache_directory: Path = Path("../data/cache/research")
    research_cache_ttl: int = 86400
    tavily_api_key: str | None = None
    sec_user_agent: str | None = None
    research_max_concurrency: int = 4
    research_max_tasks_per_analysis: int = 100
    research_max_analysis_time_seconds: int = 300
    research_task_timeout_seconds: int = 45
    research_max_queries_per_task: int = 4
    research_max_fetches_per_task: int = 6
    research_max_model_calls_per_task: int = 1
    research_max_results_per_query: int = 5
    research_max_response_bytes: int = 1_000_000
    research_max_redirects: int = 4
    research_retry_count: int = 2
    research_rate_limit_seconds: float = 1.0
    sec_min_request_interval_seconds: float = 0.11
    verification: VerificationConfig = Field(default_factory=VerificationConfig)
    research_provider_order: list[str] = [
        "sec_edgar",
        "tavily",
        "duckduckgo",
        "news_rss",
        "wikidata",
        "wikipedia",
    ]

    @field_validator("llm_fallback_providers", mode="before")
    @classmethod
    def parse_fallback_providers(cls, value: object) -> list[str]:
        if value is None:
            return []
        if isinstance(value, str):
            return [item.strip() for item in value.split(",") if item.strip()]
        return list(value)

    @field_validator("research_provider_order", mode="before")
    @classmethod
    def parse_research_provider_order(cls, value: object) -> list[str]:
        if value is None:
            return []
        if isinstance(value, str):
            return [item.strip() for item in value.split(",") if item.strip()]
        return list(value)

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024


@lru_cache
def get_settings() -> Settings:
    return Settings()
