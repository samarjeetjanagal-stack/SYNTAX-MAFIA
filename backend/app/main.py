"""FastAPI application: REST API + live run stream + static frontend."""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import Depends, FastAPI, File, Header, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, Response, StreamingResponse
from pydantic import BaseModel, ValidationError

from .config import ROOT, get_settings
from .db.store import get_store
from .engine.dates import reference_date
from .engine.taxonomy import get_taxonomy
from .llm.provider import get_provider, init_provider
from .orchestrator.engine import now_iso
from .orchestrator.workflow import OUTPUT_TYPES, agent_cards, execute_run
from .schemas import (
    CandidateReport,
    JobInput,
    JobProfile,
    Ranking,
    Requirement,
    RunEvent,
    RunSummary,
    ScoringConfig,
    StoredUpload,
)
from .security.uploads import UploadRejected, safe_filename, validate_upload

log = logging.getLogger("ascend.api")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
VERSION = "1.0.0"
DEMO_DIR = ROOT / "bench" / "datasets" / "synthetic_v1"
BENCH_RESULTS = ROOT / "bench" / "results"


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_provider()
    get_store()
    yield


app = FastAPI(title="ASCEND - Multi-Agent Candidate Evaluation", version=VERSION, lifespan=lifespan)
s = get_settings()  # read at import for middleware; routes call get_settings()
app.add_middleware(
    CORSMiddleware, allow_origins=list(s.cors_origins), allow_methods=["*"], allow_headers=["*"], allow_credentials=False
)


def require_token(authorization: Optional[str] = Header(default=None)) -> None:
    tok = get_settings().api_token
    if tok and authorization != f"Bearer {tok}":
        raise HTTPException(401, "missing or invalid API token")


@app.exception_handler(ValidationError)
async def _validation(_: Request, exc: ValidationError):
    return JSONResponse(status_code=400, content={"detail": exc.errors(include_url=False, include_context=False)})


# ====================================================================== state
class LiveRun:
    def __init__(self, summary: RunSummary):
        self.summary = summary
        self.events: List[RunEvent] = []
        self.subscribers: List[asyncio.Queue] = []
        self.done = asyncio.Event()
        self.orch = None


LIVE: Dict[str, LiveRun] = {}
ACTIVE_BY_JOB: Dict[str, str] = {}


def j(model: BaseModel) -> Any:
    return model.model_dump(mode="json")


def docset_of(job_id: str) -> str:
    ids = sorted(r["candidate_id"] for r in get_store().documents(job_id))
    return hashlib.sha256(",".join(ids).encode()).hexdigest()[:16]


def current_config(job_id: str) -> ScoringConfig:
    row = get_store().config(job_id)
    return ScoringConfig.model_validate_json(row["json"]) if row else ScoringConfig()


def latest_ranking(job_id: str) -> Optional[Ranking]:
    rows = get_store().rankings(job_id)
    return Ranking.model_validate_json(rows[0]["json"]) if rows else None


def run_summary(run_id: str) -> Optional[RunSummary]:
    if run_id in LIVE:
        lr = LIVE[run_id]
        if lr.orch is not None and not lr.done.is_set():
            lr.summary.tasks = list(lr.orch.records.values())
        return lr.summary
    row = get_store().run(run_id)
    return RunSummary.model_validate_json(row["summary_json"]) if row else None


def latest_profile(job_id: str) -> Optional[JobProfile]:
    run = get_store().latest_run(job_id)
    st = get_store()
    for r in st.q("SELECT run_id FROM runs WHERE job_id=? ORDER BY created_at DESC", (job_id,)):
        o = st.output(r["run_id"], "B")
        if o:
            return JobProfile.model_validate_json(o["json"])
    return None


def candidate_summaries(job_id: str) -> List[dict]:
    return [
        {
            "candidate_id": r["candidate_id"],
            "document_id": r["document_id"],
            "file_name": r["file_name"],
            "size_bytes": r["size_bytes"],
            "uploaded_at": r["uploaded_at"],
            "name": r["name"],
            "status": r["status"],
        }
        for r in get_store().documents(job_id)
    ]


