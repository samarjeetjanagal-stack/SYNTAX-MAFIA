"""Contracts for job descriptions and structured requirements (Agent B output)."""
from __future__ import annotations

from typing import List, Literal, Optional

from pydantic import Field, model_validator

from .common import Evidence, ExtractionMethod, Priority, StrictModel

RequirementKind = Literal["skill", "experience", "education", "certification"]
DegreeLevel = Literal["doctorate", "masters", "bachelors", "associate", "diploma", "high_school", "certificate"]


class Requirement(StrictModel):
    requirement_id: str = Field(description="Stable id, e.g. 'skill:python' or 'exp:total'")
    kind: RequirementKind
    label: str = Field(description="Human readable requirement")
    priority: Priority
    skill_id: Optional[str] = Field(default=None, description="Canonical skill id when kind == 'skill'")
    alternatives: List[str] = Field(
        default_factory=list, description="Other canonical skill ids that also satisfy this requirement (any-of)"
    )
    min_years: Optional[float] = Field(default=None, ge=0)
    degree_level: Optional[DegreeLevel] = None
    fields_of_study: List[str] = Field(default_factory=list)
    source: Literal["extracted", "user"] = "extracted"
    evidence: List[Evidence] = Field(default_factory=list)

    @model_validator(mode="after")
    def _kind_fields(self) -> "Requirement":
        if self.kind == "skill" and not self.skill_id:
            raise ValueError("skill requirement needs skill_id")
        return self


class JobProfile(StrictModel):
    job_id: str
    version: int = Field(ge=1)
    title: str
    raw_text: str
    requirements: List[Requirement]
    responsibilities: List[str] = Field(default_factory=list)
    domain_keywords: List[str] = Field(
        default_factory=list, description="Canonical skill ids / terms used to judge experience relevance"
    )
    seniority: Optional[Literal["intern", "junior", "mid", "senior", "lead", "principal"]] = None
    method: ExtractionMethod = ExtractionMethod.RULES
    warnings: List[str] = Field(default_factory=list)

    def by_id(self, requirement_id: str) -> Optional[Requirement]:
        return next((r for r in self.requirements if r.requirement_id == requirement_id), None)

    @model_validator(mode="after")
    def _unique_ids(self) -> "JobProfile":
        ids = [r.requirement_id for r in self.requirements]
        if len(ids) != len(set(ids)):
            raise ValueError("requirement ids must be unique")
        return self


class JobInput(StrictModel):
    """Agent B input. When `requirements` is given (user-edited), it is authoritative:
    the agent keeps it as-is and only derives domain keywords / seniority."""

    job_id: str
    version: int = Field(ge=1)
    title: str
    description: str
    requirements: Optional[List[Requirement]] = None
