"""Scoring, ranking and reporting with hand-built schema objects."""
import asyncio

import pytest

from app.engine.reporting import build_report, render_pdf
from app.engine.scoring import evaluate_candidate, rank_candidates
from app.engine.text import make_evidence
from app.schemas import (
    CandidateBundle,
    CandidateProfile,
    ContactInfo,
    DocumentLine,
    ExperienceAssessment,
    ExtractionReport,
    FieldValue,
    Gap,
    GapReport,
    JobProfile,
    Ranking,
    Requirement,
    RequirementCheck,
    ResumeAnalysis,
    ScoringConfig,
    Section,
    SkillMatch,
    SkillMatchResult,
    SkillMention,
    SourceDocument,
)

JOB = JobProfile(
    job_id="job1",
    version=1,
    title="Backend Engineer",
    raw_text="Backend engineer",
    requirements=[
        Requirement(requirement_id="skill:python", kind="skill", label="Python", priority="mandatory", skill_id="python"),
        Requirement(requirement_id="skill:sql", kind="skill", label="SQL", priority="mandatory", skill_id="sql"),
        Requirement(requirement_id="skill:docker", kind="skill", label="Docker", priority="preferred", skill_id="docker"),
        Requirement(requirement_id="exp:total", kind="experience", label="3+ years experience", priority="mandatory", min_years=3),
    ],
)


def make_bundle(
    cid,
    name,
    *,
    skills=("python", "sql", "docker"),
    match_types=None,
    exp_met=True,
    exp_score=0.8,
    edu=0.5,
    proj=0.5,
    gaps=(),
    field_conf=None,
):
    """skills: which canonical skills the resume contains; match_types overrides per skill."""
    match_types = match_types or {}
    lines = [name, f"{name.lower().replace(' ', '.')}@mail.com", "Skills", "Python, SQL, Docker",
             "Experience", "Engineer at Acme 2020-01 - 2024-12", "Built Python services on SQL databases"]
    doc = SourceDocument(
        document_id=f"doc_{cid}", file_name=f"{cid}.txt", media_type="text/plain", sha256="0" * 64, size_bytes=100,
        lines=[DocumentLine(index=i, text=t) for i, t in enumerate(lines)],
    )
    ev = lambda i, sec=None: make_evidence(doc.lines, i, doc_id=doc.document_id, section=sec)  # noqa: E731
    mentions = [
        SkillMention(skill_id=s, name=s.capitalize(), contexts=["skills_section", "experience"], evidence=[ev(3, "skills")])
        for s in skills
    ]
    profile = CandidateProfile(
        candidate_id=cid, document_id=doc.document_id, file_name=doc.file_name,
        contact=ContactInfo(
            name=FieldValue(value=name, confidence=0.9, evidence=[ev(0, "header")]),
            email=FieldValue(value=lines[1], confidence=0.9, evidence=[ev(1, "header")]),
        ),
        sections=[Section(name="header", line_start=0, line_end=1), Section(name="skills", line_start=2, line_end=3),
                  Section(name="experience", line_start=4, line_end=6)],
        skills=mentions,
        extraction=ExtractionReport(method="rules", unassigned_line_ratio=0.0,
                                    field_confidence=field_conf if field_conf is not None else {"name": 0.9, "experience": 0.8}),
    )
    matches = []
    for r in JOB.requirements:
        if r.kind != "skill":
            continue
        mt = match_types.get(r.skill_id, "exact" if r.skill_id in skills else "missing")
        score = {"exact": 1.0, "synonym": 1.0, "related": 0.5, "transferable": 0.25, "missing": 0.0}[mt]
        matches.append(SkillMatch(
            requirement_id=r.requirement_id, requirement_label=r.label, priority=r.priority, match_type=mt,
            matched_skill_id=r.skill_id if mt != "missing" else None,
            matched_skill_name=r.skill_id.capitalize() if mt != "missing" else None,
            evidence_strength="demonstrated" if mt != "missing" else "none", similarity=1.0 if mt != "missing" else 0.0,
            score=score, rationale="test", evidence=[ev(6, "experience")] if mt != "missing" else [],
        ))
    n_mand = sum(1 for m in matches if m.priority == "mandatory")
    skills_res = SkillMatchResult(
        candidate_id=cid, job_version=1, matches=matches,
        mandatory_coverage=sum(1 for m in matches if m.priority == "mandatory" and m.score > 0) / n_mand,
        preferred_coverage=sum(1 for m in matches if m.priority == "preferred" and m.score > 0),
    )
    exp = ExperienceAssessment(
        candidate_id=cid, job_version=1, total_months=60, relevant_months=60,
        requirement_checks=[RequirementCheck(
            requirement_id="exp:total", label="3+ years experience", priority="mandatory",
            status="met" if exp_met else "not_met", detail="60 months vs 36 required", score=1.0 if exp_met else 0.3,
            evidence=[ev(5, "experience")],
        )],
        experience_score=exp_score, education_score=edu, projects_certs_score=proj,
        explanations={"experience": "60 relevant months"},
    )
    return CandidateBundle(
        resume=ResumeAnalysis(document=doc, profile=profile),
        skills=skills_res, experience=exp,
        gaps=GapReport(candidate_id=cid, job_version=1, gaps=list(gaps)),
    )


