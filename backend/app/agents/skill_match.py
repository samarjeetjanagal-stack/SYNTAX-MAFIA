"""Agent C: Contextual Skill Matching."""
from __future__ import annotations

import asyncio

from ..engine.matching import match_skills
from ..schemas.evaluation import ScoringConfig, SkillMatchResult
from ..schemas.job import JobProfile
from ..schemas.resume import ResumeAnalysis
from .base import Agent, AgentContext


class SkillMatchingAgent(Agent):
    name = "skill_matching"
    title = "Contextual Skill Matching"
    description = (
        "Matches every skill requirement (with any-of alternatives) against the candidate: exact, "
        "synonym, related or transferable, weighted by whether the skill is demonstrated in roles/projects "
        "or only claimed. Falls back to a full-text scan when the extractor missed a skill. "
        "Every credited match cites resume lines."
    )
    output_type = SkillMatchResult
    uses_llm = False

    async def run(
        self, ctx: AgentContext, resume: ResumeAnalysis, job: JobProfile, config: ScoringConfig | None = None, **_: object
    ) -> SkillMatchResult:
        return await asyncio.to_thread(match_skills, resume, job, config or ScoringConfig())

    def summarize(self, output: SkillMatchResult) -> str:  # type: ignore[override]
        def frac(prio: str) -> str:
            ms = [m for m in output.matches if m.priority.value == prio]
            ok = sum(1 for m in ms if m.match_type in ("exact", "synonym"))
            return f"{ok}/{len(ms)}"

        return f"mandatory {frac('mandatory')} · preferred {frac('preferred')}"
