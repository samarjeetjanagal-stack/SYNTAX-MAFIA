"""Agent B: Job Requirement Intelligence."""
from __future__ import annotations

import asyncio

from ..engine.job_analysis import analyze_job, llm_job_assist
from ..schemas.common import Priority
from ..schemas.job import JobInput, JobProfile
from .base import Agent, AgentContext


class JobIntelligenceAgent(Agent):
    name = "job_intelligence"
    title = "Job Requirement Intelligence"
    description = (
        "Turns the job description into structured mandatory / preferred requirements "
        "(skills with any-of alternatives, minimum experience, education, certifications), "
        "each citing the JD line it came from. An LLM may propose missed skills; only those "
        "found in the JD and the taxonomy are accepted. User-edited requirements are authoritative."
    )
    output_type = JobProfile
    uses_llm = True

    async def run(self, ctx: AgentContext, job_input: JobInput, **_: object) -> JobProfile:
        profile = await asyncio.to_thread(analyze_job, job_input)
        llm = getattr(ctx, "llm", None)
        if job_input.requirements is None and llm is not None and getattr(llm, "available", False):
            profile = await llm_job_assist(job_input, profile, llm)
        return profile

    def summarize(self, output: JobProfile) -> str:  # type: ignore[override]
        mand = sum(1 for r in output.requirements if r.priority == Priority.MANDATORY)
        pref = sum(1 for r in output.requirements if r.priority == Priority.PREFERRED)
        years = next((r.min_years for r in output.requirements if r.kind == "experience" and r.min_years is not None), None)
        s = f"{mand} mandatory · {pref} preferred"
        if years is not None:
            s += f" · min {years:g}y"
        return s
