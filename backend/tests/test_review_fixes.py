"""Regression tests for the confirmed adversarial-review findings (2026-12-12)."""
import pytest

from app.engine.experience import _cert_check, _cert_key, _cert_matches, assess_experience
from app.engine.extract import extract_profile
from app.engine.job_analysis import analyze_job
from app.engine.parsing import parse_document
from app.schemas import JobInput
from app.schemas.resume import ResumeAnalysis


def _job(text, title="Senior Backend Engineer"):
    return analyze_job(JobInput(job_id="j", version=1, title=title, description=text))


def _resume(text):
    doc = parse_document(text.encode(), "r.txt", "d")
    return ResumeAnalysis(document=doc, profile=extract_profile(doc, "c"))


JD = "Requirements\n- Python\n- 5+ years of professional software development experience\n"


@pytest.mark.parametrize("title", ["Civil Engineer", "Sound Engineer", "Sales Engineer", "Mechanical Engineer",
                                   "Building Architect", "Web Content Writer", "Platform Coordinator"])
def test_non_software_titles_are_not_software_experience(title):
    a = _resume(f"Ann Example\nann@example.com\n\nExperience\n{title}, Example Corp\nJan 2019 - Dec 2025\n- Managed site work\n")
    exp = assess_experience(a, _job(JD))
    assert not exp.roles[0].relevant
    assert next(c for c in exp.requirement_checks if c.requirement_id == "exp:total").status != "met"


@pytest.mark.parametrize("title", ["Software Engineer", "Backend Engineer", "Web Developer", "Data Engineer",
                                   "DevOps Engineer", "Full Stack Developer", "Solutions Architect", "Programmer"])
def test_software_titles_count(title):
    a = _resume(f"Ann Example\nann@example.com\n\nExperience\n{title}, Example Corp\nJan 2019 - Dec 2025\n- Worked on internal tools\n")
    assert assess_experience(a, _job(JD)).roles[0].relevant


def test_cert_clause_keeps_other_skills():
    ids = {r.requirement_id for r in _job("Requirements\n- Must have Kubernetes experience and CKA certification\n- Python\n").requirements}
    assert {"skill:kubernetes", "skill:python", "cert:cka"} <= ids
    ids = {r.requirement_id for r in _job("Requirements\n- 3+ years of Python and Django, AWS certification preferred\n").requirements}
    assert {"skill:python", "skill:django"} <= ids
    ids = {r.requirement_id for r in _job("Nice to have\n- AWS Certified Solutions Architect or a similar cloud certification\n").requirements}
    assert "skill:cloud_computing" not in ids


@pytest.mark.parametrize("req,cand", [
    ("Microsoft Certified: Azure Administrator Associate", "Microsoft Certified: Azure Developer Associate"),
    ("Google Cloud Professional Cloud Architect", "Google Cloud Professional Data Engineer"),
    ("AWS Certified Solutions Architect - Professional", "AWS Certified Solutions Architect - Associate"),
])
def test_different_cert_role_or_lower_level_does_not_match(req, cand):
    assert not _cert_matches(_cert_key(req), _cert_key(cand))


def test_cert_matches_higher_level_and_exam_code():
    key = _cert_key("AWS Certified Solutions Architect - Associate")
    assert _cert_matches(key, _cert_key("AWS Certified Solutions Architect - Professional"))
    assert _cert_matches(key, _cert_key("AWS SAA-C03"))


def _cert_req(jd_line):
    job = _job("Requirements\n" + jd_line + "\n")
    return next(r for r in job.requirements if r.kind == "certification")


def test_similar_rule_needs_own_clause_and_vendor():
    a = _resume("Ann Example\nann@example.com\n\nCertifications\nAWS Certified Cloud Practitioner, Amazon Web Services, 2021\n")
    req = _cert_req("- Bachelor's degree in Computer Science or related field; CISSP certification required; experience with AWS")
    assert _cert_check(req, a).status == "not_met"
    s = _resume("Ann Example\nann@example.com\n\nCertifications\nSalesforce Certified Sales Cloud Consultant, Salesforce, 2021\n")
    req2 = _cert_req("- AWS Certified Solutions Architect or a similar cloud certification")
    assert _cert_check(req2, s).status == "not_met"
    assert _cert_check(req2, a).status == "partially_met"


@pytest.mark.parametrize("line", ["Solutions Architect, AWS partner firm", "Security analyst preparing for the CISSP exam"])
def test_resume_lines_are_not_held_certifications(line):
    a = _resume(f"Ann Example\nann@example.com\n\nExperience\n{line}\nJan 2020 - Dec 2024\n- Designed AWS solutions\n")
    for jd in ("- AWS Certified Solutions Architect - Associate certification required", "- CISSP certification required"):
        assert _cert_check(_cert_req(jd), a).status == "not_met"


def test_headless_resume_education_found():
    a = _resume("Nova Example\nnova@example.com\n\nBackend Developer | Example | Feb 2020 - Present\n- Built APIs\n\n"
                "B.S. in Computer Science, Fictional Coast University, 2018\n\nPython, Django\n")
    assert a.profile.education and a.profile.education[0].degree_level == "bachelors"
