"""The evaluation workflow: wires the eight agents into one DAG.

    A(1..N) ─► H1(1..N) ─┐
                         ├─► C(c) ─┐
    B ───────────────────┤         ├─► E(c) ─► F ─► G(1..N) ─► H2
                         └─► D(c) ─┘

Every run builds the full DAG; content-addressed caching makes re-ranking
cheap: when only weights change, A-E come straight from the cache (shown as
"cached" in the execution view) and only F, G, H2 execute.
"""
from __future__ import annotations

import hashlib
import json
import tempfile
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from pydantic import BaseModel

from ..agents.experience import ExperienceQualificationAgent
from ..agents.gap_detection import GapDetectionAgent
from ..agents.job_intel import JobIntelligenceAgent
from ..agents.qa import QualityAssuranceAgent
from ..agents.ranking import CandidateRankingAgent
from ..agents.report import EvaluationReportAgent
from ..agents.resume_intel import ResumeIntelligenceAgent
from ..agents.skill_match import SkillMatchingAgent
from ..config import get_settings
from ..llm.provider import LLMProvider, NullProvider, init_provider
from ..schemas import (
    CandidateBundle,
    CandidateReport,
    ExperienceAssessment,
    GapReport,
    JobInput,
    JobProfile,
    QAReport,
    Ranking,
    ResumeAnalysis,
    RunSummary,
    ScoringConfig,
    SkillMatchResult,
    StoredUpload,
)
from .engine import Correction, EventSink, Orchestrator, TaskSpec, now_iso

EXTRACTOR_VERSION = "a1"
MATCHER_VERSION = "c1"

AGENTS = {
    "resume_intelligence": ResumeIntelligenceAgent(),
    "job_intelligence": JobIntelligenceAgent(),
    "skill_matching": SkillMatchingAgent(),
    "experience_qualification": ExperienceQualificationAgent(),
    "gap_detection": GapDetectionAgent(),
    "candidate_ranking": CandidateRankingAgent(),
    "evaluation_report": EvaluationReportAgent(),
    "quality_assurance": QualityAssuranceAgent(),
}

OUTPUT_TYPES: Dict[str, type[BaseModel]] = {
    m.__name__: m
    for m in (
        ResumeAnalysis,
        JobProfile,
        SkillMatchResult,
        ExperienceAssessment,
        GapReport,
        Ranking,
        CandidateReport,
        QAReport,
    )
}


def _h(*parts: Any) -> str:
    return hashlib.sha256(json.dumps(parts, sort_keys=True, default=str).encode()).hexdigest()[:24]


def agent_cards() -> List[dict]:
    order = [
        "resume_intelligence",
        "job_intelligence",
        "skill_matching",
        "experience_qualification",
        "gap_detection",
        "candidate_ranking",
        "evaluation_report",
        "quality_assurance",
    ]
    letters = "ABCDEFGH"
    return [{"letter": letters[i], **AGENTS[n].card()} for i, n in enumerate(order)]


@dataclass
class RunArtifacts:
    run: RunSummary
    job: Optional[JobProfile]
    analyses: Dict[str, ResumeAnalysis] = field(default_factory=dict)  # candidate_id ->
    extraction_qa: Dict[str, QAReport] = field(default_factory=dict)
    skills: Dict[str, SkillMatchResult] = field(default_factory=dict)
    experience: Dict[str, ExperienceAssessment] = field(default_factory=dict)
    gaps: Dict[str, GapReport] = field(default_factory=dict)
    ranking: Optional[Ranking] = None
    reports: Dict[str, CandidateReport] = field(default_factory=dict)
    qa_final: Optional[QAReport] = None
    outputs: Dict[str, BaseModel] = field(default_factory=dict)
    orchestrator: Optional[Orchestrator] = None


