"""Agent E: Information Gap Detection."""
from __future__ import annotations

import asyncio
from typing import Optional

from ..engine.gaps import detect_gaps
from ..schemas.evaluation import ExperienceAssessment, GapReport, QAReport, SkillMatchResult
from ..schemas.job import JobProfile
from ..schemas.resume import ResumeAnalysis
from .base import Agent, AgentContext


class GapDetectionAgent(Agent):
    name = "gap_detection"
    title = "Information Gap Detection"
    description = (
        "Finds missing, unextracted and ambiguous information (skills, dates, contact, certifications) "
        "and labels each gap absent / not_extracted / ambiguous."
    )
    output_type = GapReport
    uses_llm = False

    async def run(
        self,
        ctx: AgentContext,
        resume: ResumeAnalysis,
        job: JobProfile,
        skills: SkillMatchResult,
        experience: ExperienceAssessment,
        extraction_qa: Optional[QAReport] = None,
        **_: object,
    ) -> GapReport:
        return await asyncio.to_thread(detect_gaps, resume, job, skills, experience, extraction_qa)

    def summarize(self, output: GapReport) -> str:  # type: ignore[override]
        crit = sum(1 for g in output.gaps if g.severity.value == "critical")
        warn = sum(1 for g in output.gaps if g.severity.value == "warning")
        nx = sum(1 for g in output.gaps if g.status == "not_extracted")
        return f"{crit} critical · {warn} warning{'s' if warn != 1 else ''} · {nx} not extracted"
