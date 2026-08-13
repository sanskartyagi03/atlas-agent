"""Unit tests for AgentState initialization and structure."""

from app.core.constants import STATUS_PENDING
from app.graph.state import create_initial_state


def test_create_initial_state_defaults():
    """Verify factory helper sets expected initial fields and default limits."""
    state = create_initial_state(
        task_id="state_1",
        user_query="Research EV ecosystem",
        max_iterations=8,
        max_llm_calls=12,
    )

    assert state["task_id"] == "state_1"
    assert state["user_query"] == "Research EV ecosystem"
    assert state["status"] == STATUS_PENDING
    assert state["iteration_count"] == 0
    assert state["max_iterations"] == 8
    assert state["max_llm_calls"] == 12
    assert state["search_queries"] == []
    assert state["visited_urls"] == []
    assert state["evidence"] == []
    assert state["next_agent"] == "planner"
    assert state["validation_passed"] is False
