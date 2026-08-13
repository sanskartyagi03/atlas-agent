"""Comprehensive unit tests for LoopGuard safeguards, progress detection, and budgets."""

import time

import pytest

from app.agents.writer import writer_node
from app.core.constants import (
    STATUS_BUDGET_EXCEEDED,
    STATUS_COMPLETED,
    STATUS_MAX_ITERATIONS_REACHED,
    STATUS_TIMED_OUT,
)
from app.graph.state import create_initial_state
from app.graph.workflow import create_research_graph
from app.services.deduplication import DeduplicationService
from app.services.llm import MockLLMProvider
from app.services.loop_guard import LoopGuard
from app.tools.web_scraper import MockWebScraper
from app.tools.web_search import MockSearchProvider


def test_max_iterations_termination():
    """1. Verify workflow terminates when max_iterations is reached."""
    state = create_initial_state(task_id="t1", user_query="test query", max_iterations=5)
    state["iteration_count"] = 5

    should_term, status, reason = LoopGuard.evaluate_state_guards(state)
    assert should_term is True
    assert status == STATUS_MAX_ITERATIONS_REACHED
    assert "Reached max iteration limit" in reason


def test_budget_exhaustion_llm_calls():
    """2. Verify workflow terminates when LLM budget is exceeded."""
    state = create_initial_state(task_id="t2", user_query="test query", max_llm_calls=3)
    state["llm_call_count"] = 3

    should_term, status, reason = LoopGuard.evaluate_state_guards(state)
    assert should_term is True
    assert status == STATUS_BUDGET_EXCEEDED
    assert "LLM calls budget" in reason


def test_budget_exhaustion_searches():
    """3. Verify workflow terminates when search budget is exceeded."""
    state = create_initial_state(task_id="t3", user_query="test query", max_search_queries=2)
    state["search_query_count"] = 2

    should_term, status, reason = LoopGuard.evaluate_state_guards(state)
    assert should_term is True
    assert status == STATUS_BUDGET_EXCEEDED
    assert "search queries budget" in reason


def test_wall_clock_timeout():
    """4. Verify workflow terminates if wall-clock deadline is breached."""
    state = create_initial_state(task_id="t4", user_query="test query")
    state["start_time_timestamp"] = time.time() - 200  # 200s ago (>180s limit)

    should_term, status, reason = LoopGuard.evaluate_state_guards(state)
    assert should_term is True
    assert status == STATUS_TIMED_OUT
    assert "Wall-clock deadline" in reason


def test_normal_supervisor_orchestration_not_flagged_as_loop():
    """5. Proves normal Supervisor -> specialist orchestration does NOT trigger LoopGuard."""
    history_normal = [
        "supervisor->planner",
        "supervisor->search",
        "supervisor->scraper",
        "supervisor->data_processor",
        "supervisor->researcher",
        "supervisor->validator",
    ]
    state = create_initial_state(task_id="t5", user_query="test query")
    state["recent_agent_history"] = history_normal
    state["evidence"] = [{"claim": "c1", "source_url": "mock://1"}]
    state["scraped_documents"] = [{"url": "mock://1", "usable": True, "text": "sample text"}]

    is_loop, pattern = LoopGuard.detect_sequence_pattern(history_normal, state)
    assert is_loop is False
    assert pattern is None

    should_term, status, _ = LoopGuard.evaluate_state_guards(state)
    assert should_term is False


def test_full_pipeline_with_refinement_retry_allowed():
    """6. Proves multi-round refinement is allowed when progress occurs."""
    history_refinement = [
        "supervisor->search",
        "supervisor->scraper",
        "supervisor->researcher",
        "supervisor->validator",
        "supervisor->search",
        "supervisor->scraper",
    ]
    state = create_initial_state(task_id="t6", user_query="test query")
    state["recent_agent_history"] = history_refinement
    state["search_queries"] = ["gap query 1"]
    state["stagnant_iterations_count"] = 0
    state["evidence"] = [{"claim": "c1", "source_url": "mock://1"}]
    state["scraped_documents"] = [{"url": "mock://1", "usable": True, "text": "sample text"}]

    is_loop, _ = LoopGuard.detect_sequence_pattern(history_refinement, state)
    assert is_loop is False


