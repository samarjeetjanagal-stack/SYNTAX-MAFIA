"""Agent E (information gap detection) tests."""
import asyncio

import pytest

from app.agents.base import AgentContext
from app.agents.gap_detection import GapDetectionAgent
from app.engine.experience import assess_experience
from app.engine.gaps import detect_gaps
from app.llm.provider import NullProvider
from app.schemas.common import Priority, Severity
from app.schemas.evaluation import QACheck, QAReport
from app.schemas.resume import ContactInfo

from tests.test_experience import LINES, ev, make_job, make_resume, make_skills, match

M, P = Priority.MANDATORY, Priority.PREFERRED


@pytest.fixture(autouse=True)
def _ref_date(monkeypatch):
    monkeypatch.setenv("REFERENCE_DATE", "2026-12-01")


def _default_skills():
    return make_skills([
        match("skill:python", "Python", M, "exact"),
        match("skill:kubernetes", "Kubernetes", M, "exact", strength="claimed", evidence=[ev(15)]),
        match("skill:docker", "Docker", P, "missing"),
        match("skill:rust", "Rust", M, "missing"),
    ])


def _run(resume=None, job=None, skills=None, qa=None):
    resume = resume or make_resume()
    job = job or make_job()
    exp = assess_experience(resume, job)
    return detect_gaps(resume, job, skills or _default_skills(), exp, qa)


def _g(rep, gid):
    return next(g for g in rep.gaps if g.gap_id == gid)


def test_missing_skill_absent_vs_not_extracted():
    rep = _run()
    rust = _g(rep, "missing_mandatory:skill:rust")
    assert rust.status == "absent" and rust.severity == Severity.CRITICAL
    docker = _g(rep, "missing_preferred:skill:docker")  # 'Docker' appears on line 7
    assert docker.status == "not_extracted" and docker.needs_human_review
    assert docker.severity == Severity.WARNING
    assert docker.evidence[0].line_start == 7 and "Docker" in docker.evidence[0].text


def test_claimed_and_related_matches():
    rep = _run()
    k8s = _g(rep, "unverifiable_claim:skill:kubernetes")
    assert k8s.status == "ambiguous" and "not demonstrated in any role or project" in k8s.message
    skills = make_skills([match("skill:python", "Python", M, "related", matched="django")])
    rep2 = _run(skills=skills)
    # the required skill itself is absent: reported as a missing requirement (warning, not critical),
    # with the partial credit from the related skill explained
    py = _g(rep2, "missing_mandatory:skill:python")
    assert py.status in ("absent", "not_extracted") and py.severity == Severity.WARNING and "partial credit" in py.message
    assert not rep2.by_category("unverifiable_claim")


def test_clean_profile_has_no_noise():
    rep = _run(skills=make_skills([match("skill:python", "Python", M, "exact")]))
    cats = {g.category for g in rep.gaps}
    assert "missing_contact" not in cats
    assert "extraction_failure" not in cats
    assert "missing_certification_details" not in cats
    assert "inconsistency" not in cats
    # the only unknown skill in the skills list is flagged for review
    assert [g.gap_id for g in rep.by_category("ambiguous_skill")] == ["ambiguous_skill:raw:widgetcraft"]
    # 2017-01..2017-12 between barista (2016) and Beta (2018) is exactly 12 months
    gaps = rep.by_category("employment_gap")
    assert len(gaps) == 1 and "2017-01 to 2017-12" in gaps[0].message


def test_requirement_checks_become_gaps():
    rep = _run(resume=make_resume(education=[]))
    g = _g(rep, "missing_mandatory:edu:degree")
    assert g.status == "absent" and g.severity == Severity.CRITICAL
    r = make_resume()
    roles = [e.model_copy(update={"start": None, "end": None, "is_current": False, "duration_months": None})
             for e in r.profile.experience]
    rep2 = _run(resume=make_resume(experience=roles))
    exp = _g(rep2, "missing_mandatory:exp:total")
    assert exp.status == "ambiguous" and exp.severity == Severity.WARNING
    assert len(rep2.by_category("unspecified_duration")) == 3
    assert all(g.status == "absent" for g in rep2.by_category("unspecified_duration"))


def test_incomplete_roles_year_precision_and_certs():
    r = make_resume()
    roles = list(r.profile.experience)
    roles[2] = roles[2].model_copy(update={"company": None, "start": "2016", "end": "2016"})
    certs = [r.profile.certifications[0].model_copy(update={"issuer": None, "date": None, "is_complete": False})]
    rep = _run(resume=make_resume(experience=roles, certifications=certs))
    inc = _g(rep, "incomplete_employment:2")
    assert inc.status == "absent" and "company" in inc.message
    yp = _g(rep, "unspecified_duration:2")
    assert yp.status == "ambiguous" and yp.severity == Severity.INFO
    assert _g(rep, "missing_certification_details:0").status == "absent"


def test_missing_contact_not_extracted_vs_absent():
    rep = _run(resume=make_resume(contact=ContactInfo()))
    assert _g(rep, "missing_contact:email").status == "not_extracted"
    assert _g(rep, "missing_contact:phone").status == "not_extracted"
    lines = list(LINES)
    lines[1] = "Remote"
    rep2 = _run(resume=make_resume(lines=lines, contact=ContactInfo()))
    assert _g(rep2, "missing_contact:email").status == "absent"
    assert _g(rep2, "missing_contact:phone").status == "absent"


def test_extraction_failure():
    qa = QAReport(stage="extraction", candidate_id="c1", passed=False, checks=[
        QACheck(name="has_text", passed=False, severity=Severity.CRITICAL, detail="too little text")])
    rep = _run(qa=qa)
    g = _g(rep, "extraction_failure:0")
    assert g.status == "not_extracted" and g.needs_human_review and g.severity == Severity.CRITICAL
    r = make_resume()
    bad = r.profile.extraction.model_copy(update={"unassigned_line_ratio": 0.5})
    rep2 = _run(resume=make_resume(extraction=bad, sections=[]))
    g2 = _g(rep2, "extraction_failure:0")
    assert "50%" in g2.message and "no resume sections" in g2.message


def test_inconsistency_gap():
    rep = _run(resume=make_resume(summary="Engineer with 20+ years of experience"))
    g = rep.by_category("inconsistency")
    assert len(g) == 1 and g[0].severity == Severity.WARNING and "20+ years" in g[0].message


def test_gap_ids_unique_and_deterministic():
    a, b = _run(), _run()
    ids = [g.gap_id for g in a.gaps]
    assert len(ids) == len(set(ids))
    assert ids == [g.gap_id for g in b.gaps]


def test_agent_run_and_summary():
    agent = GapDetectionAgent()
    ctx = AgentContext(run_id="r", task_id="t", llm=NullProvider())
    resume, job = make_resume(), make_job()
    exp = assess_experience(resume, job)
    out = asyncio.run(agent.run(ctx, resume=resume, job=job, skills=_default_skills(), experience=exp))
    assert isinstance(out, agent.output_type)
    # critical: rust; warnings: docker (not extracted), kubernetes claim
    assert agent.summarize(out) == "1 critical · 2 warnings · 1 not extracted"
