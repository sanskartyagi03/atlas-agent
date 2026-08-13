"""Pydantic schemas for Supervisor dynamic routing decisions."""

from typing import Literal

from pydantic import BaseModel


class SupervisorDecision(BaseModel):
    """Structured decision returned by Supervisor Agent to direct graph transitions."""

    next_agent: Literal[
        "planner",
        "search",
        "scraper",
        "data_processor",
        "researcher",
        "validator",
        "writer",
        "finish",
    ]
    reason: str
    should_finish: bool = False
