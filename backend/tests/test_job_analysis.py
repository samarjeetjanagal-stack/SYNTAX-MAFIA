"""Agent B: job description analysis (rules + verified LLM assist)."""
import asyncio

import pytest

from app.agents.base import AgentContext
from app.agents.job_intel import JobIntelligenceAgent
from app.engine.job_analysis import analyze_job, llm_job_assist
from app.llm.provider import NullProvider
from app.schemas.common import Priority
from app.schemas.job import JobInput, Requirement

JD = """Senior Backend Engineer

About us: We build on AWS.

Responsibilities:
- Design and build REST APIs in Python
- Run services on Kubernetes

Requirements:
- 5+ years of experience in backend development
- Strong Python and SQL skills
- Experience with PostgreSQL or MySQL
- A cloud platform (AWS, Azure or GCP)
- Bachelor's degree in Computer Science, Engineering or a related field

Nice to have:
- Docker, Kafka
- Familiarity with Go
- CKA certification
"""


@pytest.fixture(autouse=True)
def _ref_date(monkeypatch):
    monkeypatch.setenv("REFERENCE_DATE", "2026-12-01")


def job(desc=JD, title="Senior Backend Engineer", requirements=None):
    return JobInput(job_id="j1", version=2, title=title, description=desc, requirements=requirements)


def test_priority_detection_and_evidence():
    p = analyze_job(job())
    py = p.by_id("skill:python")
    assert py.priority == Priority.MANDATORY  # responsibilities mention upgraded by the requirements line
    assert p.by_id("skill:sql").priority == Priority.MANDATORY
    assert p.by_id("skill:docker").priority == Priority.PREFERRED
    assert p.by_id("skill:kafka").priority == Priority.PREFERRED
    assert p.by_id("skill:go").priority == Priority.PREFERRED  # case-sensitive 'Go' on a short line
    lines = JD.splitlines()
    for r in p.requirements:
        assert r.evidence, r.requirement_id
        for e in r.evidence:
            assert e.source == "job" and e.doc_id == "job:j1:v2"
            assert e.text == lines[e.line_start].strip()


def test_any_of_alternatives():
    p = analyze_job(job())
    pg = p.by_id("skill:postgresql")
    assert pg.alternatives == ["mysql"] and pg.priority == Priority.MANDATORY
    cloud = p.by_id("skill:aws")
    assert set(cloud.alternatives) == {"azure", "gcp"}
    assert p.by_id("skill:mysql") is None


def test_min_years_variants():
    for text, y in [
        ("Requirements:\n- 5+ years of Python", 5),
        ("Requirements:\n- 3-5 years experience with Java", 3),
        ("Requirements:\n- At least 4 years in data engineering", 4),
        ("Requirements:\n- Minimum 2 years of SQL", 2),
        ("Requirements:\n- 4 or more years of professional experience", 4),
    ]:
        p = analyze_job(job(text, title="Engineer"))
        r = p.by_id("exp:total")
        assert r is not None and r.min_years == y and r.kind == "experience", text
    assert analyze_job(job()).by_id("exp:total").priority == Priority.MANDATORY


def test_education_requirement():
    r = analyze_job(job()).by_id("edu:degree")
    assert r.degree_level == "bachelors"
    assert "Computer Science" in r.fields_of_study and "Engineering" in r.fields_of_study
    assert r.priority == Priority.MANDATORY
    p = analyze_job(job("Requirements:\n- Python\n\nPreferred:\n- Master's degree in Statistics", title="Analyst"))
    assert p.by_id("edu:degree").degree_level == "masters"
    assert p.by_id("edu:degree").priority == Priority.PREFERRED


def test_certification_and_responsibilities_and_seniority():
    p = analyze_job(job())
    cert = p.by_id("cert:cka")
    assert cert is not None and cert.kind == "certification" and cert.priority == Priority.PREFERRED
    assert p.responsibilities == ["Design and build REST APIs in Python", "Run services on Kubernetes"]
    assert p.seniority == "senior"
    assert {"python", "mysql", "azure", "gcp", "aws"} <= set(p.domain_keywords)


def test_line_level_cues_override_section():
    p = analyze_job(job("Requirements:\n- Python\n- Experience with Terraform is a plus\n- Kubernetes is mandatory", title="Dev"))
    assert p.by_id("skill:python").priority == Priority.MANDATORY
    assert p.by_id("skill:terraform").priority == Priority.PREFERRED
    assert p.by_id("skill:kubernetes").priority == Priority.MANDATORY


def test_flat_jd_without_sections_is_mandatory():
    p = analyze_job(job("We need a developer with Java and Spring Boot experience.", title="Java Developer"))
    assert p.by_id("skill:java").priority == Priority.MANDATORY
    assert p.by_id("skill:spring_boot").priority == Priority.MANDATORY


def test_user_requirements_authoritative():
    user = [
        Requirement(requirement_id="skill:rust", kind="skill", label="Rust", priority=Priority.MANDATORY, skill_id="rust"),
    ]
    p = analyze_job(job(requirements=user))
    assert [r.requirement_id for r in p.requirements] == ["skill:rust"]
    assert p.requirements[0].source == "user"
    assert "rust" in p.domain_keywords and p.seniority == "senior"


class FakeLLM:
    available = True

    def __init__(self, payload):
        self.payload = payload

    async def extract_json(self, **kw):
        if isinstance(self.payload, Exception):
            raise self.payload
        return self.payload


def test_llm_assist_accepts_only_verified():
    desc = "Requirements:\n- Python\n- Hands-on with redis caching layers"
    base = analyze_job(job(desc, title="Dev"))
    base = base.model_copy(update={"requirements": [r for r in base.requirements if r.skill_id != "redis"]})
    llm = FakeLLM({"skills": [
        {"term": "redis", "priority": "mandatory"},
        {"term": "Haskell", "priority": "preferred"},  # not in JD
        {"term": "quantum basket weaving", "priority": "mandatory"},
    ]})
    out = asyncio.run(llm_job_assist(job(desc, title="Dev"), base, llm))
    r = out.by_id("skill:redis")
    assert r is not None and r.evidence[0].line_start == 2
    assert out.by_id("skill:haskell") is None
    assert out.method.value == "hybrid"
    assert any("rejected" in w for w in out.warnings)


def test_llm_assist_never_crashes():
    base = analyze_job(job())
    out = asyncio.run(llm_job_assist(job(), base, FakeLLM(RuntimeError("boom"))))
    assert out.requirements == base.requirements
    out2 = asyncio.run(llm_job_assist(job(), base, FakeLLM({"skills": "garbage"})))
    assert out2.requirements == base.requirements


def test_agent_run_and_summary():
    agent = JobIntelligenceAgent()
    ctx = AgentContext(run_id="r", task_id="t", llm=NullProvider())
    out = asyncio.run(agent.run(ctx, job_input=job()))
    s = agent.summarize(out)
    assert "mandatory" in s and "preferred" in s and "min 5y" in s
    assert agent.card()["uses_llm"] is True