def crit(ev, name):
    return next(c for c in ev.criteria if c.criterion == name)


# ------------------------------------------------------------------ arithmetic
def test_arithmetic_full_candidate():
    cfg = ScoringConfig()
    ev = evaluate_candidate(make_bundle("c1", "Asha Rao"), JOB, cfg)
    w = cfg.normalized_weights()
    expected = w["required_skills"] * 1 + w["preferred_skills"] * 1 + w["experience"] * 0.8 + w["education"] * 0.5 + w["projects_certs"] * 0.5
    assert ev.weighted_sum == pytest.approx(expected)
    assert ev.mandatory_total == 3 and ev.mandatory_met == 3 and ev.penalty_factor == 1.0
    assert ev.final_score == round(100 * expected, 2)
    for c in ev.criteria:
        assert c.contribution == pytest.approx(c.raw * c.weight)
    assert crit(ev, "required_skills").evidence and "1.00" in crit(ev, "required_skills").explanation
    assert any(s.startswith("Python — exact match") for s in ev.strengths)


def test_penalize_policy_and_related_not_met():
    cfg = ScoringConfig(mandatory_policy="penalize", mandatory_penalty=0.5)
    ev = evaluate_candidate(make_bundle("c2", "Ben", skills=("python", "docker"), match_types={"sql": "related"}), JOB, cfg)
    # sql "related" -> partial credit but NOT met
    assert crit(ev, "required_skills").raw == pytest.approx(0.75)
    assert ev.mandatory_met == 2 and ev.mandatory_missing == ["SQL"]
    assert ev.penalty_factor == pytest.approx(1 - 0.5 * (1 / 3))
    assert ev.final_score == round(100 * ev.weighted_sum * ev.penalty_factor, 2)


def test_none_and_gate_policies_have_no_penalty():
    b = make_bundle("c2", "Ben", skills=("python",), exp_met=False)
    for pol in ("none", "gate"):
        ev = evaluate_candidate(b, JOB, ScoringConfig(mandatory_policy=pol))
        assert ev.penalty_factor == 1.0
        assert ev.final_score == round(100 * ev.weighted_sum, 2)
        assert ev.mandatory_met == 1


def test_gate_puts_complete_candidates_first():
    full_low = make_bundle("a", "Low Full", exp_score=0.1, edu=0.0, proj=0.0)
    partial_high = make_bundle("b", "High Partial", skills=("python", "docker"), exp_score=1.0, edu=1.0, proj=1.0)
    gate = rank_candidates([partial_high, full_low], JOB, ScoringConfig(mandatory_policy="gate"), ranking_id="r", job_id="job1")
    assert [e.candidate_id for e in gate.entries] == ["a", "b"]
    assert gate.entries[0].final_score < gate.entries[1].final_score
    none = rank_candidates([partial_high, full_low], JOB, ScoringConfig(mandatory_policy="none"), ranking_id="r", job_id="job1")
    assert [e.candidate_id for e in none.entries] == ["b", "a"]


def test_weight_normalisation():
    cfg = ScoringConfig(weights={"required_skills": 1.0, "experience": 1.0})
    ev = evaluate_candidate(make_bundle("c1", "Asha"), JOB, cfg)
    assert crit(ev, "required_skills").weight == pytest.approx(0.5)
    assert crit(ev, "education").weight == 0.0
    assert sum(c.weight for c in ev.criteria) == pytest.approx(1.0)
    assert ev.weighted_sum == pytest.approx(0.5 * 1.0 + 0.5 * 0.8)


def test_no_mandatory_skills_scores_one():
    job = JOB.model_copy(update={"requirements": [r for r in JOB.requirements if not (r.kind == "skill" and r.priority == "mandatory")]})
    ev = evaluate_candidate(make_bundle("c1", "Asha"), job, ScoringConfig())
    assert crit(ev, "required_skills").raw == 1.0
    assert "no mandatory skills specified" in crit(ev, "required_skills").explanation


def test_tie_break_deterministic():
    b1, b2, b3 = make_bundle("x1", "Zoe"), make_bundle("x2", "Adam"), make_bundle("x3", "Mia", exp_score=0.5)
    cfg = ScoringConfig()
    r1 = rank_candidates([b1, b2, b3], JOB, cfg, ranking_id="r", job_id="job1")
    r2 = rank_candidates([b3, b2, b1], JOB, cfg, ranking_id="r", job_id="job1")
    assert [e.candidate_id for e in r1.entries] == [e.candidate_id for e in r2.entries] == ["x2", "x1", "x3"]
    assert [e.rank for e in r1.entries] == [1, 2, 3]
    top = r1.evaluations[0]
    assert top.tie_break and "candidate name" in top.tie_break and "Zoe" in top.tie_break
    assert r1.evaluations[2].tie_break is None
    assert "mandatory coverage" in r1.tie_break_policy


