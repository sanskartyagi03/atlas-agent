"""Pydantic schemas for research planning, analysis, validation, and final report outputs."""

from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.agent import EvidenceItem, ExecutionMetadata


class ResearchPlan(BaseModel):
    """Actionable multi-step plan produced by Planner Agent."""

    objective: str
    steps: list[str] = Field(default_factory=list)
    search_queries: list[str] = Field(default_factory=list)


class ResearchOutput(BaseModel):
    """Structured evidence extraction produced by Research Agent."""

    findings: list[str] = Field(default_factory=list)
    evidence: list[EvidenceItem] = Field(default_factory=list)
    contradictions: list[str] = Field(default_factory=list)
    gaps: list[str] = Field(default_factory=list)
    sufficient_information: bool = False


class ValidationResult(BaseModel):
    """Quality and completeness evaluation produced by Validator Agent."""

    passed: bool
    completeness_score: float = Field(ge=0.0, le=1.0)
    evidence_score: float = Field(ge=0.0, le=1.0)
    source_diversity_score: float = Field(ge=0.0, le=1.0)
    missing_information: list[str] = Field(default_factory=list)
    reason: str
    recommended_next_action: Literal["finish", "search_more", "replan"]


class FinalReport(BaseModel):
    """End result delivered by Writer Agent with explicit status and termination metadata."""

    task: str
    summary: str
    findings: list[str] = Field(default_factory=list)
    evidence: list[EvidenceItem] = Field(default_factory=list)
    contradictions: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    sources: list[str] = Field(default_factory=list)
    research_status: str = "COMPLETED"
    validation_passed: bool = True
    termination_reason: str = "VALIDATED"
    execution: ExecutionMetadata