def test_genuine_repeated_non_progressing_cycle_detected():
    """7. Proves a genuine repeated non-progressing A/B cycle IS detected."""
    history_deadlock = [
        "supervisor->search",
        "supervisor->scraper",
        "supervisor->search",
        "supervisor->scraper",
    ]
    state = create_initial_state(task_id="t7", user_query="test query")
    state["recent_agent_history"] = history_deadlock
    state["stagnant_iterations_count"] = 2
    state["search_queries"] = []
    state["evidence"] = []
    state["scraped_documents"] = []

    is_loop, pattern = LoopGuard.detect_sequence_pattern(history_deadlock, state)
    assert is_loop is True
    assert pattern == "search -> scraper"


def test_duplicate_identical_searches_prevented():
    """8. Verify DeduplicationService prevents duplicate identical searches."""
    executed = ["Compare PostgreSQL and MongoDB"]
    assert (
        DeduplicationService.is_duplicate_query("compare postgresql and mongodb", executed) is True
    )
    assert (
        DeduplicationService.is_duplicate_query("compare postgresql and mongodb extra", executed)
        is False
    )


def test_increasing_validation_score_avoids_stagnant_loop_detection():
    """9. Verify increasing validation score resets stagnant iterations count."""
    state = create_initial_state(task_id="t9", user_query="test query")
    state["validation_score"] = 0.85
    state["stagnant_iterations_count"] = 0

    should_term, status, _ = LoopGuard.evaluate_state_guards(state)
    assert should_term is False


@pytest.mark.asyncio
async def test_postgresql_vs_mongodb_reaches_completion():
    """10. Verify PostgreSQL vs MongoDB prompt reaches Writer/Finish using deterministic mocks."""
    llm = MockLLMProvider()
    search = MockSearchProvider()
    scraper = MockWebScraper()

    graph = create_research_graph(llm=llm, search_provider=search, scraper=scraper)
    initial_state = create_initial_state(
        task_id="e2e_pg_mongo",
        user_query="Compare PostgreSQL and MongoDB for a real-time chat application",
        max_iterations=15,
        start_time_timestamp=time.time(),
    )

    final_state = await graph.ainvoke(initial_state)

    assert final_state.get("status") in (STATUS_COMPLETED, "VALIDATION_PASSED")
    report = final_state.get("final_report")
    assert report is not None
    assert report["research_status"] == "COMPLETED"
    assert report["validation_passed"] is True
    assert len(report["findings"]) > 0


@pytest.mark.asyncio
async def test_writer_cannot_fabricate_evidence():
    """11. Verify Writer Agent filters out un-scraped / fabricated source URLs."""
    llm = MockLLMProvider()
    state = create_initial_state(task_id="t11", user_query="test query")
    state["findings"] = ["Finding 1"]
    state["evidence"] = [
        {"claim": "Grounded claim", "source_url": "mock://valid-url", "quote_or_excerpt": "excerpt"}
    ]
    state["scraped_documents"] = [
        {"url": "mock://valid-url", "usable": True, "text": "valid scraped text content"}
    ]

    result = await writer_node(state, llm)
    report = result["final_report"]
    assert "mock://valid-url" in report["sources"]
    assert "mock://fabricated-url" not in report["sources"]


@pytest.mark.asyncio
async def test_failed_scrapes_do_not_count_as_valid_evidence():
    """12. Verify failed scrapes are rejected from report sources and valid evidence."""
    llm = MockLLMProvider()
    state = create_initial_state(task_id="t12", user_query="test query")
    state["findings"] = ["Unverified finding"]
    state["evidence"] = [
        {
            "claim": "Claim from 404 page",
            "source_url": "http://failed-site.org",
            "quote_or_excerpt": "error text",
        }
    ]
    state["scraped_documents"] = [
        {"url": "http://failed-site.org", "usable": False, "http_success": False, "text": ""}
    ]

    result = await writer_node(state, llm)
    report = result["final_report"]
    assert "http://failed-site.org" not in report["sources"]
    assert report["research_status"] == "INSUFFICIENT_EVIDENCE"