def test_tie_break_by_required_skills():
    # same final score built differently: identical bundles except name, and tie decided by coverage
    a = make_bundle("a", "Aaron")
    b = make_bundle("b", "Bella")
    # only experience counts -> scores tie
    a.skills.matches[1] = a.skills.matches[1].model_copy(update={"match_type": "missing", "score": 0.0, "evidence": [], "matched_skill_id": None})
    r = rank_candidates([a, b], JOB, ScoringConfig(weights={"experience": 1.0}, mandatory_policy="none"), ranking_id="r", job_id="j")
    assert [e.candidate_id for e in r.entries] == ["b", "a"]
    assert "mandatory coverage" in r.evaluations[0].tie_break


def test_rerank_when_weights_change_and_previous_rank():
    skills_strong = make_bundle("s", "Skilled", exp_score=0.2)
    exp_strong = make_bundle("e", "Veteran", skills=("python", "sql"), match_types={"docker": "missing"}, exp_score=1.0)
    skill_cfg = ScoringConfig(weights={"required_skills": 0.2, "preferred_skills": 0.6, "experience": 0.2})
    r1 = rank_candidates([skills_strong, exp_strong], JOB, skill_cfg, ranking_id="r1", job_id="job1")
    assert [e.candidate_id for e in r1.entries] == ["s", "e"]
    exp_cfg = ScoringConfig(version=2, weights={"required_skills": 0.1, "preferred_skills": 0.1, "experience": 0.8})
    r2 = rank_candidates([skills_strong, exp_strong], JOB, exp_cfg, ranking_id="r2", job_id="job1", previous=r1)
    assert [e.candidate_id for e in r2.entries] == ["e", "s"]
    assert {e.candidate_id: e.previous_rank for e in r2.entries} == {"e": 2, "s": 1}
    assert r2.config_version == 2 and all(ev.config_version == 2 for ev in r2.evaluations)


def test_confidence_and_human_review():
    gaps = [
        Gap(gap_id="g1", category="missing_mandatory", status="not_extracted", severity="critical",
            requirement_id="skill:sql", message="SQL appears in text but was not extracted"),
    ]
    ev = evaluate_candidate(make_bundle("c", "Cara", gaps=gaps, field_conf={"a": 0.8}), JOB, ScoringConfig())
    assert ev.confidence == pytest.approx(0.7)
    assert ev.needs_human_review and any("not extracted" in r for r in ev.review_reasons)
    ev2 = evaluate_candidate(make_bundle("d", "Dan", field_conf={}), JOB, ScoringConfig())
    assert ev2.confidence == pytest.approx(0.7) and not ev2.needs_human_review


# ------------------------------------------------------------------ reporting
def test_report_markdown_and_claims():
    bundles = [make_bundle("c1", "Asha Rao"), make_bundle("c2", "Ben", skills=("python",))]
    r = rank_candidates(bundles, JOB, ScoringConfig(), ranking_id="r", job_id="job1")
    rep = build_report(JOB, r, bundles[1])
    assert rep.rank == 2 and rep.total_candidates == 2
    assert rep.headline.startswith("Rank 2 of 2 · ") and "meets 2 of 3 mandatory requirements" in rep.headline
    md = rep.markdown
    for section in ("## Summary", "## Score breakdown", "| Criterion | Raw | Weight | Contribution |",
                    "## Matched skills", "## Missing and uncertain information", "## Experience", "## Education",
                    "## Projects & certifications", "## Confidence & human review", "no protected characteristics"):
        assert section in md, section
    assert "| required_skills |" in md and "L7:" in md
    assert all(c.evidence for c in rep.claims if c.kind in ("strength", "fact"))
    assert any(c.kind == "weakness" and "SQL" in c.text for c in rep.claims)


def test_pdf_bytes():
    b = make_bundle("c1", "Asha <Rao> & Co")
    r = rank_candidates([b], JOB, ScoringConfig(), ranking_id="r", job_id="job1")
    pdf = render_pdf(build_report(JOB, r, b))
    assert pdf.startswith(b"%PDF") and len(pdf) > 1000


def test_ranking_agent_summary():
    from app.agents.base import AgentContext
    from app.agents.ranking import CandidateRankingAgent
    from app.llm.provider import NullProvider

    agent = CandidateRankingAgent()
    ctx = AgentContext(run_id="run1", task_id="t", llm=NullProvider())
    out = asyncio.run(agent.run(ctx, job=JOB, config=ScoringConfig(), bundles=[make_bundle("c1", "Asha Rao")], job_id="job1"))
    assert isinstance(out, Ranking) and out.ranking_id == "rk_run1"
    assert agent.summarize(out).startswith("1 ranked · top: Asha Rao ")