def job_summary(job_id: str) -> dict:
    st = get_store()
    job = st.job(job_id)
    if not job:
        raise HTTPException(404, "unknown job")
    jv, cv = st.job_version(job_id), st.config(job_id)
    lr = st.latest_run(job_id)
    latest = None
    active = ACTIVE_BY_JOB.get(job_id)
    if active:
        latest = j(run_summary(active))
    elif lr:
        latest = json.loads(lr["summary_json"])
    return {
        "job_id": job_id,
        "title": jv["title"],
        "created_at": job["created_at"],
        "job_version": jv["version"],
        "config_version": cv["version"],
        "candidate_count": len(st.documents(job_id)),
        "latest_run": latest,
    }


def job_detail(job_id: str) -> dict:
    st = get_store()
    d = job_summary(job_id)
    jv = st.job_version(job_id)
    rk = latest_ranking(job_id)
    rows = st.rankings(job_id)
    stale = True
    if rows:
        r0 = rows[0]
        stale = not (r0["job_version"] == d["job_version"] and r0["config_version"] == d["config_version"] and r0["docset"] == docset_of(job_id))
    d.update(
        {
            "description": jv["description"],
            "profile": j(p) if (p := latest_profile(job_id)) else None,
            "pending_requirements": json.loads(jv["requirements_json"]) if jv["requirements_json"] else None,
            "config": j(current_config(job_id)),
            "candidates": candidate_summaries(job_id),
            "ranking": j(rk) if rk else None,
            "stale": stale if d["candidate_count"] else False,
        }
    )
    return d


# ===================================================================== system
@app.get("/api/health")
async def health():
    return {"status": "ok", "version": VERSION, "llm": get_provider().describe(), "reference_date": reference_date().isoformat()}


@app.get("/api/agents")
async def agents():
    return agent_cards()


@app.get("/api/taxonomy")
async def taxonomy():
    t = get_taxonomy()
    return {"version": t.version, "skills": [{"id": e.id, "name": e.name, "category": e.category} for e in t.skills.values()]}


# ======================================================================= jobs
class JobCreate(BaseModel):
    title: str
    description: str


class JobDescriptionUpdate(BaseModel):
    title: Optional[str] = None
    description: str


class RequirementsUpdate(BaseModel):
    requirements: List[Requirement]


class ConfigUpdate(BaseModel):
    weights: Optional[Dict[str, float]] = None
    mandatory_policy: Optional[str] = None
    mandatory_penalty: Optional[float] = None
    claimed_skill_credit: Optional[float] = None
    related_skill_credit: Optional[float] = None
    transferable_skill_credit: Optional[float] = None


@app.get("/api/jobs")
async def list_jobs():
    return [job_summary(r["job_id"]) for r in get_store().jobs()]


@app.post("/api/jobs", dependencies=[Depends(require_token)])
async def create_job(body: JobCreate):
    if not body.title.strip() or len(body.description.strip()) < 20:
        raise HTTPException(400, "title and a description of at least 20 characters are required")
    if len(body.description) > 50_000:
        raise HTTPException(400, "description too long (max 50,000 characters)")
    job_id = "job_" + uuid.uuid4().hex[:10]
    get_store().create_job(job_id, body.title.strip(), body.description, now_iso(), ScoringConfig().model_dump_json())
    return job_detail(job_id)


@app.get("/api/jobs/{job_id}")
async def get_job(job_id: str):
    return job_detail(job_id)


@app.delete("/api/jobs/{job_id}", dependencies=[Depends(require_token)])
async def delete_job(job_id: str):
    job_summary(job_id)
    get_store().delete_job(job_id)
    return {"deleted": True}


@app.put("/api/jobs/{job_id}/description", dependencies=[Depends(require_token)])
async def update_description(job_id: str, body: JobDescriptionUpdate):
    st = get_store()
    cur = st.job_version(job_id)
    if not cur:
        raise HTTPException(404, "unknown job")
    if len(body.description.strip()) < 20:
        raise HTTPException(400, "description too short")
    st.add_job_version(job_id, (body.title or cur["title"]).strip(), body.description, None, "description_changed", now_iso())
    return job_detail(job_id)


