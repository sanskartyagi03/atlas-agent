"""Search Agent node performing deduplicated web searches."""

from typing import Any

from app.core.logging import logger
from app.graph.state import AgentState
from app.schemas.agent import SearchResult
from app.services.deduplication import DeduplicationService, normalize_query
from app.services.loop_guard import LoopGuard
from app.tools.web_search import SearchProvider


async def search_node(state: AgentState, search_provider: SearchProvider) -> dict[str, Any]:
    """Executes pending search queries while filtering out duplicate queries and URLs."""
    pending_queries = list(state.get("search_queries", []))
    executed_queries = list(state.get("executed_queries", []))
    existing_results = list(state.get("search_results", []))
    visited_urls = list(state.get("visited_urls", []))

    if not pending_queries:
        logger.info("search_node_no_pending_queries")
        return {"next_agent": "supervisor"}

    query_to_run = pending_queries.pop(0)

    # Check query deduplication
    if DeduplicationService.is_duplicate_query(query_to_run, executed_queries):
        logger.warning("search_query_duplicate_skipped", query=query_to_run)
        return {
            "search_queries": pending_queries,
            "next_agent": "supervisor",
        }

    logger.info("search_executing_query", query=query_to_run)
    raw_results: list[SearchResult] = await search_provider.search(query=query_to_run, limit=4)

    # Filter out duplicate URLs
    new_search_results: list[dict[str, Any]] = []
    seen_urls = {r.get("url") for r in existing_results} | set(visited_urls)

    for r in raw_results:
        if r.url not in seen_urls:
            new_search_results.append(r.model_dump())
            seen_urls.add(r.url)

    executed_queries.append(query_to_run)
    all_results = existing_results + new_search_results

    logger.info(
        "search_completed",
        query=query_to_run,
        found_new=len(new_search_results),
        total_results=len(all_results),
    )

    update: dict[str, Any] = {
        "search_queries": pending_queries,
        "executed_queries": executed_queries,
        "search_results": all_results,
        "search_query_count": state.get("search_query_count", 0) + 1,
        "next_agent": "supervisor",
    }

    LoopGuard.register_action(
        update,
        "search",
        "execute_query",
        f"{normalize_query(query_to_run)}:{len(new_search_results)}new",
    )
    return update
