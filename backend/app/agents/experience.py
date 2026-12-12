"""Agent D: Experience & Qualification."""
from __future__ import annotations

import asyncio
from typing import Optional

from ..engine.experience import assess_experience
from ..schemas.evaluation import ExperienceAssessment
from ..schemas.job import JobProfile
from ..schemas.resume import ResumeAnalysis
from .base import Agent, AgentContext


def _years(months: Optional[int]) -> str:
    return "?" if months is None else f"{months / 12:.1f}y"


_EDU_WORDS = ("degree", "education", "bachelor", "master", "phd", "doctorate", "diploma")


def _is_edu(rid: str, label: str) -> bool:
    return rid.startswith("edu") or any(w in label.lower() for w in _EDU_WORDS)


class ExperienceQualificationAgent(Agent):
    name = "experience_qualification"
    title = "Experience & Qualification"
    description = (
        "Judges role relevance, relevant vs total years, and checks experience, education and "
        "certification requirements with line-level evidence."
    )
    output_type = ExperienceAssessment
    uses_llm = False

    async def run(self, ctx: AgentContext, resume: ResumeAnalysis, job: JobProfile, **_: object) -> ExperienceAssessment:
        return await asyncio.to_thread(assess_experience, resume, job)

    def summarize(self, output: ExperienceAssessment) -> str:  # type: ignore[override]
        edu = next((c.status.replace("_", " ") for c in output.requirement_checks if _is_edu(c.requirement_id, c.label)), None)
        if edu is None:
            edu = "n/a"
        return f"{_years(output.relevant_months)} relevant / {_years(output.total_months)} total · edu {edu}"
