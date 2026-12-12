"""Agent C: contextual skill matching on hand-built resumes."""
import asyncio

import pytest

from app.agents.base import AgentContext
from app.agents.skill_match import SkillMatchingAgent
from app.engine.matching import match_skills
from app.engine.text import make_evidence
from app.llm.provider import NullProvider
from app.schemas.common import Priority
from app.schemas.evaluation import ScoringConfig
from app.schemas.job import JobProfile, Requirement
from app.schemas.resume import (
    CandidateProfile,
    ContactInfo,
    DocumentLine,
    ExtractionReport,
    ResumeAnalysis,
    Section,
    SkillMention,
    SourceDocument,
)

LINES = [
    "Jane Doe",  # 0
    "Experience",  # 1
    "Backend Engineer, Acme 2020-2024",  # 2
    "- Deployed services on k8s and Postgres",  # 3
    "- Built a dashboard in ReactJS",  # 4
    "- Wrote APIs with Django and Terraform",  # 5
    "Skills",  # 6
    "Azure, Kafka, Figma, MongoDBB",  # 7
]
SECTIONS = [
    Section(name="header", line_start=0, line_end=0),
    Section(name="experience", heading="Experience", line_start=1, line_end=5),
    Section(name="skills", heading="Skills", line_start=6, line_end=7),
]


@pytest.fixture(autouse=True)
def _ref_date(monkeypatch):
    monkeypatch.setenv("REFERENCE_DATE", "2026-12-01")


def ev(i, section):
    return make_evidence(LINES, i, doc_id="doc1", section=section)


def mention(sid, name, raw, ctx, line, in_tax=True):
    return SkillMention(skill_id=sid, name=name, raw=raw, contexts=ctx, in_taxonomy=in_tax,
                        evidence=[ev(line, "experience" if ctx[0] == "experience" else "skills")])


def resume(skills, lines=LINES):
    doc = SourceDocument(document_id="doc1", file_name="jane.txt", media_type="text/plain", sha256="x", size_bytes=1,
                         lines=[DocumentLine(index=i, text=t) for i, t in enumerate(lines)])
    prof = CandidateProfile(candidate_id="c1", document_id="doc1", file_name="jane.txt", contact=ContactInfo(),
                            sections=SECTIONS, skills=skills,
                            extraction=ExtractionReport(method="rules", unassigned_line_ratio=0))
    return ResumeAnalysis(document=doc, profile=prof)


DEFAULT_SKILLS = [
    mention("kubernetes", "Kubernetes", ["k8s"], ["experience"], 3),
    mention("postgresql", "PostgreSQL", ["Postgres"], ["experience"], 3),
    mention("react", "React", ["ReactJS"], ["experience"], 4),
    mention("django", "Django", ["Django"], ["experience"], 5),
    mention("azure", "Microsoft Azure", ["Azure"], ["skills_section"], 7),
    mention("kafka", "Apache Kafka", ["Kafka"], ["skills_section"], 7),
    mention("figma", "Figma", ["Figma"], ["skills_section"], 7),
    mention("raw:mongodbb", "MongoDBB", ["MongoDBB"], ["skills_section"], 7, in_tax=False),
]


def req(sid, prio=Priority.MANDATORY, alts=()):
    return Requirement(requirement_id=f"skill:{sid}", kind="skill", label=sid, priority=prio, skill_id=sid,
                       alternatives=list(alts))


def job_of(*reqs):
    return JobProfile(job_id="j", version=3, title="t", raw_text="", requirements=list(reqs))


def by(res, sid):
    return next(m for m in res.matches if m.requirement_id == f"skill:{sid}")


CFG = ScoringConfig()


def test_synonyms_demonstrated_full_credit():
    res = match_skills(resume(DEFAULT_SKILLS), job_of(req("kubernetes"), req("postgresql"), req("react")), CFG)
    for sid in ("kubernetes", "postgresql", "react"):
        m = by(res, sid)
        assert m.match_type == "synonym" and m.score == 1.0 and m.evidence_strength == "demonstrated"
        assert m.similarity == 1.0 and m.evidence
    assert res.mandatory_coverage == 1.0 and res.job_version == 3


