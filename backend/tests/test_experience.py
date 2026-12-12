"""Agent D (experience & qualification) tests. Fixtures here are reused by test_gaps.py."""
from app.engine.text import make_evidence
from app.schemas.common import ExtractionMethod, Priority
from app.schemas.evaluation import SkillMatch, SkillMatchResult
from app.schemas.job import JobProfile, Requirement
from app.schemas.resume import (
    CandidateProfile, CertificationEntry, ContactInfo, DocumentLine, EducationEntry, ExperienceEntry,
    ExtractionReport, FieldValue, ProjectEntry, ResumeAnalysis, Section, SkillMention, SourceDocument,
)

LINES = [
    "Jane Doe",                                                   # 0
    "jane@example.com | +1 555 123 4567",                         # 1
    "Summary: Backend engineer with 5+ years building APIs.",      # 2
    "Experience",                                                 # 3
    "Senior Backend Engineer, Acme Corp, Jan 2021 - Present",     # 4
    "Built REST APIs in Python and Django on PostgreSQL",         # 5
    "Backend Developer, Beta Ltd, Jan 2018 - Dec 2020",           # 6
    "Maintained Python services and Docker deployments",          # 7
    "Barista, Coffee House, Jan 2016 - Dec 2016",                 # 8
    "Education",                                                  # 9
    "B.Tech Computer Science, State University, 2017",            # 10
    "Projects",                                                   # 11
    "Inventory API - Python, FastAPI",                            # 12
    "Certifications",                                             # 13
    "AWS Certified Solutions Architect - Amazon, 2022",           # 14
    "Skills: Python, Django, Kubernetes, Widgetcraft",             # 15
]
DOC = "doc-1"


def ev(i, j=None):
    return make_evidence([DocumentLine(index=k, text=t) for k, t in enumerate(LINES)], i, j, doc_id=DOC)


def make_resume(lines=None, **overrides) -> ResumeAnalysis:
    lines = lines or LINES
    doc = SourceDocument(
        document_id=DOC, file_name="jane.pdf", media_type="application/pdf", sha256="x", size_bytes=1,
        lines=[DocumentLine(index=i, text=t) for i, t in enumerate(lines)],
    )
    profile = dict(
        candidate_id="c1", document_id=DOC, file_name="jane.pdf",
        contact=ContactInfo(
            name=FieldValue(value="Jane Doe", confidence=1, evidence=[ev(0)]),
            email=FieldValue(value="jane@example.com", confidence=1, evidence=[ev(1)]),
            phone=FieldValue(value="+1 555 123 4567", confidence=1, evidence=[ev(1)]),
        ),
        summary=LINES[2],
        sections=[Section(name="experience", line_start=3, line_end=8)],
        education=[EducationEntry(degree="B.Tech", degree_level="bachelors", field_of_study="Computer Science",
                                  institution="State University", end="2017", confidence=0.9, evidence=[ev(10)])],
        experience=[
            ExperienceEntry(title="Senior Backend Engineer", company="Acme Corp", start="2021-01", end=None,
                            is_current=True, duration_months=71, description=[LINES[5]],
                            skills_mentioned=["python", "django", "postgresql"], confidence=0.9, evidence=[ev(4, 5)]),
            ExperienceEntry(title="Backend Developer", company="Beta Ltd", start="2018-01", end="2020-12",
                            duration_months=36, description=[LINES[7]], skills_mentioned=["python", "docker"],
                            confidence=0.9, evidence=[ev(6, 7)]),
            ExperienceEntry(title="Barista", company="Coffee House", start="2016-01", end="2016-12",
                            duration_months=12, confidence=0.9, evidence=[ev(8)]),
        ],
        projects=[ProjectEntry(name="Inventory API", skills_mentioned=["python", "fastapi"], confidence=0.9,
                               evidence=[ev(12)])],
        certifications=[CertificationEntry(name="AWS Certified Solutions Architect", issuer="Amazon", date="2022",
                                           is_complete=True, confidence=0.9, evidence=[ev(14)])],
        skills=[
            SkillMention(skill_id="python", name="Python", contexts=["skills_section", "experience"], evidence=[ev(15)]),
            SkillMention(skill_id="kubernetes", name="Kubernetes", contexts=["skills_section"], evidence=[ev(15)]),
            SkillMention(skill_id="raw:widgetcraft", name="Widgetcraft", contexts=["skills_section"], in_taxonomy=False,
                         evidence=[ev(15)]),
        ],
        total_experience_months=None,
        extraction=ExtractionReport(method=ExtractionMethod.RULES, unassigned_line_ratio=0.05),
    )
    profile.update(overrides)
    return ResumeAnalysis(document=doc, profile=CandidateProfile(**profile))