def build_dag(
    orch: Orchestrator,
    *,
    job_id: str,
    uploads: List[StoredUpload],
    job_input: JobInput,
    config: ScoringConfig,
    previous: Optional[Ranking],
    llm: LLMProvider,
) -> None:
    llm_tag = f"{llm.name}:{llm.model}" if llm.available else "none"
    credit = (config.claimed_skill_credit, config.related_skill_credit, config.transferable_skill_credit)
    b_key = "B:" + _h(job_input.model_dump(), llm_tag)

    orch.add(
        TaskSpec(
            "B",
            AGENTS["job_intelligence"],
            lambda out: {"job_input": job_input},
            cache_key=b_key,
        )
    )
    cands = []
    for up in uploads:
        c = up.candidate_id
        a_key = "A:" + _h(up.sha256, c, EXTRACTOR_VERSION, llm_tag)
        orch.add(TaskSpec(f"A:{c}", AGENTS["resume_intelligence"], (lambda u: lambda out: {"upload": u})(up), candidate_id=c, cache_key=a_key))
        orch.add(
            TaskSpec(
                f"H1:{c}",
                AGENTS["quality_assurance"],
                (lambda c: lambda out: {"stage": "extraction", "resume": out[f"A:{c}"]})(c),
                deps=[f"A:{c}"],
                candidate_id=c,
                correction=(
                    lambda c: lambda qa: Correction(f"A:{c}", {"strategy": "llm_assist"}, "weak extraction: re-run with LLM assistance")
                    if getattr(qa, "correction_requested", False) and llm.available
                    else None
                )(c),
            )
        )
        orch.add(
            TaskSpec(
                f"C:{c}",
                AGENTS["skill_matching"],
                (lambda c: lambda out: {"resume": out[f"A:{c}"], "job": out["B"], "config": config})(c),
                deps=[f"H1:{c}", "B"],
                candidate_id=c,
                cache_key="C:" + _h(a_key, b_key, credit, MATCHER_VERSION),
            )
        )
        orch.add(
            TaskSpec(
                f"D:{c}",
                AGENTS["experience_qualification"],
                (lambda c: lambda out: {"resume": out[f"A:{c}"], "job": out["B"]})(c),
                deps=[f"H1:{c}", "B"],
                candidate_id=c,
                cache_key="D:" + _h(a_key, b_key, MATCHER_VERSION),
            )
        )
        orch.add(
            TaskSpec(
                f"E:{c}",
                AGENTS["gap_detection"],
                (
                    lambda c: lambda out: {
                        "resume": out[f"A:{c}"],
                        "job": out["B"],
                        "skills": out[f"C:{c}"],
                        "experience": out[f"D:{c}"],
                        "extraction_qa": out.get(f"H1:{c}"),
                    }
                )(c),
                deps=[f"C:{c}", f"D:{c}"],
                candidate_id=c,
                cache_key="E:" + _h(a_key, b_key, credit, MATCHER_VERSION),
            )
        )
        cands.append(c)

    def bundles_from(out: Dict[str, BaseModel]) -> List[CandidateBundle]:
        bs = []
        for c in cands:
            if f"E:{c}" in out:
                bs.append(
                    CandidateBundle(
                        resume=out[f"A:{c}"],
                        skills=out[f"C:{c}"],
                        experience=out[f"D:{c}"],
                        gaps=out[f"E:{c}"],
                        extraction_qa=out.get(f"H1:{c}"),
                    )
                )
        if not bs:
            raise ValueError("no candidate completed evaluation")
        return bs

    orch.add(
        TaskSpec(
            "F",
            AGENTS["candidate_ranking"],
            lambda out: {"job": out["B"], "config": config, "bundles": bundles_from(out), "job_id": job_id, "previous": previous},
            deps=["B"],
            soft_deps=[f"E:{c}" for c in cands],
        )
    )
    for c in cands:
        orch.add(
            TaskSpec(
                f"G:{c}",
                AGENTS["evaluation_report"],
                (
                    lambda c: lambda out: {
                        "job": out["B"],
                        "ranking": out["F"],
                        "bundle": next(b for b in bundles_from(out) if b.candidate_id == c),
                    }
                )(c),
                deps=["F", f"E:{c}"],
                candidate_id=c,
            )
        )
    orch.add(
        TaskSpec(
            "H2",
            AGENTS["quality_assurance"],
            lambda out: {
                "stage": "final",
                "ranking": out["F"],
                "reports": [out[f"G:{c}"] for c in cands if f"G:{c}" in out],
                "bundles": bundles_from(out),
                "config": config,
            },
            deps=["F"],
            soft_deps=[f"G:{c}" for c in cands],
        )
    )


def collect(orch: Orchestrator, run: RunSummary) -> RunArtifacts:
    out = orch.outputs
    art = RunArtifacts(run=run, job=out.get("B"), outputs=dict(out), orchestrator=orch)  # type: ignore[arg-type]
    for tid, val in out.items():
        prefix, _, cid = tid.partition(":")
        if prefix == "A":
            art.analyses[cid] = val  # type: ignore[assignment]
        elif prefix == "H1":
            art.extraction_qa[cid] = val  # type: ignore[assignment]
        elif prefix == "C":
            art.skills[cid] = val  # type: ignore[assignment]
        elif prefix == "D":
            art.experience[cid] = val  # type: ignore[assignment]
        elif prefix == "E":
            art.gaps[cid] = val  # type: ignore[assignment]
        elif prefix == "G":
            art.reports[cid] = val  # type: ignore[assignment]
    art.ranking = out.get("F")  # type: ignore[assignment]
    art.qa_final = out.get("H2")  # type: ignore[assignment]
    return art


