"""API route handlers for Atlas Multi-Agent Research Orchestrator."""

import asyncio

from fastapi import APIRouter, HTTPException, status

from app.api.schemas import (
    ExecutionMetricsResponse,
    HealthResponse,
    ResearchRequest,
    ResearchResponse,
)
from app.core.logging import logger
from app.services.orchestrator import run_atlas_workflow

router = APIRouter()

# Server-side concurrency limit for public demo protection (max 3 concurrent research jobs)
CONCURRENCY_SEMAPHORE = asyncio.Semaphore(3)


@router.get("/health", response_model=HealthResponse, tags=["Health"])
async def health_check() -> HealthResponse:
    """Public health status check for server monitoring and readiness."""
    return HealthResponse(status="ok", service="atlas-agent")


@router.post("/api/research", response_model=ResearchResponse, tags=["Research"])
async def execute_research(request: ResearchRequest) -> ResearchResponse:
    """Executes the multi-agent research workflow for a user query."""
    query = request.query.strip()

    if not query:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Research query cannot be empty or whitespace.",
        )

    if len(query) > 1000:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Research query exceeds maximum allowed length of 1000 characters.",
        )

    if CONCURRENCY_SEMAPHORE.locked():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "System is currently processing maximum concurrent research tasks. "
                "Please try again shortly."
            ),
        )

    try:
        async with CONCURRENCY_SEMAPHORE:
            state, report = await run_atlas_workflow(user_query=query)

        exec_meta = report.get("execution", {}) if isinstance(report, dict) else {}
        raw_evidence = (
            report.get("evidence", []) if isinstance(report, dict) else state.get("evidence", [])
        )

        formatted_evidence = []
        for item in raw_evidence:
            if isinstance(item, dict):
                formatted_evidence.append(
                    {
                        "claim": item.get("claim", ""),
                        "source_url": item.get("source_url", ""),
                        "source_title": item.get("source_title") or item.get("source_url", ""),
                        "quote_or_excerpt": item.get("quote_or_excerpt", ""),
                        "confidence": float(item.get("confidence", 1.0)),
                    }
                )
            elif hasattr(item, "model_dump"):
                formatted_evidence.append(item.model_dump())

        val_score = round(float(state.get("validation_score", 0.0)), 2)

        return ResearchResponse(
            task=report.get("task", query) if isinstance(report, dict) else query,
            research_status=report.get("research_status", state.get("status", "COMPLETED"))
            if isinstance(report, dict)
            else state.get("status", "COMPLETED"),
            validation_passed=bool(
                report.get("validation_passed", state.get("validation_passed", False))
                if isinstance(report, dict)
                else state.get("validation_passed", False)
            ),
            validation_score=val_score,
            summary=report.get("summary", state.get("final_answer", ""))
            if isinstance(report, dict)
            else state.get("final_answer", ""),
            findings=report.get("findings", state.get("findings", []))
            if isinstance(report, dict)
            else state.get("findings", []),
            evidence=formatted_evidence,
            sources=report.get("sources", state.get("visited_urls", []))
            if isinstance(report, dict)
            else state.get("visited_urls", []),
            limitations=report.get("limitations", state.get("gaps", []))
            if isinstance(report, dict)
            else state.get("gaps", []),
            execution=ExecutionMetricsResponse(
                iterations=exec_meta.get("iterations", state.get("iteration_count", 0)),
                llm_calls=exec_meta.get("llm_call_count", state.get("llm_call_count", 0)),
                search_queries=exec_meta.get("search_queries", state.get("search_query_count", 0)),
                pages_scraped=exec_meta.get("pages_scraped", state.get("scraped_page_count", 0)),
                execution_time_seconds=float(exec_meta.get("execution_time_seconds", 0.0)),
                termination_reason=str(
                    exec_meta.get("termination_reason")
                    or state.get("termination_reason")
                    or "VALIDATED"
                ),
            ),
        )
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("api_research_unhandled_error", error=str(exc))
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="An internal error occurred while processing the research task.",
        ) from exc
