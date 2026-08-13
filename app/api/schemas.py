"""Pydantic schemas for FastAPI endpoints."""

from typing import Any

from pydantic import BaseModel, Field


class ResearchRequest(BaseModel):
    """Request schema for POST /api/research."""

    query: str = Field(
        ...,
        description="The research query or topic to investigate.",
        json_schema_extra={
            "example": "Compare PostgreSQL and MongoDB for a real-time chat application"
        },
    )


class HealthResponse(BaseModel):
    """Response schema for GET /health."""

    status: str = "ok"
    service: str = "atlas-agent"


class ExecutionMetricsResponse(BaseModel):
    """Execution metrics metadata schema."""

    iterations: int = 0
    llm_calls: int = 0
    search_queries: int = 0
    pages_scraped: int = 0
    execution_time_seconds: float = 0.0
    termination_reason: str = "VALIDATED"


class ResearchResponse(BaseModel):
    """Response schema for POST /api/research."""

    task: str
    research_status: str
    validation_passed: bool
    validation_score: float
    summary: str
    findings: list[str] = Field(default_factory=list)
    evidence: list[dict[str, Any]] = Field(default_factory=list)
    sources: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    execution: ExecutionMetricsResponse
