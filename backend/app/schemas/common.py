"""Shared building blocks for every data contract.

Evidence is the backbone of the system: every extracted fact, every match and
every report claim points back to the exact lines of the source document it
came from. Nothing is credited to a candidate without an Evidence record.
"""
from __future__ import annotations

from enum import Enum
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


class StrictModel(BaseModel):
    """Base for all contracts: unknown fields are rejected so agents cannot
    silently pass malformed data to each other."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class Evidence(StrictModel):
    """A pointer to a span of a source document."""

    source: Literal["resume", "job"]
    doc_id: str
    section: Optional[str] = None
    line_start: int = Field(ge=0, description="0-based first line of the span")
    line_end: int = Field(ge=0, description="0-based last line of the span (inclusive)")
    text: str = Field(description="The exact source text of the span (trimmed)")

    def key(self) -> tuple:
        return (self.source, self.doc_id, self.line_start, self.line_end)


class ExtractionMethod(str, Enum):
    RULES = "rules"
    LLM = "llm"
    HYBRID = "hybrid"


class Priority(str, Enum):
    MANDATORY = "mandatory"
    PREFERRED = "preferred"


class Severity(str, Enum):
    CRITICAL = "critical"
    WARNING = "warning"
    INFO = "info"


Confidence = float  # always in [0, 1]
