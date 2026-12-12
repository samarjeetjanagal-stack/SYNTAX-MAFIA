"""Command-line screening: run the full multi-agent pipeline on a folder of resumes and write every output to disk.

    cd backend
    python -m app.cli screen --job ../examples/job_description.txt --resumes ../bench/datasets/synthetic_v1/resumes \
        --out ../out --rerank-with ../examples/job_changed_requirements.txt

Outputs (one folder, machine-readable first, so results can be scored against a ground truth):
    ranking.csv / ranking.json            rank, candidate, file, score, mandatory requirements met
    candidates/<file stem>.json           extracted structured profile, skill matches, experience checks,
                                          missing fields, gaps and score breakdown for one resume
    missing_information.csv               one row per absent / unclear field per resume
    skill_matches.csv                     one row per (resume, job requirement): match type, credit, evidence line
    reports/<rank>_<file stem>.md|.pdf    the Report Agent's evaluation report per candidate
    job_requirements.json                 what the Job Requirement agent extracted from the job description
    run.json                              run summary: agents, tasks, timings, QA result
    rerank/ (with --rerank-with)          the same outputs for the changed job, plus rank_changes.csv
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import json
import sys
from pathlib import Path
from typing import Dict, List, Optional

from .engine.reporting import render_pdf
from .orchestrator.workflow import AGENTS, OfflineResult, evaluate_offline
from .schemas import ScoringConfig

RESUME_EXT = {".pdf", ".docx", ".txt", ".md"}


# ------------------------------------------------------------------ missing information (judging criterion 4)
def missing_fields(analysis) -> List[dict]:
    """Field-level absence check on the extracted profile. status: missing (not in the resume) or unclear."""
    p = analysis.profile
    c = p.contact
    out: List[dict] = []

    def add(field: str, status: str, detail: str) -> None:
        out.append({"field": field, "status": status, "detail": detail})

    for name, fv in (("name", c.name), ("email", c.email), ("phone", c.phone)):
        if fv is None:
            add(name, "missing", f"no {name} found in the resume")
    if not p.education:
        add("education", "missing", "no education entry found")
    for i, ed in enumerate(p.education):
        if not ed.institution:
            add(f"education[{i}].institution", "missing", "institution not stated")
        if (ed.degree_level or "unknown") == "unknown":
            add(f"education[{i}].degree_level", "unclear", f"degree level unclear: {ed.degree or 'no degree text'}")
    if not p.experience:
        add("experience", "missing", "no work experience found")
    for i, r in enumerate(p.experience):
        label = r.title or r.company or f"role {i + 1}"
        if not r.title:
            add(f"experience[{i}].title", "missing", f"{label}: job title not stated")
        if not r.company:
            add(f"experience[{i}].company", "missing", f"{label}: company not stated")
        if not r.start:
            add(f"experience[{i}].dates", "missing", f"{label}: employment dates not given")
        elif "year_precision" in (r.flags or []):
            add(f"experience[{i}].dates", "unclear", f"{label}: year-only dates, duration approximate")
    if not p.skills:
        add("skills", "missing", "no skills found")
    for i, ct in enumerate(p.certifications):
        if not ct.is_complete:
            add(f"certifications[{i}]", "unclear", f"'{ct.name}': no issuer or date")
    return out


# ------------------------------------------------------------------ writers
def _stem(file_name: str) -> str:
    return Path(file_name).stem


def write_outputs(res: OfflineResult, out: Path) -> Dict[str, int]:
    out.mkdir(parents=True, exist_ok=True)
    (out / "candidates").mkdir(exist_ok=True)
    (out / "reports").mkdir(exist_ok=True)
    file_by_cid = {cid: f for f, cid in res.candidate_by_file.items()}
    evals = {e.candidate_id: e for e in (res.ranking.evaluations if res.ranking else [])}

    (out / "job_requirements.json").write_text(res.job.model_dump_json(indent=2) if res.job else "null", encoding="utf-8")

    ranks: Dict[str, int] = {}
    with open(out / "ranking.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["rank", "candidate", "file", "final_score", "mandatory_met", "mandatory_total"])
        for e in res.ranking.entries if res.ranking else []:
            ev = evals.get(e.candidate_id)
            met = total = ""
            if ev is not None:
                d = ev.model_dump()
                met, total = d.get("mandatory_met", ""), d.get("mandatory_total", "")
            w.writerow([e.rank, e.candidate_name, file_by_cid.get(e.candidate_id, ""), f"{e.final_score:.2f}", met, total])
            ranks[e.candidate_id] = e.rank
    (out / "ranking.json").write_text(res.ranking.model_dump_json(indent=2) if res.ranking else "null", encoding="utf-8")

    with open(out / "missing_information.csv", "w", newline="", encoding="utf-8") as mf, open(
        out / "skill_matches.csv", "w", newline="", encoding="utf-8"
    ) as sf:
        mw, sw = csv.writer(mf), csv.writer(sf)
        mw.writerow(["file", "candidate", "field", "status", "detail"])
        sw.writerow(["file", "candidate", "requirement_id", "requirement", "priority", "match_type", "matched_skill",
                     "evidence_strength", "credit", "evidence"])
        for f, cid in sorted(res.candidate_by_file.items()):
            a = res.analyses.get(f)
            if a is None:
                mw.writerow([f, "", "document", "missing", "resume could not be processed"])
                continue
            name = a.profile.display_name
            miss = missing_fields(a)
            for m in miss:
                mw.writerow([f, name, m["field"], m["status"], m["detail"]])
            sk = res.skills.get(cid)
            for m in sk.matches if sk else []:
                ev = m.evidence[0] if m.evidence else None
                sw.writerow([f, name, m.requirement_id, m.requirement_label, getattr(m.priority, "value", m.priority), m.match_type,
                             m.matched_skill_name or m.matched_skill_id or "", m.evidence_strength, f"{m.score:.2f}",
                             f"L{ev.line_start + 1}: {ev.text}" if ev else ""])
            doc = {
                "file": f,
                "candidate_id": cid,
                "rank": ranks.get(cid),
                "profile": a.profile.model_dump(mode="json", exclude={"sections"}),
                "missing_fields": miss,
                "skill_matches": sk.model_dump(mode="json") if sk else None,
                "experience_assessment": res.experience[cid].model_dump(mode="json") if cid in res.experience else None,
                "gaps": res.gaps[cid].model_dump(mode="json") if cid in res.gaps else None,
                "evaluation": evals[cid].model_dump(mode="json") if cid in evals else None,
            }
            (out / "candidates" / f"{_stem(f)}.json").write_text(json.dumps(doc, indent=2, ensure_ascii=False), encoding="utf-8")
            rep = res.reports.get(cid)
            if rep is not None:
                base = out / "reports" / f"{rep.rank:02d}_{_stem(f)}"
                base.with_suffix(".md").write_text(rep.markdown, encoding="utf-8")
                base.with_suffix(".pdf").write_bytes(render_pdf(rep))

    run = {
        "run": res.run.model_dump(mode="json"),
        "agents": {k: {"title": v.title, "description": v.description} for k, v in AGENTS.items()},
        "final_qa": res.qa_final.model_dump(mode="json") if res.qa_final else None,
    }
    (out / "run.json").write_text(json.dumps(run, indent=2, ensure_ascii=False), encoding="utf-8")
    return ranks


def write_rank_changes(before: OfflineResult, after: OfflineResult, out: Path) -> List[list]:
    b = {e.candidate_id: e for e in before.ranking.entries} if before.ranking else {}
    rows = []
    for e in after.ranking.entries if after.ranking else []:
        p = b.get(e.candidate_id)
        move = (p.rank - e.rank) if p else None
        rows.append([e.candidate_name, p.rank if p else "", e.rank, "new" if move is None else (f"+{move}" if move > 0 else str(move)),
                     f"{p.final_score:.2f}" if p else "", f"{e.final_score:.2f}"])
    with open(out / "rank_changes.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["candidate", "rank_before", "rank_after", "move", "score_before", "score_after"])
        w.writerows(rows)
    return rows


# ------------------------------------------------------------------ main
def _resumes(folder: Path) -> List[Path]:
    files = sorted(p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in RESUME_EXT)
    if not files:
        sys.exit(f"no resumes (.pdf .docx .txt .md) in {folder}")
    return files


def _title(text: str, given: Optional[str]) -> str:
    return given or next((ln.strip() for ln in text.splitlines() if ln.strip()), "Job")


async def _screen(args) -> int:
    files = _resumes(Path(args.resumes))
    job_text = Path(args.job).read_text(encoding="utf-8")
    cfg = ScoringConfig(**json.loads(Path(args.config).read_text(encoding="utf-8"))) if args.config else ScoringConfig()
    out = Path(args.out)
    print(f"screening {len(files)} resumes against {args.job} ...")
    res = await evaluate_offline(_title(job_text, args.title), job_text, files, config=cfg, llm_mode=args.llm)
    write_outputs(res, out)
    _print_ranking(res)
    print(f"status: {res.run.status} - outputs in {out.resolve()}")
    if args.rerank_with:
        new_text = Path(args.rerank_with).read_text(encoding="utf-8")
        print(f"\nre-ranking with changed job requirements from {args.rerank_with} ...")
        res2 = await evaluate_offline(_title(new_text, args.title), new_text, files, config=cfg, llm_mode=args.llm)
        write_outputs(res2, out / "rerank")
        rows = write_rank_changes(res, res2, out / "rerank")
        print(f"{'candidate':28} before  after  move")
        for r in rows:
            print(f"{r[0][:28]:28} {str(r[1]):>6} {r[2]:>6}  {r[3]}")
        print(f"rerank outputs in {(out / 'rerank').resolve()}")
    return 0 if res.run.status in ("succeeded", "partial") else 1


def _print_ranking(res: OfflineResult) -> None:
    if not res.ranking:
        return
    print(f"{'rank':>4}  {'score':>6}  candidate")
    for e in res.ranking.entries:
        print(f"{e.rank:>4}  {e.final_score:6.2f}  {e.candidate_name}")


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m app.cli", description="ASCEND multi-agent resume screening")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("screen", help="screen a folder of resumes against one job description")
    s.add_argument("--job", required=True, help="job description text file")
    s.add_argument("--resumes", required=True, help="folder with .pdf/.docx/.txt resumes")
    s.add_argument("--out", default="out", help="output folder (default: out)")
    s.add_argument("--title", help="job title (default: first line of the job description)")
    s.add_argument("--config", help="optional scoring config JSON (weights, mandatory policy, credits)")
    s.add_argument("--rerank-with", help="a changed job description: re-run and report rank changes")
    s.add_argument("--llm", default="none", choices=["none", "auto", "ollama", "anthropic"],
                   help="optional verified LLM assistance (default: none, fully deterministic)")
    args = ap.parse_args(argv)
    return asyncio.run(_screen(args))


if __name__ == "__main__":
    raise SystemExit(main())
