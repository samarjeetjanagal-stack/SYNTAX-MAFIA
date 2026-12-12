"""Agent G: Evaluation Report (evidence-backed claims + Markdown; PDF on demand)."""
from __future__ import annotations

import asyncio

from ..engine.reporting import build_report
from ..schemas.evaluation import CandidateBundle, CandidateReport, Ranking
from ..schemas.job import JobProfile
from .base import Agent, AgentContext


class EvaluationReportAgent(Agent):
    name = "evaluation_report"
    title = "Evaluation Report"
    description = (
        "Writes a per-candidate report: score breakdown, matched skills with quoted evidence, gaps, "
        "experience/education, confidence and human-review flags. Every strength cites resume lines."
    )
    output_type = CandidateReport
    uses_llm = False

    async def run(
        self, ctx: AgentContext, job: JobProfile, ranking: Ranking, bundle: CandidateBundle, **_: object
    ) -> CandidateReport:
        return await asyncio.to_thread(build_report, job, ranking, bundle)

    def summarize(self, output: CandidateReport) -> str:
        n_ev = sum(1 for c in output.claims if c.evidence)
        return f"{output.candidate_name}: {output.headline} · {len(output.claims)} claims ({n_ev} evidenced)"
