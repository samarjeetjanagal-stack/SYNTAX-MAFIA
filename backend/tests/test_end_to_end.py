"""End-to-end: the full eight-agent pipeline over the synthetic dataset, and the
HTTP API flow (create job -> upload -> run -> rank -> re-weight -> re-rank)."""
import asyncio
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "bench" / "datasets" / "synthetic_v1"

pytestmark = pytest.mark.skipif(not (DATA / "resumes").exists(), reason="run bench/generate_dataset.py first")


def _files():
    return sorted(p for p in (DATA / "resumes").iterdir() if p.suffix.lower() in (".pdf", ".docx", ".txt"))


def test_offline_pipeline_all_agents(monkeypatch):
    monkeypatch.setenv("REFERENCE_DATE", "2026-12-01")
    from app.orchestrator.workflow import evaluate_offline

    job = next((DATA / "jobs").glob("*.txt"))
    files = _files()
    res = asyncio.run(evaluate_offline("Senior Backend Engineer", job.read_text(encoding="utf-8"), files))
    agents_run = {t.agent for t in res.run.tasks if t.status in ("succeeded", "cached")}
    assert agents_run == {
        "resume_intelligence",
        "job_intelligence",
        "skill_matching",
        "experience_qualification",
        "gap_detection",
        "candidate_ranking",
        "evaluation_report",
        "quality_assurance",
    }
    failed = [(t.task_id, t.error) for t in res.run.tasks if t.status in ("failed", "skipped")]
    assert not failed, failed
    assert res.ranking is not None and len(res.ranking.entries) == len(files)
    assert [e.rank for e in res.ranking.entries] == list(range(1, len(files) + 1))
    assert res.qa_final is not None
    crit = [c for c in res.qa_final.checks if not c.passed and c.severity == "critical"]
    assert not crit, [(c.name, c.detail) for c in crit]
    # every credited skill cites evidence from its own document
    for cid, sm in res.skills.items():
        doc = next(a.document for a in res.analyses.values() if a.profile.candidate_id == cid)
        for m in sm.matches:
            if m.match_type != "missing":
                assert m.evidence and m.evidence[0].doc_id == doc.document_id


def test_api_flow_and_dynamic_rerank(tmp_path, monkeypatch):
    monkeypatch.setenv("REFERENCE_DATE", "2026-12-01")
    monkeypatch.setenv("ASCEND_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("LLM_PROVIDER", "none")
    from app import config

    config.get_settings.cache_clear()
    from app.db import store

    store.set_store(store.Store(tmp_path / "t.sqlite3"))
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as c:
        job_text = next((DATA / "jobs").glob("*.txt")).read_text(encoding="utf-8")
        job = c.post("/api/jobs", json={"title": "Backend Engineer", "description": job_text}).json()
        jid = job["job_id"]
        files = [("files", (p.name, p.read_bytes())) for p in _files()[:8]]
        files.append(("files", ("evil.pdf", b"MZ\x90\x00 not a pdf")))
        up = c.post(f"/api/jobs/{jid}/resumes", files=files).json()
        assert len(up["accepted"]) == 8
        assert up["rejected"] and up["rejected"][0]["file_name"] == "evil.pdf"

        def wait(run_id):
            for _ in range(600):
                r = c.get(f"/api/runs/{run_id}").json()
                if r["status"] in ("succeeded", "partial", "failed"):
                    return r
                time.sleep(0.1)
            raise AssertionError("run did not finish")

        r1 = wait(c.post(f"/api/jobs/{jid}/runs", json={"kind": "auto"}).json()["run_id"])
        assert r1["status"] == "succeeded", r1
        assert r1["kind"] == "full"
        detail = c.get(f"/api/jobs/{jid}").json()
        assert detail["ranking"] and not detail["stale"]
        top = detail["ranking"]["entries"][0]["candidate_id"]
        cd = c.get(f"/api/jobs/{jid}/candidates/{top}").json()
        assert cd["profile"] and cd["skills"] and cd["report"] and cd["document"]
        assert c.get(f"/api/jobs/{jid}/candidates/{top}/report.pdf").content[:4] == b"%PDF"
        assert c.get(f"/api/runs/{r1['run_id']}/messages").json()

        # weights change -> rescore: extraction & matching come from cache
        c.put(f"/api/jobs/{jid}/config", json={"weights": {"required_skills": 0.1, "experience": 0.6, "preferred_skills": 0.1, "education": 0.1, "projects_certs": 0.1}})
        assert c.get(f"/api/jobs/{jid}").json()["stale"] is True
        r2 = wait(c.post(f"/api/jobs/{jid}/runs", json={"kind": "auto"}).json()["run_id"])
        assert r2["kind"] == "rescore"
        by_status = {t["task_id"].split(":")[0]: t["status"] for t in r2["tasks"]}
        assert by_status["A"] == "cached" and by_status["C"] == "cached" and by_status["F"] == "succeeded"
        rks = c.get(f"/api/jobs/{jid}/rankings").json()
        assert len(rks) == 2 and rks[0]["config_version"] == 2
        cmp = c.get(f"/api/jobs/{jid}/rankings/compare", params={"a": rks[1]["ranking_id"], "b": rks[0]["ranking_id"]}).json()
        assert "weights" in cmp["config_diff"] and len(cmp["rows"]) == 8
