"""Scraper Provider interface and safe HTTP / Mock implementations."""

from datetime import UTC, datetime
from typing import Protocol, runtime_checkable
from urllib.parse import urlparse

import httpx
import trafilatura
from bs4 import BeautifulSoup

from app.core.config import settings
from app.core.constants import MAX_RESPONSE_SIZE_BYTES
from app.core.logging import logger
from app.exceptions.errors import SSRFValidationError
from app.schemas.agent import ScrapedDocument
from app.tools.url_utils import normalize_url, validate_url_safety


@runtime_checkable
class ScraperProvider(Protocol):
    """Protocol for web scraper implementations."""

    async def scrape(self, url: str) -> ScrapedDocument:
        """Fetches and extracts text from a target URL."""
        ...


class RealWebScraper(ScraperProvider):
    """Safe HTTP scraper equipped with SSRF guards, size limits, and text extraction."""

    def __init__(self, timeout_seconds: float = 0.0) -> None:
        self.timeout = timeout_seconds or settings.request_timeout_seconds

    async def scrape(self, url: str) -> ScrapedDocument:
        """Fetches page text safely, enforcing SSRF checks, size limits, and parsing."""
        canonical_url = normalize_url(url)
        domain = urlparse(canonical_url).netloc or "unknown"

        logger.info("scraping_url", url=canonical_url)

        # Pre-flight SSRF Validation
        try:
            validate_url_safety(canonical_url)
        except SSRFValidationError as ssrf_err:
            logger.warning("ssrf_blocked", url=canonical_url, reason=str(ssrf_err))
            return ScrapedDocument(
                url=canonical_url,
                domain=domain,
                text="",
                word_count=0,
                http_success=False,
                extraction_success=False,
                usable=False,
                success=False,
                error=f"SSRF Policy Block: {ssrf_err}",
            )

        headers = {
            "User-Agent": (
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/120.0.0.0 Safari/537.36 AtlasAgent/1.0"
            ),
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        }

        try:
            async with httpx.AsyncClient(
                timeout=self.timeout,
                follow_redirects=True,
                max_redirects=3,
            ) as client:
                async with client.stream("GET", canonical_url, headers=headers) as response:
                    # Enforce HTTP status check
                    if response.status_code >= 400:
                        return ScrapedDocument(
                            url=canonical_url,
                            domain=domain,
                            text="",
                            word_count=0,
                            http_success=False,
                            extraction_success=False,
                            usable=False,
                            success=False,
                            error=f"HTTP {response.status_code} Error",
                        )

                    # Validate final URL after redirects for SSRF
                    final_url = str(response.url)
                    try:
                        validate_url_safety(final_url)
                    except SSRFValidationError as redirect_ssrf_err:
                        return ScrapedDocument(
                            url=canonical_url,
                            domain=domain,
                            text="",
                            word_count=0,
                            http_success=False,
                            extraction_success=False,
                            usable=False,
                            success=False,
                            error=f"Redirect SSRF Block: {redirect_ssrf_err}",
                        )

                    # Read body with response size cap
                    content_bytes = bytearray()
                    async for chunk in response.aiter_bytes():
                        content_bytes.extend(chunk)
                        if len(content_bytes) > MAX_RESPONSE_SIZE_BYTES:
                            logger.warning("max_response_size_exceeded", url=canonical_url)
                            return ScrapedDocument(
                                url=canonical_url,
                                domain=domain,
                                text="",
                                word_count=0,
                                http_success=True,
                                extraction_success=False,
                                usable=False,
                                success=False,
                                error="Response size exceeded maximum threshold (2MB)",
                            )

                    raw_html = content_bytes.decode("utf-8", errors="replace")

        except httpx.TimeoutException:
            logger.warning("scrape_timeout", url=canonical_url)
            return ScrapedDocument(
                url=canonical_url,
                domain=domain,
                text="",
                word_count=0,
                http_success=False,
                extraction_success=False,
                usable=False,
                success=False,
                error="Scrape request timed out",
            )
        except Exception as exc:
            logger.error("scrape_exception", url=canonical_url, error=str(exc))
            return ScrapedDocument(
                url=canonical_url,
                domain=domain,
                text="",
                word_count=0,
                http_success=False,
                extraction_success=False,
                usable=False,
                success=False,
                error=f"Scrape exception: {exc}",
            )

        # Extract title and text
        extracted_text = trafilatura.extract(
            raw_html,
            include_comments=False,
            include_tables=True,
            no_fallback=False,
        )

        title = None
        soup = BeautifulSoup(raw_html, "html.parser")
        title_tag = soup.find("title")
        if title_tag and title_tag.string:
            title = title_tag.string.strip()

        if not extracted_text:
            # Fallback to BeautifulSoup tag stripping
            for element in soup(["script", "style", "nav", "footer", "header"]):
                element.decompose()
            extracted_text = soup.get_text(separator=" ", strip=True)

        cleaned_text = " ".join(extracted_text.split())
        words = cleaned_text.split()
        is_usable = bool(cleaned_text)

        return ScrapedDocument(
            url=canonical_url,
            title=title or "Untitled Page",
            domain=domain,
            text=cleaned_text,
            retrieved_at=datetime.now(UTC),
            word_count=len(words),
            http_success=True,
            extraction_success=is_usable,
            usable=is_usable,
            success=is_usable,
            error=None if is_usable else "Empty text extracted from page",
        )


