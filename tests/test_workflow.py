"""End-to-end integration test for full autonomous multi-agent research graph workflow."""

import time

import pytest

from app.core.constants import STATUS_COMPLETED
from app.graph.state import create_initial_state
from app.graph.workflow import create_research_graph
from app.services.llm import MockLLMProvider
from app.tools.web_scraper import MockWebScraper
from app.tools.web_search import MockSearchProvider


@pytest.mark.asyncio
async def test_full_autonomous_workflow_mock():
    """Executes an end-to-end research graph run using deterministic mock providers."""
    llm = MockLLMProvider()
    search = MockSearchProvider()
    scraper = MockWebScraper()

    # Compile research graph with mock dependencies
    graph = create_research_graph(llm=llm, search_provider=search, scraper=scraper)

    initial_state = create_initial_state(
        task_id="e2e_1",
        user_query="Research the current EV charging ecosystem in India.",
        max_iterations=10,
        start_time_timestamp=time.time(),
    )

    # Invoke graph execution
    final_state = await graph.ainvoke(initial_state)

    # Assert workflow completion and output validity
    assert final_state.get("status") in (STATUS_COMPLETED, "VALIDATION_PASSED")
    assert final_state.get("final_report") is not None
    assert final_state.get("final_answer") is not None

    report = final_state["final_report"]
    assert report["task"] == "Research the current EV charging ecosystem in India."
    assert len(report["findings"]) > 0
    assert len(report["sources"]) >= 0

    execution = report["execution"]
    assert execution["iterations"] <= 10
    assert execution["llm_calls"] > 0
    assert execution["completed"] is True
