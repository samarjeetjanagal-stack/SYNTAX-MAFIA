"""Regression tests for gap-detection precision fixes (benchmark round 2, 2026-12-12)."""
from app.engine.experience import _cert_check, _cert_matches, assess_experience
from app.engine.extract import extract_profile
from app.engine.job_analysis import analyze_job
from app.engine.parsing import parse_document
from app.schemas import JobInput
from app.schemas.resume import ResumeAnalysis

JD = """Senior Backend Engineer

Requirements
- Python
- 5+ years of professional software development experience

Nice to have
- AWS
- AWS Certified Solutions Architect or a similar cloud certification
"""


def _analysis(text: str) -> ResumeAnalysis:
    doc = parse_document(text.encode("utf-8"), "r.txt", "d1")
    return ResumeAnalysis(document=doc, profile=extract_profile(doc, "c1"))


def _job():
    return analyze_job(JobInput(job_id="j1", version=1, title="Senior Backend Engineer", description=JD))


def test_certification_clause_adds_no_skill_requirement():
    ids = {r.requirement_id for r in _job().requirements}
    assert "skill:cloud_computing" not in ids
    assert "cert:aws_certified_solutions_architect" in ids and "skill:aws" in ids


def test_bare_vendor_word_does_not_meet_certification():
    assert not _cert_matches("aws solutions architect", "aws")
    assert _cert_matches("aws solutions architect", "aws solutions architect associate")


def test_certification_name_level_and_issuer_split():
    a = _analysis(
        "Ada Example\nada@example.com\n\nCertifications\n"
        "AWS Certified Solutions Architect - Associate, Amazon Web Services, 2022\n"
        "Food Safety Manager Certification, Fictional Health Board, 2019\n"
        "AWS Certified Developer\n"
    )
    certs = {c.name: c for c in a.profile.certifications}
    assert certs["AWS Certified Solutions Architect - Associate"].issuer == "Amazon Web Services"
    assert certs["Food Safety Manager Certification"].issuer == "Fictional Health Board"
    bare = certs["AWS Certified Developer"]
    assert bare.issuer is None and bare.date is None and not bare.is_complete  # issuer is never inferred


def test_similar_cloud_certification_partially_meets():
    job = _job()
    req = job.by_id("cert:aws_certified_solutions_architect")
    a = _analysis("Ada Example\nada@example.com\n\nCertifications\nAWS Certified Developer - Associate, Amazon Web Services, 2021\n")
    assert _cert_check(req, a).status == "partially_met"


def test_software_title_counts_as_relevant_experience():
    a = _analysis(
        "Lio Example\nlio@example.com\n\nExperience\n"
        "Software Engineer, Example Corp\nJan 2019 - Dec 2025\n"
        "- Developed internal web applications and reporting tools\n"
        "Head Chef, Example Bistro\nJan 2010 - Dec 2018\n"
        "- Ran a kitchen team\n"
    )
    exp = assess_experience(a, _job())
    by_title = {r.title: r for r in exp.roles}
    assert by_title["Software Engineer"].relevant
    assert not by_title["Head Chef"].relevant
    check = next(c for c in exp.requirement_checks if c.requirement_id == "exp:total")
    assert check.status == "met"