def test_exact_match():
    res = match_skills(resume(DEFAULT_SKILLS), job_of(req("django")), CFG)
    m = by(res, "django")
    assert m.match_type == "exact" and m.score == 1.0


def test_related_python_from_django():
    res = match_skills(resume(DEFAULT_SKILLS), job_of(req("python")), CFG)
    m = by(res, "python")
    assert m.match_type == "related" and m.matched_skill_id == "django"
    assert m.score == CFG.related_skill_credit
    assert 0 <= m.similarity < 1
    assert res.mandatory_coverage == 0.0  # related does not count as coverage


def test_transferable_aws_from_azure_claimed():
    res = match_skills(resume(DEFAULT_SKILLS), job_of(req("aws")), CFG)
    m = by(res, "aws")
    assert m.match_type == "transferable" and m.matched_skill_id == "azure"
    assert m.evidence_strength == "claimed"
    assert m.score == pytest.approx(CFG.transferable_skill_credit * CFG.claimed_skill_credit)


def test_claimed_vs_demonstrated_credit():
    res = match_skills(resume(DEFAULT_SKILLS), job_of(req("kafka"), req("react")), CFG)
    assert by(res, "kafka").evidence_strength == "claimed"
    assert by(res, "kafka").score == pytest.approx(CFG.claimed_skill_credit)
    assert by(res, "react").score == 1.0
    cfg = ScoringConfig(claimed_skill_credit=1.0)
    assert by(match_skills(resume(DEFAULT_SKILLS), job_of(req("kafka")), cfg), "kafka").score == 1.0


def test_missing_has_no_credit_or_evidence():
    res = match_skills(resume(DEFAULT_SKILLS), job_of(req("rust"), req("swift", Priority.PREFERRED)), CFG)
    m = by(res, "rust")
    assert m.match_type == "missing" and m.score == 0 and m.evidence == [] and m.evidence_strength == "none"
    assert res.mandatory_coverage == 0.0 and res.preferred_coverage == 0.0


def test_any_of_alternatives_best_wins():
    res = match_skills(resume(DEFAULT_SKILLS), job_of(req("mysql", alts=["postgresql"])), CFG)
    m = by(res, "mysql")
    assert m.match_type == "synonym" and m.matched_skill_id == "postgresql" and m.score == 1.0


def test_fuzzy_raw_skill():
    res = match_skills(resume(DEFAULT_SKILLS), job_of(req("mongodb")), CFG)
    m = by(res, "mongodb")
    assert m.match_type == "synonym" and m.evidence and m.similarity >= 0.9
    assert m.evidence_strength == "claimed"


def test_fulltext_fallback_when_extractor_missed():
    # Terraform appears on an experience line but the extractor did not list it
    res = match_skills(resume(DEFAULT_SKILLS), job_of(req("terraform")), CFG)
    m = by(res, "terraform")
    assert m.match_type == "exact" and m.evidence_strength == "demonstrated" and m.score == 1.0
    assert m.evidence[0].line_start == 5 and "Terraform" in m.evidence[0].text
    assert "extractor missed" in m.rationale


def test_extra_skills_and_coverage_mix():
    j = job_of(req("kubernetes"), req("python"), req("aws", Priority.PREFERRED), req("kafka", Priority.PREFERRED))
    res = match_skills(resume(DEFAULT_SKILLS), j, CFG)
    assert res.mandatory_coverage == 0.5
    assert res.preferred_coverage == 0.5
    assert "Figma" in res.extra_skills and "Django" not in res.extra_skills and "Microsoft Azure" not in res.extra_skills


def test_matched_evidence_is_copied_from_document():
    j = job_of(req("kubernetes"), req("terraform"), req("aws"))
    res = match_skills(resume(DEFAULT_SKILLS), j, CFG)
    for m in res.matches:
        for e in m.evidence:
            assert e.text == LINES[e.line_start].strip()


def test_agent_run_and_summary():
    agent = SkillMatchingAgent()
    ctx = AgentContext(run_id="r", task_id="t", llm=NullProvider())
    j = job_of(req("kubernetes"), req("python"), req("kafka", Priority.PREFERRED))
    out = asyncio.run(agent.run(ctx, resume=resume(DEFAULT_SKILLS), job=j, config=CFG))
    assert agent.summarize(out) == "mandatory 1/2 · preferred 1/1"
