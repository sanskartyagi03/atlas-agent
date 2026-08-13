"""Unit tests for Supervisor Agent decision logic and structured output."""

import pytest
from pydantic import ValidationError

from app.agents.supervisor import supervisor_node
from app.graph.state import create_initial_state
from app.schemas.routing import SupervisorDecision
from app.services.llm import MockLLMProvider


@pytest.mark.asyncio
async def test_supervisor_node_planning_route():
    """Verify Supervisor routes to planner when no plan exists."""
    state = create_initial_state(task_id="sup_1", user_query="Compare Go vs Python")
    mock_llm = MockLLMProvider()

    update = await supervisor_node(state, mock_llm)
    assert update["next_agent"] == "planner"
    assert update["iteration_count"] == 1


@pytest.mark.asyncio
async def test_supervisor_decision_schema_validation():
    """Verify SupervisorDecision Pydantic schema rejects invalid agent strings."""
    decision = SupervisorDecision(
        next_agent="search",
        reason="Need search facts",
        should_finish=False,
    )
    assert decision.next_agent == "search"

    with pytest.raises(ValidationError):
        SupervisorDecision(
            next_agent="unregistered_agent",  # type: ignore[arg-type]
            reason="invalid",
        )
