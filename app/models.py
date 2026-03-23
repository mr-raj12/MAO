"""Pydantic models for request/response, plan tasks, and execution state."""

from __future__ import annotations

import uuid
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


# ── API Request / Response ───────────────────────────────────────────

class ProcessRequest(BaseModel):
    """Incoming natural-language request from the user."""
    input: str = Field(..., examples=["Cancel my order #9921 and email me the confirmation at user@example.com."])


class ProcessResponse(BaseModel):
    """Final response returned to the caller."""
    status: str  # "success" | "partial_failure" | "failure"
    plan: list[TaskStep]
    results: list[StepResult]
    message: str


# ── Plan / DAG Models ────────────────────────────────────────────────

class StepStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    SKIPPED = "skipped"


class TaskStep(BaseModel):
    """One step in the execution plan produced by the planner."""
    id: str = Field(default_factory=lambda: uuid.uuid4().hex[:8])
    tool: str                          # e.g. "cancel_order", "send_email"
    args: dict[str, Any]               # arguments for the tool
    depends_on: list[str] = Field(default_factory=list)  # ids of steps this depends on
    status: StepStatus = StepStatus.PENDING


class StepResult(BaseModel):
    """Outcome of executing a single step."""
    step_id: str
    tool: str
    status: StepStatus
    output: str | None = None
    error: str | None = None


# Forward-ref rebuild (ProcessResponse references TaskStep / StepResult)
ProcessResponse.model_rebuild()
