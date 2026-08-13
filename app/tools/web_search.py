"""Search Provider interface and implementations (Mock & DuckDuckGo/Tavily)."""

from typing import Protocol, runtime_checkable
from urllib.parse import parse_qs, urlparse

import httpx

from app.core.config import settings
from app.core.logging import logger
from app.schemas.agent import SearchResult


@runtime_checkable
class SearchProvider(Protocol):
    """Protocol for pluggable web search providers."""

    async def search(self, query: str, limit: int = 5) -> list[SearchResult]:
        """Performs search query and returns list of SearchResult items."""
        ...


class MockSearchProvider:
    """Mock search provider generating synthetic search results using mock:// URLs."""

    async def search(self, query: str, limit: int = 5) -> list[SearchResult]:
        logger.info("mock_search_query", query=query, limit=limit)
        clean_query = query.lower().strip()

        results: list[SearchResult] = []

        # 1. PostgreSQL vs MongoDB Datasets (Separated for multi-round research)
        if (
            "mongo" in clean_query or "mongodb" in clean_query
        ) and "postgresql relational" not in clean_query:
            results = [
                SearchResult(
                    title="MongoDB Document Architecture & Horizontal Scaling",
                    url="mock://mongodb-comparison",
                    snippet=(
                        "MongoDB document model offers flexible schema iteration, automatic "
                        "sharding, and high throughput un-sharded document writes."
                    ),
                    source_domain="mock.mongodb.org",
                )
            ]
        elif "postgres" in clean_query or "postgresql" in clean_query:
            results = [
                SearchResult(
                    title="PostgreSQL Relational Architecture for Chat Applications",
                    url="mock://postgresql-comparison",
                    snippet=(
                        "Postgres JSONB with pgvector handles message state and vector search; "
                        "strict ACID transactions guarantee message delivery."
                    ),
                    source_domain="mock.postgresql.org",
                )
            ]
        elif any(k in clean_query for k in ("chat", "database")):
            # Initial broad query returns PostgreSQL source first to induce multi-round search
            results = [
                SearchResult(
                    title="PostgreSQL Relational Architecture for Chat Applications",
                    url="mock://postgresql-comparison",
                    snippet=(
                        "Postgres JSONB handles message state; relational integrity "
                        "supports chat delivery guarantees."
                    ),
                    source_domain="mock.postgresql.org",
                )
            ]

        # 2. AWS Lambda vs Cloud Run Dataset
        elif any(k in clean_query for k in ("lambda", "aws")):
            results = [
                SearchResult(
                    title="AWS Lambda Serverless Architecture Guide",
                    url="mock://aws-lambda-guide",
                    snippet="AWS Lambda provides event-driven serverless functions.",
                    source_domain="mock.aws.amazon.com",
                )
            ]
        elif any(k in clean_query for k in ("cloudrun", "cloud run", "gcp")):
            results = [
                SearchResult(
                    title="Google Cloud Run Container Benchmark",
                    url="mock://gcp-cloudrun-guide",
                    snippet="Google Cloud Run deploys stateless containerized services.",
                    source_domain="mock.cloud.google.com",
                )
            ]

        # 3. Python vs Go Dataset
        elif any(k in clean_query for k in ("python", "fastapi")):
            results = [
                SearchResult(
                    title="Python FastAPI Backend Analysis",
                    url="mock://python-fastapi-guide",
                    snippet="Python FastAPI offers high developer velocity and async I/O.",
                    source_domain="mock.python.org",
                )
            ]
        elif any(k in clean_query for k in ("golang", "go gin", "gin")):
            results = [
                SearchResult(
                    title="Go Gin Microservices Throughput Analysis",
                    url="mock://go-gin-guide",
                    snippet="Go Gin achieves low latency and high request concurrency.",
                    source_domain="mock.golang.org",
                )
            ]

        # 4. EV Ecosystem Dataset
        elif any(k in clean_query for k in ("ev", "charging", "electric vehicle")):
            results = [
                SearchResult(
                    title="India EV Charging Infrastructure Expansion 2026",
                    url="mock://ev-charging-infra",
                    snippet="India EV charging footprint grew by 45% YoY.",
                    source_domain="mock.evnews.in",
                )
            ]

        # 5. Generic Fallback Dataset for Unknown Queries using mock:// scheme
        else:
            safe_hash = abs(hash(query)) % 10000
            results = [
                SearchResult(
                    title=f"Technical Overview of {query.title()}",
                    url=f"mock://topic-{safe_hash}",
                    snippet=f"Detailed evaluation and operational insights regarding {query}.",
                    source_domain="mock.tech-portal.org",
                )
            ]

        return results[:limit]


class DuckDuckGoSearchProvider:
    """Lightweight DuckDuckGo web search provider using HTML scraping interface."""

    async def search(self, query: str, limit: int = 5) -> list[SearchResult]:
        url = "https://html.duckduckgo.com/html/"
        headers = {
            "User-Agent": (
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
            )
        }
        data = {"q": query}

        try:
            async with httpx.AsyncClient(timeout=settings.request_timeout_seconds) as client:
                response = await client.post(url, data=data, headers=headers)
                if response.status_code != 200:
                    logger.warning("duckduckgo_search_failed", status=response.status_code)
                    return await MockSearchProvider().search(query, limit=limit)

                from bs4 import BeautifulSoup

                soup = BeautifulSoup(response.text, "html.parser")
                results: list[SearchResult] = []

                for result in soup.find_all("div", class_="result"):
                    title_elem = result.find("a", class_="result__a")
                    snippet_elem = result.find("a", class_="result__snippet")
                    if title_elem and title_elem.get("href"):
                        href = str(title_elem["href"])

                        # Extract target URL from DuckDuckGo redirect wrapper if present
                        if "uddg=" in href:
                            qs = parse_qs(urlparse(href).query)
                            if "uddg" in qs and qs["uddg"]:
                                href = qs["uddg"][0]
                        elif href.startswith("/l/?"):
                            qs = parse_qs(urlparse(href).query)
                            if "uddg" in qs and qs["uddg"]:
                                href = qs["uddg"][0]

                        if not href.startswith(("http://", "https://")):
                            continue

                        title = title_elem.get_text(strip=True)
                        snippet = snippet_elem.get_text(strip=True) if snippet_elem else ""
                        domain = urlparse(href).netloc or "web"

                        results.append(
                            SearchResult(
                                title=title,
                                url=href,
                                snippet=snippet,
                                source_domain=domain,
                            )
                        )
                        if len(results) >= limit:
                            break

                return (
                    results if results else await MockSearchProvider().search(query, limit=limit)
                )

        except Exception as exc:
            logger.warning("duckduckgo_search_exception", error=str(exc))
            return await MockSearchProvider().search(query, limit=limit)


def get_search_provider(provider_name: str = "") -> SearchProvider:
    """Factory helper to obtain configured SearchProvider instance."""
    name = (provider_name or settings.search_provider).lower()
    llm_name = settings.llm_provider.lower()
    if name == "mock" or llm_name == "mock":
        return MockSearchProvider()
    elif name == "duckduckgo":
        return DuckDuckGoSearchProvider()
    return MockSearchProvider()