@app.put("/api/jobs/{job_id}/requirements", dependencies=[Depends(require_token)])
async def update_requirements(job_id: str, body: RequirementsUpdate):
    st = get_store()
    cur = st.job_version(job_id)
    if not cur:
        raise HTTPException(404, "unknown job")
    ids = [r.requirement_id for r in body.requirements]
    if len(ids) != len(set(ids)):
        raise HTTPException(400, "requirement ids must be unique")
    tax = get_taxonomy()
    reqs = []
    for r in body.requirements:
        if r.kind == "skill" and r.skill_id and not r.skill_id.startswith("raw:") and tax.get(r.skill_id) is None:
            canon = tax.canonicalize(r.label) or tax.canonicalize(r.skill_id)
            r = r.model_copy(update={"skill_id": canon or f"raw:{r.skill_id}"})
        reqs.append(r.model_copy(update={"source": "user"}))
    st.add_job_version(job_id, cur["title"], cur["description"], json.dumps([j(r) for r in reqs]), "requirements_changed", now_iso())
    return job_detail(job_id)


@app.put("/api/jobs/{job_id}/config", dependencies=[Depends(require_token)])
async def update_config(job_id: str, body: ConfigUpdate):
    job_summary(job_id)
    base = current_config(job_id).model_dump()
    base.update({k: v for k, v in body.model_dump().items() if v is not None})
    try:
        ScoringConfig.model_validate(base)
    except ValidationError as e:
        raise HTTPException(400, str(e.errors(include_url=False)[0]["msg"]))
    get_store().add_config(job_id, lambda v: ScoringConfig.model_validate({**base, "version": v}).model_dump_json(), now_iso())
    return job_detail(job_id)


# ==================================================================== resumes
@app.post("/api/jobs/{job_id}/resumes", dependencies=[Depends(require_token)])
async def upload_resumes(job_id: str, files: List[UploadFile] = File(...)):
    job_summary(job_id)
    st, cfg = get_store(), get_settings()
    existing = len(st.documents(job_id))
    if len(files) > cfg.max_files_per_batch:
        raise HTTPException(400, f"at most {cfg.max_files_per_batch} files per upload")
    accepted, rejected = [], []
    known = {r["sha256"] for r in st.documents(job_id)}
    for f in files:
        name = safe_filename(f.filename or "resume")
        data = await f.read(int(cfg.max_upload_mb * 1024 * 1024) + 1)
        try:
            media = validate_upload(data, name, int(cfg.max_upload_mb * 1024 * 1024))
        except UploadRejected as e:
            rejected.append({"file_name": name, "reason": e.reason})
            continue
        sha = hashlib.sha256(data).hexdigest()
        if sha in known:
            rejected.append({"file_name": name, "reason": "duplicate of an already uploaded resume"})
            continue
        if existing + len(accepted) >= 50:
            rejected.append({"file_name": name, "reason": "job already has 50 resumes"})
            continue
        known.add(sha)
        doc_id = "d_" + sha[:16]
        cid = "c_" + uuid.uuid4().hex[:10]
        ext = {"application/pdf": ".pdf", "text/plain": ".txt"}.get(media, ".docx" if "word" in media else ".bin")
        path = cfg.upload_dir / f"{cid}{ext}"
        path.write_bytes(data)
        row = {
            "candidate_id": cid,
            "job_id": job_id,
            "document_id": doc_id,
            "file_name": name,
            "media_type": media,
            "sha256": sha,
            "size_bytes": len(data),
            "path": str(path),
            "uploaded_at": now_iso(),
            "name": None,
            "status": "uploaded",
        }
        st.add_document(row)
        accepted.append({k: row[k] for k in ("candidate_id", "document_id", "file_name", "size_bytes", "uploaded_at", "name", "status")})
    return {"accepted": accepted, "rejected": rejected}


@app.delete("/api/jobs/{job_id}/candidates/{candidate_id}", dependencies=[Depends(require_token)])
async def delete_candidate(job_id: str, candidate_id: str):
    d = get_store().document(candidate_id)
    if not d or d["job_id"] != job_id:
        raise HTTPException(404, "unknown candidate")
    get_store().update_document(candidate_id, deleted=1)
    return {"deleted": True}