# Backward compatibility alias
WebScraper = RealWebScraper


class MockWebScraper(ScraperProvider):
    """Deterministic offline MockWebScraper with ZERO network calls or HTTP requests."""

    def __init__(self, timeout_seconds: float = 0.0, failed_urls: set[str] | None = None) -> None:
        self.failed_urls = failed_urls or set()

    async def scrape(self, url: str) -> ScrapedDocument:
        canonical_url = normalize_url(url)
        parsed = urlparse(canonical_url)
        domain = parsed.netloc or parsed.scheme or "mock-domain.org"

        logger.info("mock_scraping_url_offline", url=canonical_url)

        # Check explicit failed URL rules
        if canonical_url in self.failed_urls or any(
            k in canonical_url for k in ("failed", "404", "error", "blocked")
        ):
            return ScrapedDocument(
                url=canonical_url,
                title="Page Load Error",
                domain=domain,
                text="",
                word_count=0,
                http_success=False,
                extraction_success=False,
                usable=False,
                success=False,
                error="Mock Scrape Failed: HTTP 404 / Target Unavailable",
            )

        # Deterministic local mock document content using mock:// scheme fixtures
        if "postgresql" in canonical_url:
            title = "PostgreSQL Relational Architecture for Chat Applications"
            text = (
                "PostgreSQL relational model ensures strict ACID transaction guarantees "
                "for message delivery. Postgres JSONB document columns with GIN indexing "
                "handle chat metadata and message state, offering reliability and query support."
            )
        elif "mongodb" in canonical_url:
            title = "MongoDB Document Architecture & Horizontal Scaling"
            text = (
                "MongoDB document model features a flexible JSON schema suitable for rapid "
                "iteration. Automatic sharding enables horizontal scaling across clusters for high "
                "volume un-sharded chat message writes."
            )
        elif "lambda" in canonical_url or "aws" in canonical_url:
            title = "AWS Lambda Serverless Architecture Guide"
            text = (
                "AWS Lambda provides event-driven serverless functions for scalable API backends, "
                "integrating directly with DynamoDB and SQS."
            )
        elif "cloudrun" in canonical_url or "gcp" in canonical_url:
            title = "Google Cloud Run Container Benchmark"
            text = (
                "Google Cloud Run deploys stateless containerized microservices with fast cold "
                "starts and automatic concurrency scaling."
            )
        elif "python" in canonical_url or "fastapi" in canonical_url:
            title = "Python FastAPI Backend Performance Analysis"
            text = (
                "Python FastAPI framework enables fast developer velocity and simple async I/O "
                "integration for backend services."
            )
        elif "go" in canonical_url or "gin" in canonical_url:
            title = "Go Gin Microservices Throughput Analysis"
            text = (
                "Go Gin achieves low latency and high request concurrency on minimal CPU resources."
            )
        elif "ev" in canonical_url or "charging" in canonical_url:
            title = "India EV Charging Infrastructure Report 2026"
            text = (
                "India EV charging footprint grew by 45% YoY with Tata Power fast chargers "
                "and Ather Grid urban hubs."
            )
        else:
            title = f"Local Mock Document for {domain}"
            text = (
                f"Detailed architectural analysis and verified evidence gathered from {domain}. "
                f"Content supports evidence-grounded research for {canonical_url}."
            )

        words = text.split()
        return ScrapedDocument(
            url=canonical_url,
            title=title,
            domain=domain,
            text=text,
            retrieved_at=datetime.now(UTC),
            word_count=len(words),
            http_success=True,
            extraction_success=True,
            usable=True,
            success=True,
            error=None,
        )


def get_web_scraper(provider_name: str = "") -> ScraperProvider:
    """Factory helper to obtain configured ScraperProvider instance."""
    name = (provider_name or settings.search_provider).lower()
    llm_name = settings.llm_provider.lower()
    if name == "mock" or llm_name == "mock":
        return MockWebScraper()
    return RealWebScraper()