def make_job(reqs=None) -> JobProfile:
    if reqs is None:
        reqs = [
            Requirement(requirement_id="skill:python", kind="skill", label="Python", priority=Priority.MANDATORY,
                        skill_id="python"),
            Requirement(requirement_id="skill:kubernetes", kind="skill", label="Kubernetes",
                        priority=Priority.MANDATORY, skill_id="kubernetes"),
            Requirement(requirement_id="skill:docker", kind="skill", label="Docker", priority=Priority.PREFERRED,
                        skill_id="docker"),
            Requirement(requirement_id="skill:rust", kind="skill", label="Rust", priority=Priority.MANDATORY,
                        skill_id="rust"),
            Requirement(requirement_id="exp:total", kind="experience", label="5+ years of experience",
                        priority=Priority.MANDATORY, min_years=5),
            Requirement(requirement_id="edu:degree", kind="education", label="Bachelor's in Computer Science",
                        priority=Priority.MANDATORY, degree_level="bachelors", fields_of_study=["Computer Science"]),
            Requirement(requirement_id="cert:aws", kind="certification", label="AWS Certified Solutions Architect",
                        priority=Priority.PREFERRED),
        ]
    return JobProfile(job_id="j1", version=1, title="Backend Engineer", raw_text="...", requirements=reqs,
                      domain_keywords=["backend", "api"])


def match(rid, label, prio, mtype, strength="demonstrated", evidence=None, matched=None):
    return SkillMatch(
        requirement_id=rid, requirement_label=label, priority=prio, match_type=mtype, matched_skill_id=matched,
        matched_skill_name=matched, evidence_strength=strength if mtype != "missing" else "none",
        similarity=1.0 if mtype != "missing" else 0.0, score=0.0 if mtype == "missing" else 0.5,
        rationale="test", evidence=evidence or ([] if mtype == "missing" else [ev(5)]),
    )


def make_skills(matches) -> SkillMatchResult:
    return SkillMatchResult(candidate_id="c1", job_version=1, matches=matches, mandatory_coverage=0.5,
                            preferred_coverage=0.5)


# ------------------------------------------------------------------------ tests
import asyncio  # noqa: E402

import pytest  # noqa: E402

from app.agents.base import AgentContext  # noqa: E402
from app.agents.experience import ExperienceQualificationAgent  # noqa: E402
from app.engine.experience import assess_experience  # noqa: E402
from app.llm.provider import NullProvider  # noqa: E402


@pytest.fixture(autouse=True)
def _ref_date(monkeypatch):
    monkeypatch.setenv("REFERENCE_DATE", "2026-12-01")


def _check(a, rid):
    return next(c for c in a.requirement_checks if c.requirement_id == rid)


def test_role_relevance_and_months():
    a = assess_experience(make_resume(), make_job())
    rel = {r.index: r for r in a.roles}
    assert rel[0].relevant and rel[1].relevant
    assert not rel[2].relevant  # barista
    assert "Python" in rel[0].matched_terms
    assert rel[0].evidence and rel[0].evidence[0].text.startswith("Senior Backend Engineer")
    # Jan 2021..Dec 2026 = 72 months (inclusive, ref 2026-12), Jan 2018..Dec 2020 = 36
    assert a.relevant_months == 72 + 36
    assert a.total_months == 72 + 36 + 12