def _latest_output(job_id: str, task_id: str, prefer_run: Optional[str] = None):
    st = get_store()
    if prefer_run:
        o = st.output(prefer_run, task_id)
        if o:
            return o
    for r in st.q("SELECT run_id FROM runs WHERE job_id=? ORDER BY created_at DESC", (job_id,)):
        o = st.output(r["run_id"], task_id)
        if o:
            return o
    return None


@app.get("/api/jobs/{job_id}/candidates/{candidate_id}")
async def candidate_detail(job_id: str, candidate_id: str):
    d = get_store().document(candidate_id)
    if not d or d["job_id"] != job_id:
        raise HTTPException(404, "unknown candidate")
    rk_rows = get_store().rankings(job_id)
    run_id = rk_rows[0]["run_id"] if rk_rows else None

    def out(prefix):
        o = _latest_output(job_id, f"{prefix}:{candidate_id}", run_id)
        return json.loads(o["json"]) if o else None

    analysis = out("A")
    rk = latest_ranking(job_id)
    ev = next((e for e in rk.evaluations if e.candidate_id == candidate_id), None) if rk else None
    summ = next((c for c in candidate_summaries(job_id) if c["candidate_id"] == candidate_id), None)
    return {
        "summary": summ,
        "document": analysis["document"] if analysis else None,
        "profile": analysis["profile"] if analysis else None,
        "skills": out("C"),
        "experience": out("D"),
        "gaps": out("E"),
        "extraction_qa": out("H1"),
        "evaluation": j(ev) if ev else None,
        "report": out("G"),
        "ranking_id": rk.ranking_id if rk else None,
    }


def _report(job_id: str, candidate_id: str) -> CandidateReport:
    rk_rows = get_store().rankings(job_id)
    o = _latest_output(job_id, f"G:{candidate_id}", rk_rows[0]["run_id"] if rk_rows else None)
    if not o:
        raise HTTPException(404, "no report yet - run an evaluation first")
    return CandidateReport.model_validate_json(o["json"])


@app.get("/api/jobs/{job_id}/candidates/{candidate_id}/report.md")
async def report_md(job_id: str, candidate_id: str):
    r = _report(job_id, candidate_id)
    return PlainTextResponse(
        r.markdown, media_type="text/markdown", headers={"Content-Disposition": f'attachment; filename="report_{candidate_id}.md"'}
    )


@app.get("/api/jobs/{job_id}/candidates/{candidate_id}/report.json")
async def report_json(job_id: str, candidate_id: str):
    return j(_report(job_id, candidate_id))


