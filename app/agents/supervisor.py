"""Supervisor Agent node governing multi-agent workflow state transitions."""

from typing import Any

from app.core.constants import STATUS_PLANNING, STATUS_RESEARCHING, STATUS_VALIDATING
from app.core.logging import logger
from app.graph.state import AgentState
from app.prompts.supervisor import SUPERVISOR_SYSTEM_PROMPT
from app.schemas.routing import SupervisorDecision
from app.services.llm import LLMProvider
from app.services.loop_guard import LoopGuard


async def supervisor_node(state: AgentState, llm: LLMProvider) -> dict[str, Any]:
    """Supervisor agent inspecting graph state to dynamically decide next action."""
    logger.info(
        "supervisor_evaluating",
        iteration=state.get("iteration_count", 0),
        task_id=state.get("task_id"),
    )

    # 1. Evaluate LoopGuard state policies first
    should_terminate, guard_status, termination_reason = LoopGuard.evaluate_state_guards(state)
    if should_terminate:
        logger.warning(
            "loop_guard_trigger",
            status=guard_status,
            reason=termination_reason,
        )
        return {
            "next_agent": "writer",
            "status": guard_status or "INSUFFICIENT_EVIDENCE",
            "termination_reason": termination_reason or "BUDGET_EXHAUSTED",
            "iteration_count": state.get("iteration_count", 0) + 1,
        }

    # Construct state summary for LLM routing decision
    summary_prompt = (
        f"User Task Query: {state.get('user_query')}\n"
        f"Current Objective: {state.get('objective', 'Not formulated')}\n"
        f"Plan Steps: {state.get('plan', [])}\n"
        f"Current Step Index: {state.get('current_step', 0)}\n"
        f"Pending Search Queries: {state.get('search_queries', [])}\n"
        f"Executed Queries: {state.get('executed_queries', [])}\n"
        f"Search Results Retrieved Count: {len(state.get('search_results', []))}\n"
        f"Visited URLs Count: {len(state.get('visited_urls', []))}\n"
        f"Scraped Documents Count: {len(state.get('scraped_documents', []))}\n"
        f"Usable Scraped Documents Count: "
        f"{len([d for d in state.get('scraped_documents', []) if d.get('usable')])}\n"
        f"Extracted Evidence Count: {len(state.get('evidence', []))}\n"
        f"Gaps Identified: {state.get('gaps', [])}\n"
        f"Latest Validation Score: {state.get('validation_score', 0.0)}\n"
        f"Validation Passed: {state.get('validation_passed', False)}\n"
        f"Iteration Count: {state.get('iteration_count', 0)}\n"
    )

    try:
        decision: SupervisorDecision = await llm.generate_structured(
            prompt=summary_prompt,
            response_schema=SupervisorDecision,
            system_prompt=SUPERVISOR_SYSTEM_PROMPT,
        )
        next_target = decision.next_agent
        reason = decision.reason
    except Exception as exc:
        logger.error("supervisor_decision_error", error=str(exc))
        next_target = ""
        reason = f"Fallback error: {exc}"

    # Architectural Pipeline Invariants & Safety Overrides
    history = state.get("recent_agent_history", [])
    last_agent = ""
    if history:
        last_agent = str(history[-1]).replace("supervisor->", "").strip()

    search_results = state.get("search_results", [])
    visited_urls = state.get("visited_urls", [])
    unvisited_urls_exist = len(visited_urls) < len(search_results)
    pending_queries = state.get("search_queries", [])
    validation_passed = state.get("validation_passed", False)
    stagnant_count = state.get("stagnant_iterations_count", 0)

    # Invariant 1: Researcher MUST route to Validator
    if last_agent == "researcher":
        next_target = "validator"
        reason = (
            "Pipeline Invariant: Researcher must be evaluated by Validator before any other step."
        )

    # Invariant 2: Search with unvisited URLs MUST route to Scraper
    elif last_agent == "search" and unvisited_urls_exist:
        next_target = "scraper"
        reason = "Pipeline Invariant: Newly discovered search URLs must be scraped."

    # Invariant 3: Scraper MUST route to Data Processor
    elif last_agent == "scraper":
        next_target = "data_processor"
        reason = "Pipeline Invariant: Scraped raw HTML/text must be cleaned by Data Processor."

    # Invariant 4: Data Processor MUST route to Researcher
    elif last_agent == "data_processor":
        next_target = "researcher"
        reason = "Pipeline Invariant: Processed clean documents must be analyzed by Researcher."

    # Invariant 5: Validator routing semantics
    elif last_agent == "validator":
        if validation_passed:
            next_target = "writer"
            reason = "Pipeline Invariant: Research validated successfully. Synthesize final report."
        elif pending_queries and stagnant_count < 2:
            next_target = "search"
            reason = (
                "Pipeline Invariant: Validation incomplete; execute gap-specific search queries."
            )
        else:
            next_target = "writer"
            reason = (
                "Pipeline Invariant: Refinement limit reached "
                "(no queries or stagnant); route to writer."
            )

    # Fallback default if no history yet
    elif not next_target:
        if not state.get("plan"):
            next_target = "planner"
            reason = "Default: Formulate research plan."
        else:
            next_target = "search"
            reason = "Default: Execute search queries."

    logger.info("supervisor_decision", next_agent=next_target, reason=reason)

    status_mapping = {
        "planner": STATUS_PLANNING,
        "search": STATUS_RESEARCHING,
        "scraper": STATUS_RESEARCHING,
        "data_processor": STATUS_RESEARCHING,
        "researcher": STATUS_RESEARCHING,
        "validator": STATUS_VALIDATING,
        "writer": STATUS_RESEARCHING,
    }

    current_history = list(state.get("recent_agent_history", []))
    current_history.append(f"supervisor->{next_target}")

    update: dict[str, Any] = {
        "next_agent": next_target,
        "iteration_count": state.get("iteration_count", 0) + 1,
        "llm_call_count": state.get("llm_call_count", 0) + 1,
        "recent_agent_history": current_history[-10:],
        "status": status_mapping.get(next_target, state.get("status")),
    }

    LoopGuard.register_action(
        update,
        "supervisor",
        "route",
        f"{next_target}:{reason}:iter_{state.get('iteration_count', 0)}:"
        f"queries_{len(state.get('executed_queries', []))}:"
        f"urls_{len(state.get('visited_urls', []))}",
    )
    return update
