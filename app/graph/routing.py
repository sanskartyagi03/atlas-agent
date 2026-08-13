"""Conditional routing logic for LangGraph workflow execution."""

from langgraph.graph import END

from app.core.constants import (
    STATUS_BUDGET_EXCEEDED,
    STATUS_FAILED,
    STATUS_LOOP_DETECTED,
    STATUS_MAX_ITERATIONS_REACHED,
    STATUS_TIMED_OUT,
)
from app.graph.state import AgentState


def route_supervisor_decision(state: AgentState) -> str:
    """Evaluates supervisor output and graph state to decide next node step."""
    status = state.get("status")

    # If terminal status reached from LoopGuard or error, force transition to writer or END
    if status in (
        STATUS_MAX_ITERATIONS_REACHED,
        STATUS_LOOP_DETECTED,
        STATUS_BUDGET_EXCEEDED,
        STATUS_TIMED_OUT,
    ):
        if state.get("evidence") and not state.get("final_report"):
            return "writer"
        return END

    if status == STATUS_FAILED:
        return "failure_handler"

    next_agent = state.get("next_agent", "planner")

    if next_agent == "finish" or next_agent == "END":
        return END

    valid_nodes = {
        "planner",
        "search",
        "scraper",
        "data_processor",
        "researcher",
        "validator",
        "writer",
        "failure_handler",
    }

    if next_agent in valid_nodes:
        return next_agent

    return "planner"
