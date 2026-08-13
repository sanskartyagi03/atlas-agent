"""Shared workflow orchestration engine for Atlas Multi-Agent System."""

import asyncio
import time
import uuid
from collections.abc import Awaitable, Callable
from typing import Any

from app.core.config import settings
from app.core.logging import logger, setup_logging
from app.graph.state import AgentState, create_initial_state
from app.graph.workflow import create_research_graph
from app.schemas.agent import EvidenceItem, ExecutionMetadata
from app.schemas.research import FinalReport
from app.services.llm import LLMProvider, get_llm_provider
from app.tools.web_scraper import WebScraper, get_web_scraper
from app.tools.web_search import SearchProvider, get_search_provider


async def run_atlas_workflow(
    user_query: str,
    llm: LLMProvider | None = None,
    search_provider: SearchProvider | None = None,
    scraper: WebScraper | None = None,
    task_id: str | None = None,
    on_node_event: Callable[[str, dict[str, Any]], Awaitable[None] | None] | None = None,
) -> tuple[AgentState, dict[str, Any]]:
    """Runs the LangGraph research workflow shared between CLI and Web API."""
    setup_logging()
    effective_task_id = task_id or str(uuid.uuid4())[:8]

    logger.info("orchestrator_starting_workflow", task_id=effective_task_id, query=user_query)

    effective_llm = llm or get_llm_provider()
    effective_search = search_provider or get_search_provider()
    effective_scraper = scraper or get_web_scraper()

    graph = create_research_graph(
        llm=effective_llm,
        search_provider=effective_search,
        scraper=effective_scraper,
    )

    initial_state = create_initial_state(
        task_id=effective_task_id,
        user_query=user_query,
        max_iterations=settings.max_iterations,
        max_llm_calls=settings.max_llm_calls,
        max_search_queries=settings.max_search_queries,
        max_scraped_pages=settings.max_scraped_pages,
        start_time_timestamp=time.time(),
    )

    current_state: AgentState = initial_state
    async for event in graph.astream(initial_state):
        for node_name, node_update in event.items():
            current_state = {**current_state, **node_update}
            if on_node_event:
                res = on_node_event(node_name, node_update)
                if asyncio.iscoroutine(res):
                    await res

    final_report = current_state.get("final_report")
    if not final_report:
        validation_passed = current_state.get("validation_passed", False)
        findings = current_state.get("findings", [])
        raw_evidence = current_state.get("evidence", [])
        evidence_objs = [
            e if isinstance(e, EvidenceItem) else EvidenceItem(**e)
            for e in raw_evidence
            if isinstance(e, (dict, EvidenceItem))
        ]
        start_time = current_state.get("start_time_timestamp", 0.0)
        elapsed = max(0.01, time.time() - start_time) if start_time > 0 else 0.1

        fallback_report = FinalReport(
            task=user_query,
            summary=(
                current_state.get("final_answer")
                or f"Research completed with status '{current_state.get('status', 'COMPLETED')}'"
            ),
            findings=findings if findings else ["Research data processed."],
            evidence=evidence_objs,
            contradictions=current_state.get("contradictions", []),
            limitations=current_state.get("gaps", []),
            sources=current_state.get("visited_urls", []),
            research_status=current_state.get("status", "PARTIAL_EVIDENCE"),
            validation_passed=validation_passed,
            termination_reason=current_state.get("termination_reason") or "WORKFLOW_ENDED",
            execution=ExecutionMetadata(
                iterations=current_state.get("iteration_count", 0),
                llm_calls=current_state.get("llm_call_count", 0),
                search_queries=current_state.get("search_query_count", 0),
                pages_scraped=current_state.get("scraped_page_count", 0),
                execution_time_seconds=round(elapsed, 2),
                termination_reason=current_state.get("termination_reason") or "WORKFLOW_ENDED",
                completed=validation_passed,
            ),
        )
        final_report = fallback_report.model_dump()

    return current_state, final_report