async def execute_run(
    *,
    run_id: str,
    job_id: str,
    kind: str,
    uploads: List[StoredUpload],
    job_input: JobInput,
    config: ScoringConfig,
    previous: Optional[Ranking],
    llm: LLMProvider,
    sink: Optional[EventSink] = None,
    cache_get: Optional[Callable[[str], Optional[BaseModel]]] = None,
    cache_put: Optional[Callable[[str, BaseModel], None]] = None,
    on_start: Optional[Callable[[RunSummary], Any]] = None,
    on_orchestrator: Optional[Callable[[Orchestrator], Any]] = None,
) -> RunArtifacts:
    s = get_settings()
    orch = Orchestrator(
        run_id,
        llm,
        max_concurrency=s.max_concurrency,
        timeout_s=s.agent_timeout_s,
        retries=s.agent_retries,
        sink=sink,
        cache_get=cache_get,
        cache_put=cache_put,
    )
    build_dag(orch, job_id=job_id, uploads=uploads, job_input=job_input, config=config, previous=previous, llm=llm)
    run = RunSummary(
        run_id=run_id,
        job_id=job_id,
        kind=kind,  # type: ignore[arg-type]
        status="running",
        job_version=job_input.version,
        config_version=config.version,
        created_at=now_iso(),
        candidate_ids=[u.candidate_id for u in uploads],
        tasks=list(orch.records.values()),
        llm=llm.describe(),
    )
    if on_start:
        on_start(run)
    if on_orchestrator:
        on_orchestrator(orch)
    import time

    t0 = time.perf_counter()
    await orch.execute()
    recs = list(orch.records.values())
    failed = [r for r in recs if r.status in ("failed", "skipped")]
    run.tasks = recs
    run.finished_at = now_iso()
    run.duration_ms = int((time.perf_counter() - t0) * 1000)
    run.status = "succeeded" if not failed else ("partial" if "F" in orch.outputs else "failed")
    run.ranking_id = orch.outputs["F"].ranking_id if "F" in orch.outputs else None  # type: ignore[attr-defined]
    run.llm = llm.describe()
    by_agent: Dict[str, Dict[str, Any]] = {}
    for r in recs:
        a = by_agent.setdefault(r.agent, {"tasks": 0, "ms": 0, "cached": 0, "failed": 0})
        a["tasks"] += 1
        a["ms"] += r.duration_ms or 0
        a["cached"] += r.status == "cached"
        a["failed"] += r.status in ("failed", "skipped")
    run.stats = {"by_agent": by_agent, "tasks": len(recs), "failed": len(failed), "messages": len(orch.messages)}
    return collect(orch, run)


# ------------------------------------------------------------------ offline
@dataclass
class OfflineResult(RunArtifacts):
    candidate_by_file: Dict[str, str] = field(default_factory=dict)


async def evaluate_offline(
    job_title: str,
    job_text: str,
    files: List[Path],
    *,
    config: Optional[ScoringConfig] = None,
    llm_mode: str = "none",
    requirements=None,
) -> OfflineResult:
    """Run the whole multi-agent evaluation without the API/database (benchmarks, CLI)."""
    from ..security.uploads import sniff_media_type

    llm = NullProvider() if llm_mode == "none" else await init_provider(llm_mode)
    uploads, by_file = [], {}
    for i, f in enumerate(files):
        data = Path(f).read_bytes()
        cid = f"c{i + 1:02d}_" + hashlib.sha1(Path(f).name.encode()).hexdigest()[:6]
        uploads.append(
            StoredUpload(
                document_id="d_" + hashlib.sha256(data).hexdigest()[:16],
                candidate_id=cid,
                file_name=Path(f).name,
                media_type=sniff_media_type(data, Path(f).name) or "application/octet-stream",
                sha256=hashlib.sha256(data).hexdigest(),
                size_bytes=len(data),
                path=str(Path(f).resolve()),
            )
        )
        by_file[Path(f).name] = cid
    job_input = JobInput(job_id="offline", version=1, title=job_title, description=job_text, requirements=requirements)
    art = await execute_run(
        run_id="offline_" + uuid.uuid4().hex[:8],
        job_id="offline",
        kind="full",
        uploads=uploads,
        job_input=job_input,
        config=config or ScoringConfig(),
        previous=None,
        llm=llm,
    )
    res = OfflineResult(**{k: getattr(art, k) for k in art.__dataclass_fields__})
    res.candidate_by_file = by_file
    # re-key analyses by file name for convenience (benchmarks look up by file)
    res.analyses = {f: art.analyses[c] for f, c in by_file.items() if c in art.analyses}
    return res
