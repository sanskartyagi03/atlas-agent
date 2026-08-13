"""Pydantic schemas for domain objects: search, scraping, evidence, and execution metadata."""

from datetime import UTC, datetime

from pydantic import BaseModel, Field


class SearchResult(BaseModel):
    """Normalized output from web search tools."""

    title: str
    url: str
    snippet: str | None = None
    source_domain: str


class ScrapedDocument(BaseModel):
    """Output from web scraping agent with explicit usability and extraction flags."""

    url: str
    title: str | None = None
    domain: str
    text: str
    retrieved_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    word_count: int = 0
    http_success: bool = True
    extraction_success: bool = True
    usable: bool = True
    success: bool = (
        True  # Redefined: True ONLY if http_success AND extraction_success AND text.strip()
    )
    error: str | None = None


class EvidenceItem(BaseModel):
    """Structured evidence item extracted from verified web content."""

    claim: str
    source_url: str
    source_title: str | None = None
    quote_or_excerpt: str
    confidence: float = Field(ge=0.0, le=1.0, default=1.0)
    retrieved_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class ExecutionBudget(BaseModel):
    """Defines strict limits on resource consumption to prevent runaway loops."""

    max_iterations: int = 15
    max_llm_calls: int = 25
    max_search_queries: int = 10
    max_scraped_pages: int = 20
    max_total_runtime_seconds: int = 180


class ExecutionMetadata(BaseModel):
    """Summary of resource consumption and execution performance."""

    iterations: int = 0
    llm_calls: int = 0
    search_queries: int = 0
    pages_scraped: int = 0
    execution_time_seconds: float = 0.0
    termination_reason: str = "VALIDATED"
    completed: bool = True
