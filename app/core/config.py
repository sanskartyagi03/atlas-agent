"""Application configuration settings for Atlas Agent."""

from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.core.constants import (
    DEFAULT_MAX_ITERATIONS,
    DEFAULT_MAX_LLM_CALLS,
    DEFAULT_MAX_SCRAPED_PAGES,
    DEFAULT_MAX_SEARCH_QUERIES,
    DEFAULT_REQUEST_TIMEOUT,
    DEFAULT_WORKFLOW_TIMEOUT,
)


class Settings(BaseSettings):
    """Global system configuration loaded from environment variables."""

    app_env: str = Field(default="development", alias="APP_ENV")
    log_level: str = Field(default="INFO", alias="LOG_LEVEL")

    # LLM Settings
    llm_provider: str = Field(default="mock", alias="LLM_PROVIDER")
    llm_api_key: str = Field(default="", alias="LLM_API_KEY")
    llm_model: str = Field(default="gemini-2.5-flash", alias="LLM_MODEL")
    llm_base_url: str = Field(default="", alias="LLM_BASE_URL")

    # Search Settings
    search_provider: str = Field(default="mock", alias="SEARCH_PROVIDER")
    search_api_key: str = Field(default="", alias="SEARCH_API_KEY")

    # Guard & Budget Settings
    max_iterations: int = Field(default=DEFAULT_MAX_ITERATIONS, alias="MAX_ITERATIONS")
    max_llm_calls: int = Field(default=DEFAULT_MAX_LLM_CALLS, alias="MAX_LLM_CALLS")
    max_search_queries: int = Field(default=DEFAULT_MAX_SEARCH_QUERIES, alias="MAX_SEARCH_QUERIES")
    max_scraped_pages: int = Field(default=DEFAULT_MAX_SCRAPED_PAGES, alias="MAX_SCRAPED_PAGES")

    request_timeout_seconds: float = Field(
        default=DEFAULT_REQUEST_TIMEOUT, alias="REQUEST_TIMEOUT_SECONDS"
    )
    workflow_timeout_seconds: int = Field(
        default=DEFAULT_WORKFLOW_TIMEOUT, alias="WORKFLOW_TIMEOUT_SECONDS"
    )

    model_config = SettingsConfigDict(
        env_file=str(Path(__file__).resolve().parents[2] / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()
