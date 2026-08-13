"""Unit tests for conditional routing logic."""

from langgraph.graph import END

from app.core.constants import STATUS_LOOP_DETECTED, STATUS_MAX_ITERATIONS_REACHED
from app.graph.routing import route_supervisor_decision
from app.graph.state import create_initial_state


def test_routing_to_specialist_agents():
    """Verify normal supervisor next_agent values route correctly."""
    state = create_initial_state(task_id="r1", user_query="query")

    state["next_agent"] = "planner"
    assert route_supervisor_decision(state) == "planner"

    state["next_agent"] = "search"
    assert route_supervisor_decision(state) == "search"

    state["next_agent"] = "scraper"
    assert route_supervisor_decision(state) == "scraper"

    state["next_agent"] = "data_processor"
    assert route_supervisor_decision(state) == "data_processor"

    state["next_agent"] = "researcher"
    assert route_supervisor_decision(state) == "researcher"

    state["next_agent"] = "validator"
    assert route_supervisor_decision(state) == "validator"

    state["next_agent"] = "writer"
    assert route_supervisor_decision(state) == "writer"


def test_routing_finish_or_end():
    """Verify finish target maps to END."""
    state = create_initial_state(task_id="r2", user_query="query")
    state["next_agent"] = "finish"
    assert route_supervisor_decision(state) == END


def test_routing_terminal_status_with_evidence():
    """Verify terminal status routes to writer if evidence exists."""
    state = create_initial_state(task_id="r3", user_query="query")
    state["status"] = STATUS_MAX_ITERATIONS_REACHED
    state["evidence"] = [{"claim": "Test claim", "source_url": "https://example.com"}]

    assert route_supervisor_decision(state) == "writer"


def test_routing_terminal_status_without_evidence():
    """Verify terminal status routes directly to END if no evidence was collected."""
    state = create_initial_state(task_id="r4", user_query="query")
    state["status"] = STATUS_LOOP_DETECTED
    state["evidence"] = []

    assert route_supervisor_decision(state) == END
