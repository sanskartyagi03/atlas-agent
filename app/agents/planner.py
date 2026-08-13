"""Planner Agent node breaking down user query into objective, steps, and initial search queries."""

from typing import Any

from app.core.logging import logger
from app.graph.state import AgentState
from app.prompts.planner import PLANNER_SYSTEM_PROMPT
from app.schemas.research import ResearchPlan
from app.services.llm import LLMProvider
from app.services.loop_guard import LoopGuard


async def planner_node(state: AgentState, llm: LLMProvider) -> dict[str, Any]:
    """Generates structured research plan and targeted search queries."""
    user_query = state.get("user_query", "")
    logger.info("planner_generating_plan", query=user_query)

    prompt = (
        f"User Research Task Query: {user_query}\n"
        "Formulate research objective, key steps, and search queries."
    )

    try:
        plan_output: ResearchPlan = await llm.generate_structured(
            prompt=prompt,
            response_schema=ResearchPlan,
            system_prompt=PLANNER_SYSTEM_PROMPT,
        )
        objective = plan_output.objective
        steps = plan_output.steps
        search_queries = plan_output.search_queries
    except Exception as exc:
        logger.error("planner_error", error=str(exc))
        objective = f"Research and analyze: {user_query}"
        steps = ["Gather web evidence", "Analyze evidence", "Synthesize final report"]
        search_queries = [f"{user_query} analysis overview", f"{user_query} technical details"]

    update: dict[str, Any] = {
        "objective": objective,
        "plan": steps,
        "current_step": 0,
        "search_queries": search_queries,
        "llm_call_count": state.get("llm_call_count", 0) + 1,
        "next_agent": "supervisor",
    }

    LoopGuard.register_action(update, "planner", "create_plan", f"{objective}:{len(steps)}steps")
    return update
