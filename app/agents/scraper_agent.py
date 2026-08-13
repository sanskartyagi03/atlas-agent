"""Scraper Agent node fetching page contents with SSRF guards."""

from typing import Any

from app.core.logging import logger
from app.graph.state import AgentState
from app.schemas.agent import ScrapedDocument
from app.services.deduplication import DeduplicationService
from app.services.loop_guard import LoopGuard
from app.tools.web_scraper import WebScraper


async def scraper_node(state: AgentState, scraper: WebScraper) -> dict[str, Any]:
    """Identifies un-visited URLs, scrapes contents safely, and appends ScrapedDocument objects."""
    search_results = state.get("search_results", [])
    visited_urls = list(state.get("visited_urls", []))
    scraped_docs = list(state.get("scraped_documents", []))

    # Identify URLs that have not been visited
    all_urls = [r.get("url") for r in search_results if r.get("url")]
    unvisited_urls = DeduplicationService.filter_new_urls(all_urls, visited_urls)

    if not unvisited_urls:
        logger.info("scraper_node_no_unvisited_urls")
        return {"next_agent": "supervisor"}

    # Scrape next batch of up to 3 URLs per node execution
    urls_to_scrape = unvisited_urls[:3]
    logger.info("scraper_processing_urls", count=len(urls_to_scrape), target_urls=urls_to_scrape)

    new_documents: list[dict[str, Any]] = []

    for target_url in urls_to_scrape:
        visited_urls.append(target_url)
        scraped_doc: ScrapedDocument = await scraper.scrape(target_url)
        new_documents.append(scraped_doc.model_dump())

    all_docs = scraped_docs + new_documents

    logger.info(
        "scraper_completed",
        scraped_count=len(new_documents),
        total_documents=len(all_docs),
    )

    update: dict[str, Any] = {
        "visited_urls": visited_urls,
        "scraped_documents": all_docs,
        "scraped_page_count": state.get("scraped_page_count", 0) + len(new_documents),
        "next_agent": "supervisor",
    }

    LoopGuard.register_action(
        update,
        "scraper",
        "scrape_urls",
        f"{len(new_documents)}scraped:{len(visited_urls)}total_visited",
    )
    return update
