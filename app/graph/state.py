"""LangGraph strongly typed state representation for Atlas Agent."""

import time
from typing import Any, TypedDict

from app.core.constants import (
    DEFAULT_MAX_ITERATIONS,
    DEFAULT_MAX_LLM_CALLS,
    DEFAULT_MAX_SCRAPED_PAGES,
    DEFAULT_MAX_SEARCH_QUERIES,
    STATUS_PENDING,
)


class AgentState(TypedDict, total=False):
    """Shared state passed between graph nodes during workflow execution."""

    # Task identity and user prompt
    task_id: str
    user_query: str

    # Planning state
    objective: str
    plan: list[str]
    current_step: int

    # Search & Scraping trackers
    search_queries: list[str]
    executed_queries: list[str]
    visited_urls: list[str]
    search_results: list[dict[str, Any]]
    scraped_documents: list[dict[str, Any]]

    # Research & Findings
    evidence: list[dict[str, Any]]
    findings: list[str]
    gaps: list[str]
    contradictions: list[str]

    # Workflow Control & Supervisor Routing
    next_agent: str
    iteration_count: int
    max_iterations: int

    # Resource Metrics & Budget Tracking
    llm_call_count: int
    max_llm_calls: int
    search_query_count: int
    max_search_queries: int
    scraped_page_count: int
    max_scraped_pages: int
    start_time_timestamp: float

    # Loop Guard & Action History
    retry_count: int
    max_retries: int
    repeated_action_count: int
    seen_actions: list[str]
    recent_agent_history: list[str]

    # Quality and Validation Tracking
    validation_score: float
    previous_validation_score: float
    validation_passed: bool
    stagnant_iterations_count: int

    # Status, Diagnostics, and Final Outputs
    status: str
    termination_reason: str | None
    errors: list[str]
    final_answer: str | None
    final_report: dict[str, Any] | None


def create_initial_state(
    task_id: str,
    user_query: str,
    max_iterations: int = DEFAULT_MAX_ITERATIONS,
    max_llm_calls: int = DEFAULT_MAX_LLM_CALLS,
    max_search_queries: int = DEFAULT_MAX_SEARCH_QUERIES,
    max_scraped_pages: int = DEFAULT_MAX_SCRAPED_PAGES,
    start_time_timestamp: float = 0.0,
) -> AgentState:
    """Factory helper to construct clean initial AgentState."""
    effective_start_time = start_time_timestamp if start_time_timestamp > 0.0 else time.time()
    return {
        "task_id": task_id,
        "user_query": user_query,
        "objective": "",
        "plan": [],
        "current_step": 0,
        "search_queries": [],
        "executed_queries": [],
        "visited_urls": [],
        "search_results": [],
        "scraped_documents": [],
        "evidence": [],
        "findings": [],
        "gaps": [],
        "contradictions": [],
        "next_agent": "planner",
        "iteration_count": 0,
        "max_iterations": max_iterations,
        "llm_call_count": 0,
        "max_llm_calls": max_llm_calls,
        "search_query_count": 0,
        "max_search_queries": max_search_queries,
        "scraped_page_count": 0,
        "max_scraped_pages": max_scraped_pages,
        "start_time_timestamp": effective_start_time,
        "retry_count": 0,
        "max_retries": 3,
        "repeated_action_count": 0,
        "seen_actions": [],
        "recent_agent_history": [],
        "validation_score": 0.0,
        "previous_validation_score": 0.0,
        "validation_passed": False,
        "stagnant_iterations_count": 0,
        "status": STATUS_PENDING,
        "termination_reason": None,
        "errors": [],
        "final_answer": None,
        "final_report": None,
    }
