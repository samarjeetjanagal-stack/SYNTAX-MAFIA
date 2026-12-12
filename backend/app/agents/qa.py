"""Agent H: Quality Assurance & Verification (extraction stage and final stage)."""
from __future__ import annotations

import asyncio
from typing import List, Optional

from ..engine.qa import qa_extraction, qa_final
from ..schemas.evaluation import CandidateBundle, CandidateReport, QAReport, Ranking, ScoringConfig
from ..schemas.resume import ResumeAnalysis
from .base import Agent, AgentContext


class QualityAssuranceAgent(Agent):
    name = "quality_assurance"
    title = "Quality Assurance & Verification"
    description = (
        "Extraction stage: verifies evidence spans, sections, durations, protected attributes and injection text, "
        "and may request one corrective re-extraction. Final stage: recomputes every score, checks ranks, versions "
        "and that every report claim is backed by evidence from the resume."
    )
    output_type = QAReport
    uses_llm = False

    async def run(
        self,
        ctx: AgentContext,
        stage: str,
        resume: Optional[ResumeAnalysis] = None,
        ranking: Optional[Ranking] = None,
        reports: Optional[List[CandidateReport]] = None,
        bundles: Optional[List[CandidateBundle]] = None,
        config: Optional[ScoringConfig] = None,
        **_: object,
    ) -> QAReport:
        if stage == "extraction":
            if resume is None:
                raise ValueError("extraction QA needs 'resume'")
            return await asyncio.to_thread(qa_extraction, resume)
        if stage == "final":
            if ranking is None:
                raise ValueError("final QA needs 'ranking'")
            return await asyncio.to_thread(
                qa_final, ranking, list(reports or []), list(bundles or []), config or ScoringConfig()
            )
        raise ValueError(f"unknown QA stage {stage!r}")

    def summarize(self, output: QAReport) -> str:
        crit = sum(1 for c in output.checks if not c.passed and c.severity == "critical")
        if crit:
            return f"{crit} critical failure{'s' if crit != 1 else ''}"
        ok = sum(1 for c in output.checks if c.passed)
        return f"{ok}/{len(output.checks)} checks passed"
