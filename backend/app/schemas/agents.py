"""Contracts for orchestration: tasks, messages between agents and run state."""
from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional

from pydantic import Field

from .common import StrictModel

TaskStatus = Literal["pending", "running", "succeeded", "failed", "skipped", "cached"]
RunStatus = Literal["queued", "running", "succeeded", "partial", "failed"]
RunKind = Literal["full", "rescore", "requirements_changed"]

AGENT_NAMES = (
    "resume_intelligence",
    "job_intelligence",
    "skill_matching",
    "experience_qualification",
    "gap_detection",
    "candidate_ranking",
    "evaluation_report",
    "quality_assurance",
)


class AgentMessage(StrictModel):
    """Envelope for everything that travels between agents via the orchestrator."""

    message_id: str
    run_id: str
    task_id: str
    sender: str
    recipient: str
    kind: Literal["task", "result", "error", "qa_feedback", "correction", "message", "warning", "finding"]
    payload_type: str
    payload: Dict[str, Any] = Field(default_factory=dict)
    created_at: str


class TaskRecord(StrictModel):
    task_id: str
    agent: str
    candidate_id: Optional[str] = None
    depends_on: List[str] = Field(default_factory=list)
    status: TaskStatus = "pending"
    attempts: int = 0
    started_at: Optional[str] = None
    finished_at: Optional[str] = None
    duration_ms: Optional[int] = None
    error: Optional[str] = None
    output_type: Optional[str] = None
    summary: Optional[str] = None


class RunEvent(StrictModel):
    seq: int
    run_id: str
    ts: str
    type: Literal[
        "run_started",
        "task_started",
        "task_succeeded",
        "task_failed",
        "task_retry",
        "task_cached",
        "task_skipped",
        "qa_correction",
        "message",
        "run_finished",
    ]
    task_id: Optional[str] = None
    agent: Optional[str] = None
    candidate_id: Optional[str] = None
    detail: Optional[str] = None
    data: Dict[str, Any] = Field(default_factory=dict)


class RunSummary(StrictModel):
    run_id: str
    job_id: str
    kind: RunKind
    status: RunStatus
    job_version: int
    config_version: int
    created_at: str
    finished_at: Optional[str] = None
    duration_ms: Optional[int] = None
    candidate_ids: List[str] = Field(default_factory=list)
    tasks: List[TaskRecord] = Field(default_factory=list)
    ranking_id: Optional[str] = None
    llm: Dict[str, Any] = Field(default_factory=dict)
    stats: Dict[str, Any] = Field(default_factory=dict)