@app.get("/api/jobs/{job_id}/candidates/{candidate_id}/report.pdf")
async def report_pdf(job_id: str, candidate_id: str):
    from .engine.reporting import render_pdf

    r = _report(job_id, candidate_id)
    pdf = await asyncio.to_thread(render_pdf, r)
    return Response(pdf, media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="report_{candidate_id}.pdf"'})


# ======================================================================= runs
class RunRequest(BaseModel):
    kind: Optional[str] = "auto"


def decide_kind(job_id: str, requested: str) -> str:
    if requested in ("full", "rescore", "requirements_changed"):
        return requested
    st = get_store()
    rows = st.rankings(job_id)
    if not rows:
        return "full"
    r0 = rows[0]
    jv = st.job_version(job_id)
    if r0["docset"] != docset_of(job_id):
        return "full"
    if r0["job_version"] == jv["version"]:
        return "rescore"
    old = st.job_version(job_id, r0["job_version"])
    if old and old["description"] == jv["description"] and jv["requirements_json"]:
        return "requirements_changed"
    return "full"


@app.post("/api/jobs/{job_id}/runs", status_code=202, dependencies=[Depends(require_token)])
async def start_run(job_id: str, body: RunRequest = RunRequest()):
    job_summary(job_id)
    if job_id in ACTIVE_BY_JOB:
        raise HTTPException(409, "an evaluation is already running for this job")
    st = get_store()
    docs = st.documents(job_id)
    if not docs:
        raise HTTPException(400, "upload at least one resume first")
    kind = decide_kind(job_id, body.kind or "auto")
    jv = st.job_version(job_id)
    reqs = [Requirement.model_validate(r) for r in json.loads(jv["requirements_json"])] if jv["requirements_json"] else None
    job_input = JobInput(job_id=job_id, version=jv["version"], title=jv["title"], description=jv["description"], requirements=reqs)
    config = current_config(job_id)
    uploads = [
        StoredUpload(
            document_id=d["document_id"],
            candidate_id=d["candidate_id"],
            file_name=d["file_name"],
            media_type=d["media_type"],
            sha256=d["sha256"],
            size_bytes=d["size_bytes"],
            path=d["path"],
        )
        for d in docs
    ]
    previous = latest_ranking(job_id)
    run_id = "run_" + uuid.uuid4().hex[:10]
    docset = docset_of(job_id)
    ready = asyncio.Event()
    holder: Dict[str, LiveRun] = {}

    async def sink(ev: RunEvent):
        lr = holder.get("lr")
        if lr is None:
            return
        lr.events.append(ev)
        st.add_event(run_id, ev.seq, ev.model_dump_json())
        for q in list(lr.subscribers):
            q.put_nowait(ev)

    def cache_get(key):
        row = st.cache_get(key)
        if not row:
            return None
        try:
            return OUTPUT_TYPES[row["output_type"]].model_validate_json(row["json"])
        except Exception:  # noqa: BLE001 - stale cache entry: recompute
            return None

    def cache_put(key, out):
        st.cache_put(key, type(out).__name__, out.model_dump_json())

    def on_start(summary: RunSummary):
        lr = LiveRun(summary)
        holder["lr"] = lr
        LIVE[run_id] = lr
        ACTIVE_BY_JOB[job_id] = run_id
        st.save_run(j(summary), docset)
        ready.set()

    async def go():
        try:
            def attach(o):
                holder["lr"].orch = o

            art = await execute_run(
                run_id=run_id,
                job_id=job_id,
                kind=kind,
                uploads=uploads,
                job_input=job_input,
                config=config,
                previous=previous,
                llm=get_provider(),
                sink=sink,
                cache_get=cache_get,
                cache_put=cache_put,
                on_start=on_start,
                on_orchestrator=attach,
            )
            orch = art.orchestrator
            for tid, out in art.outputs.items():
                st.save_output(run_id, tid, type(out).__name__, out.model_dump_json())
            st.save_messages(run_id, [m.model_dump_json() for m in orch.messages])
            for cid, a in art.analyses.items():
                st.update_document(cid, name=a.profile.display_name, status="extracted")
            for r in orch.records.values():
                if r.agent == "resume_intelligence" and r.status == "failed" and r.candidate_id:
                    st.update_document(r.candidate_id, status="failed")
            if art.ranking:
                st.save_ranking(
                    art.ranking.ranking_id, job_id, run_id, job_input.version, config.version, now_iso(), docset, art.ranking.model_dump_json()
                )
            art.run.stats["qa_final_passed"] = art.qa_final.passed if art.qa_final else None
            st.save_run(j(art.run), docset)
            holder["lr"].summary = art.run
        except Exception as e:  # noqa: BLE001
            log.exception("run %s crashed", run_id)
            lr = holder.get("lr")
            if lr:
                lr.summary.status = "failed"
                lr.summary.stats["error"] = f"{type(e).__name__}: {e}"
                st.save_run(j(lr.summary), docset)
            ready.set()
        finally:
            ACTIVE_BY_JOB.pop(job_id, None)
            lr = holder.get("lr")
            if lr:
                lr.done.set()
                for q in list(lr.subscribers):
                    q.put_nowait(None)

    asyncio.create_task(go())
    await asyncio.wait_for(ready.wait(), timeout=30)
    if "lr" not in holder:
        raise HTTPException(500, "run failed to start")
    return j(holder["lr"].summary)


@app.get("/api/runs/{run_id}")
async def get_run(run_id: str):
    r = run_summary(run_id)
    if not r:
        raise HTTPException(404, "unknown run")
    return j(r)


@app.get("/api/runs/{run_id}/events")
async def run_events(run_id: str, after: int = 0):
    if run_id in LIVE:
        return [j(e) for e in LIVE[run_id].events if e.seq > after]
    return [json.loads(e) for e in get_store().events(run_id, after)]


@app.get("/api/runs/{run_id}/stream")
async def run_stream(run_id: str, request: Request):
    if run_id not in LIVE and not get_store().run(run_id):
        raise HTTPException(404, "unknown run")

    async def gen():
        lr = LIVE.get(run_id)
        if lr is None:
            for e in get_store().events(run_id):
                yield f"data: {e}\n\n"
            return
        q: asyncio.Queue = asyncio.Queue()
        lr.subscribers.append(q)
        try:
            for e in list(lr.events):
                yield f"data: {e.model_dump_json()}\n\n"
            seen = lr.events[-1].seq if lr.events else 0
            if lr.done.is_set():
                return
            while True:
                if await request.is_disconnected():
                    return
                try:
                    ev = await asyncio.wait_for(q.get(), timeout=15)
                except asyncio.TimeoutError:
                    yield ": keep-alive\n\n"
                    continue
                if ev is None:
                    return
                if ev.seq > seen:
                    seen = ev.seq
                    yield f"data: {ev.model_dump_json()}\n\n"
        finally:
            if q in lr.subscribers:
                lr.subscribers.remove(q)

    return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.get("/api/runs/{run_id}/messages")
async def run_messages(run_id: str):
    if run_id in LIVE and LIVE[run_id].orch is not None and not LIVE[run_id].done.is_set():
        return [j(m) for m in LIVE[run_id].orch.messages]
    return [json.loads(m) for m in get_store().messages(run_id)]


@app.get("/api/runs/{run_id}/tasks/{task_id}/output")
async def task_output(run_id: str, task_id: str):
    lr = LIVE.get(run_id)
    if lr and lr.orch is not None and task_id in lr.orch.outputs:
        return j(lr.orch.outputs[task_id])
    o = get_store().output(run_id, task_id)
    if not o:
        raise HTTPException(404, "no output for this task (not finished, failed, or unknown)")
    return json.loads(o["json"])


# =================================================================== rankings
@app.get("/api/jobs/{job_id}/rankings")
async def rankings(job_id: str):
    out = []
    for r in get_store().rankings(job_id):
        rk = Ranking.model_validate_json(r["json"])
        out.append(
            {
                "ranking_id": r["ranking_id"],
                "run_id": r["run_id"],
                "job_version": r["job_version"],
                "config_version": r["config_version"],
                "created_at": r["created_at"],
                "entries": [j(e) for e in rk.entries],
            }
        )
    return out


@app.get("/api/jobs/{job_id}/rankings/compare")
async def compare(job_id: str, a: str, b: str):
    st = get_store()
    ra, rb = st.ranking(a), st.ranking(b)
    if not ra or not rb:
        raise HTTPException(404, "unknown ranking")
    A, B = Ranking.model_validate_json(ra["json"]), Ranking.model_validate_json(rb["json"])
    ea = {e.candidate_id: e for e in A.entries}
    eb = {e.candidate_id: e for e in B.entries}
    rows = []
    for cid in sorted(set(ea) | set(eb), key=lambda c: (eb[c].rank if c in eb else 999)):
        x, y = ea.get(cid), eb.get(cid)
        rows.append(
            {
                "candidate_id": cid,
                "name": (y or x).candidate_name,
                "rank_a": x.rank if x else None,
                "rank_b": y.rank if y else None,
                "score_a": x.final_score if x else None,
                "score_b": y.final_score if y else None,
                "rank_delta": (x.rank - y.rank) if x and y else None,
                "score_delta": round(y.final_score - x.final_score, 2) if x and y else None,
            }
        )
    ca = st.config(job_id, ra["config_version"])
    cb = st.config(job_id, rb["config_version"])
    cfa = json.loads(ca["json"]) if ca else {}
    cfb = json.loads(cb["json"]) if cb else {}
    config_diff = {k: {"a": cfa.get(k), "b": cfb.get(k)} for k in set(cfa) | set(cfb) if k != "version" and cfa.get(k) != cfb.get(k)}
    ja, jb = st.job_version(job_id, ra["job_version"]), st.job_version(job_id, rb["job_version"])
    job_diff = {}
    if ja and jb and ja["version"] != jb["version"]:
        job_diff = {
            "description_changed": ja["description"] != jb["description"],
            "requirements_changed": ja["requirements_json"] != jb["requirements_json"],
            "reason_b": jb["reason"],
        }
    return {"a": j(A), "b": j(B), "rows": rows, "config_diff": config_diff, "job_diff": job_diff}


@app.get("/api/jobs/{job_id}/rankings/{ranking_id}")
async def get_ranking(job_id: str, ranking_id: str):
    r = get_store().ranking(ranking_id)
    if not r or r["job_id"] != job_id:
        raise HTTPException(404, "unknown ranking")
    return json.loads(r["json"])


# ============================================================ bench and demo
@app.get("/api/benchmarks/latest")
async def bench_latest():
    p = BENCH_RESULTS / "latest.json"
    if not p.exists():
        return {"available": False}
    return {"available": True, **json.loads(p.read_text(encoding="utf-8"))}


@app.get("/api/benchmarks/history")
async def bench_history():
    d = BENCH_RESULTS / "history"
    out = []
    if d.exists():
        for f in sorted(d.glob("*.json"), reverse=True)[:30]:
            try:
                data = json.loads(f.read_text(encoding="utf-8"))
                out.append({"run_at": data.get("run_at"), "dataset": data.get("dataset"), "summary": data.get("summary")})
            except Exception:  # noqa: BLE001
                continue
    return out


@app.post("/api/demo/load", dependencies=[Depends(require_token)])
async def demo_load():
    jobs = sorted((DEMO_DIR / "jobs").glob("*.txt"))
    resumes = sorted(p for p in (DEMO_DIR / "resumes").glob("*") if p.suffix.lower() in (".pdf", ".docx", ".txt"))
    if not jobs or not resumes:
        raise HTTPException(404, "demo dataset not generated - run: python bench/generate_dataset.py")
    text = jobs[0].read_text(encoding="utf-8")
    first = next((l.strip() for l in text.splitlines() if l.strip()), "Demo job")
    title = "[DEMO] " + first.lstrip("# ").strip()[:80]
    job_id = "job_" + uuid.uuid4().hex[:10]
    st, cfg = get_store(), get_settings()
    st.create_job(job_id, title, text, now_iso(), ScoringConfig().model_dump_json())
    for p in resumes:
        data = p.read_bytes()
        try:
            media = validate_upload(data, p.name, int(cfg.max_upload_mb * 1024 * 1024))
        except UploadRejected:
            continue
        sha = hashlib.sha256(data).hexdigest()
        cid = "c_" + uuid.uuid4().hex[:10]
        path = cfg.upload_dir / f"{cid}{p.suffix.lower()}"
        path.write_bytes(data)
        st.add_document(
            {
                "candidate_id": cid,
                "job_id": job_id,
                "document_id": "d_" + sha[:16],
                "file_name": p.name,
                "media_type": media,
                "sha256": sha,
                "size_bytes": len(data),
                "path": str(path),
                "uploaded_at": now_iso(),
                "name": None,
                "status": "uploaded",
            }
        )
    return job_detail(job_id)


# ================================================================== frontend
DIST = ROOT / "frontend" / "dist"
if s.serve_frontend and DIST.exists():

    @app.get("/{full_path:path}", include_in_schema=False)
    async def spa(full_path: str):
        if full_path.startswith("api/"):
            raise HTTPException(404, "not found")
        target = (DIST / full_path).resolve()
        if full_path and target.is_file() and DIST.resolve() in target.parents:
            # Vite puts a content hash in every file under assets/, so those can be cached forever
            immutable = full_path.startswith("assets/")
            return FileResponse(target, headers={"Cache-Control": "public, max-age=31536000, immutable" if immutable else "no-cache"})
        # index.html names the current hashed bundle: always revalidate, or a redeploy keeps serving the old UI
        return FileResponse(DIST / "index.html", headers={"Cache-Control": "no-cache"})
