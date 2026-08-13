"""LangGraph workflow definition for Atlas Multi-Agent Research Orchestrator."""

from typing import Any

from langgraph.graph import END, StateGraph

from app.agents.data_agent import data_agent_node
from app.agents.planner import planner_node
from app.agents.research_agent import research_agent_node
from app.agents.scraper_agent import scraper_node
from app.agents.search_agent import search_node
from app.agents.supervisor import supervisor_node
from app.agents.validator import validator_node
from app.agents.writer import writer_node
from app.core.constants import STATUS_FAILED
from app.core.logging import logger
from app.graph.routing import route_supervisor_decision
from app.graph.state import AgentState
from app.services.llm import LLMProvider, get_llm_provider
from app.tools.web_scraper import WebScraper, get_web_scraper
from app.tools.web_search import SearchProvider, get_search_provider


async def failure_handler_node(state: AgentState) -> dict[str, Any]:
    """Graceful failure handler node recording errors and preparing clean partial state."""
    logger.error("failure_handler_triggered", errors=state.get("errors"))
    return {
        "status": STATUS_FAILED,
        "termination_reason": state.get("termination_reason") or "Critical agent execution error",
        "next_agent": "finish",
    }


def create_research_graph(
    llm: LLMProvider | None = None,
    search_provider: SearchProvider | None = None,
    scraper: WebScraper | None = None,
) -> Any:
    """Builds and compiles the stateful LangGraph workflow for multi-agent orchestration."""
    effective_llm = llm or get_llm_provider()
    effective_search = search_provider or get_search_provider()
    effective_scraper = scraper or get_web_scraper()

    # Node wrappers injecting required dependencies
    async def node_supervisor(state: AgentState) -> dict[str, Any]:
        return await supervisor_node(state, effective_llm)

    async def node_planner(state: AgentState) -> dict[str, Any]:
        return await planner_node(state, effective_llm)

    async def node_search(state: AgentState) -> dict[str, Any]:
        return await search_node(state, effective_search)

    async def node_scraper(state: AgentState) -> dict[str, Any]:
        return await scraper_node(state, effective_scraper)

    async def node_data_processor(state: AgentState) -> dict[str, Any]:
        return await data_agent_node(state)

    async def node_researcher(state: AgentState) -> dict[str, Any]:
        return await research_agent_node(state, effective_llm)

    async def node_validator(state: AgentState) -> dict[str, Any]:
        return await validator_node(state, effective_llm)

    async def node_writer(state: AgentState) -> dict[str, Any]:
        return await writer_node(state, effective_llm)

    # Initialize StateGraph
    builder = StateGraph(AgentState)

    # Register Nodes
    builder.add_node("supervisor", node_supervisor)
    builder.add_node("planner", node_planner)
    builder.add_node("search", node_search)
    builder.add_node("scraper", node_scraper)
    builder.add_node("data_processor", node_data_processor)
    builder.add_node("researcher", node_researcher)
    builder.add_node("validator", node_validator)
    builder.add_node("writer", node_writer)
    builder.add_node("failure_handler", failure_handler_node)

    # Set Entry Point
    builder.set_entry_point("supervisor")

    # Add Conditional Edges from Supervisor
    builder.add_conditional_edges(
        "supervisor",
        route_supervisor_decision,
        {
            "planner": "planner",
            "search": "search",
            "scraper": "scraper",
            "data_processor": "data_processor",
            "researcher": "researcher",
            "validator": "validator",
            "writer": "writer",
            "failure_handler": "failure_handler",
            END: END,
        },
    )

    # Add Standard Edges back to Supervisor from Specialist Nodes
    builder.add_edge("planner", "supervisor")
    builder.add_edge("search", "supervisor")
    builder.add_edge("scraper", "supervisor")
    builder.add_edge("data_processor", "supervisor")
    builder.add_edge("researcher", "supervisor")
    builder.add_edge("validator", "supervisor")

    # Final Edges
    builder.add_edge("writer", END)
    builder.add_edge("failure_handler", END)

    # Compile Graph
    return builder.compile()