def test_experience_requirement_met_and_score():
    a = assess_experience(make_resume(), make_job())
    c = _check(a, "exp:total")
    assert c.status == "met"
    assert c.detail == "9.0 relevant years vs 5 required"
    assert a.experience_score == pytest.approx(1.0)
    assert "9.0 relevant years" in a.explanations["experience"]


def test_experience_unknown_durations():
    r = make_resume()
    roles = [e.model_copy(update={"start": None, "end": None, "is_current": False, "duration_months": None})
             for e in r.profile.experience]
    r = make_resume(experience=roles)
    a = assess_experience(r, make_job())
    assert _check(a, "exp:total").status == "unknown"
    assert a.experience_score == pytest.approx(0.3)
    assert a.relevant_months is None


def test_experience_partial():
    r = make_resume()
    roles = [r.profile.experience[1], r.profile.experience[2]]  # 3 relevant years, 4 total
    a = assess_experience(make_resume(experience=roles), make_job())
    c = _check(a, "exp:total")
    assert c.status == "partially_met" and c.detail == "3.0 relevant years vs 5 required"
    assert a.experience_score == pytest.approx(0.7 * 3 / 5 + 0.3 * 4 / 5, abs=1e-3)


def test_education_levels():
    a = assess_experience(make_resume(), make_job())
    assert _check(a, "edu:degree").status == "met" and a.education_score == 1.0
    r = make_resume()
    dip = [r.profile.education[0].model_copy(update={"degree_level": "associate", "degree": "Associate"})]
    a2 = assess_experience(make_resume(education=dip), make_job())
    assert a2.education_score == pytest.approx(0.4)
    nofield = [r.profile.education[0].model_copy(update={"field_of_study": None})]
    a3 = assess_experience(make_resume(education=nofield), make_job())
    assert a3.education_score == pytest.approx(0.75)
    a4 = assess_experience(make_resume(education=[]), make_job())
    assert a4.education_score == 0 and _check(a4, "edu:degree").status == "not_met"


def test_no_education_requirement_is_neutral():
    job = make_job([q for q in make_job().requirements if q.kind != "education"])
    assert assess_experience(make_resume(), job).education_score == 1.0
    a = assess_experience(make_resume(education=[]), job)
    assert a.education_score == 0.5 and "no education requirement" in a.explanations["education"]


def test_certification_and_projects():
    a = assess_experience(make_resume(), make_job())
    c = _check(a, "cert:aws")
    assert c.status == "met" and c.evidence[0].line_start == 14
    assert a.relevant_projects == ["Inventory API"]
    assert a.projects_certs_score == pytest.approx(0.6 * 0.5 + 0.4 * 1.0)
    a2 = assess_experience(make_resume(certifications=[]), make_job())
    # still found on a document line (line 14), so the check is met from text
    assert _check(a2, "cert:aws").status == "met"


def test_certification_not_met():
    lines = [l for l in LINES]
    lines[14] = "Volunteer at the local library"
    a = assess_experience(make_resume(lines=lines, certifications=[]), make_job())
    assert _check(a, "cert:aws").status == "not_met"


def test_inconsistencies():
    r = make_resume()
    roles = list(r.profile.experience)
    roles.append(roles[2].model_copy(update={"title": "Future Role", "start": "2027-03", "end": "2027-06"}))
    roles.append(roles[2].model_copy(update={"title": "Backwards", "start": "2015-06", "end": "2014-01"}))
    roles.append(roles[1].model_copy(update={"title": "Overlap A"}))
    roles.append(roles[1].model_copy(update={"title": "Overlap B"}))
    a = assess_experience(make_resume(experience=roles, summary="Engineer with 20+ years of experience"), make_job())
    text = " | ".join(a.inconsistencies)
    assert "before start" in text
    assert "after the reference date" in text
    assert "roles overlap" in text
    assert "20+ years" in text


def test_agent_run_and_summary():
    agent = ExperienceQualificationAgent()
    ctx = AgentContext(run_id="r", task_id="t", llm=NullProvider())
    out = asyncio.run(agent.run(ctx, resume=make_resume(), job=make_job()))
    assert isinstance(out, agent.output_type)
    assert agent.summarize(out) == "9.0y relevant / 10.0y total · edu met"
