"""Agent F: Candidate Ranking (deterministic scoring, see engine/scoring.py)."""
from __future__ import annotations

import asyncio
from typing import List, Optional

from ..engine.scoring import rank_candidates
from ..schemas.evaluation import CandidateBundle, Ranking, ScoringConfig
from ..schemas.job import JobProfile
from .base import Agent, AgentContext


class CandidateRankingAgent(Agent):
    name = "candidate_ranking"
    title = "Candidate Ranking"
    description = (
        "Scores every candidate with an explainable weighted sum of five criteria times a mandatory-requirement "
        "factor, then ranks them with a deterministic tie-break."
    )
    output_type = Ranking
    uses_llm = False

    async def run(
        self,
        ctx: AgentContext,
        job: JobProfile,
        config: ScoringConfig,
        bundles: List[CandidateBundle],
        job_id: str,
        previous: Optional[Ranking] = None,
        **_: object,
    ) -> Ranking:
        return await asyncio.to_thread(
            rank_candidates, list(bundles), job, config, ranking_id=f"rk_{ctx.run_id}", job_id=job_id, previous=previous
        )

    def summarize(self, output: Ranking) -> str:
        if not output.entries:
            return "0 ranked"
        top = min(output.entries, key=lambda e: e.rank)
        return f"{len(output.entries)} ranked · top: {top.candidate_name} {top.final_score:.1f}"
