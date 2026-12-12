"""Run the ASCEND pipeline offline on a labelled dataset and score every stage.

    backend/.venv/Scripts/python bench/run_benchmark.py [--dataset synthetic_v1|organiser] [--llm none|auto]

Writes bench/results/latest.json, bench/results/latest.md and
bench/results/history/<timestamp>.json. Any metric that cannot be computed is
reported as "not_measured" with the reason. The synthetic dataset is NOT
organiser ground truth; the provenance string of the dataset is copied into
every result file.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
import traceback
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

BENCH = Path(__file__).resolve().parent
REPO = BENCH.parent
sys.path.insert(0, str(BENCH))
if str(REPO / "backend") not in sys.path:
    sys.path.insert(0, str(REPO / "backend"))

import metrics as M  # noqa: E402

GAP_CATEGORIES = {
    "missing_mandatory", "missing_preferred", "unspecified_duration",
    "missing_certification_details", "missing_contact", "prompt_injection",
}
NOT_MEASURED = "not_measured"


# ------------------------------------------------------------------ helpers


def dump(obj: Any) -> Any:
    """pydantic model -> plain data (recursively for dicts/lists); passthrough otherwise."""
    if hasattr(obj, "model_dump"):
        return obj.model_dump(mode="json")
    if isinstance(obj, dict):
        return {k: dump(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [dump(v) for v in obj]
    return obj


def not_measured(reason: str) -> dict:
    return {"status": NOT_MEASURED, "reason": reason}


def dataset_dir(name: str) -> Path:
    return BENCH / "ground_truth" / "organiser" if name == "organiser" else BENCH / "datasets" / name


def load_labels(ds: Path) -> dict:
    """{'job': job label, 'job_text': str, 'resumes': {stem: label}, 'provenance': str}."""
    labels_dir = ds / "labels"
    job_files = sorted(labels_dir.glob("job_*.json"))
    if not job_files:
        raise FileNotFoundError(f"no labels/job_*.json in {ds}")
    job = json.loads(job_files[0].read_text(encoding="utf-8"))
    job_path = ds / job.get("file", f"jobs/{job_files[0].stem[4:]}.txt")
    resumes = {
        p.stem: json.loads(p.read_text(encoding="utf-8"))
        for p in sorted(labels_dir.glob("*.json"))
        if not p.name.startswith("job_")
    }
    manifest = ds / "MANIFEST.json"
    prov = json.loads(manifest.read_text(encoding="utf-8")).get("provenance") if manifest.exists() else job.get("_provenance")
    return {
        "job": job,
        "job_text": job_path.read_text(encoding="utf-8") if job_path.exists() else "",
        "resumes": resumes,
        "provenance": prov or "unknown",
    }


def gap_keys_from_report(gaps: List[dict]) -> set:
    """Gap list (dicts) -> comparable keys: 'category:requirement_id' or 'category'."""
    out = set()
    for g in gaps:
        cat, rid = g.get("category"), g.get("requirement_id")
        out.add(f"{cat}:{rid}" if cat in ("missing_mandatory", "missing_preferred") and rid else cat)
    return out


def rank_metrics(order: List[str], scores: Dict[str, float], grades: Dict[str, float]) -> dict:
    return {
        "ndcg@5": M.ndcg_at_k(order, grades, 5),
        "ndcg@10": M.ndcg_at_k(order, grades, 10),
        "spearman": M.spearman(scores, grades),
        "kendall_tau_b": M.kendall_tau_b(scores, grades),
        "pairwise_accuracy": M.pairwise_accuracy(order, grades),
        "n": len(order),
    }


def _val(fv: Optional[dict]) -> Optional[str]:
    return fv.get("value") if isinstance(fv, dict) else None


# ------------------------------------------------------------- evaluations


def eval_extraction(result, labels: dict) -> dict:
    fields: Dict[str, List[bool]] = defaultdict(list)
    skill_pairs, demo_pairs, failures = [], [], []
    for stem, lab in labels["resumes"].items():
        a = result.analyses.get(lab["file"])
        if a is None:
            failures.append({"file": lab["file"], "error": "no analysis produced"})
            continue
        p = dump(a)["profile"]
        c = p.get("contact") or {}
        checks = {
            "name": M.str_equal(_val(c.get("name")), lab["name"]),
            "email": M.str_equal(_val(c.get("email")), lab["email"]),
            "phone": M.phone_equal(_val(c.get("phone")), lab["phone"]),
        }
        for k, v in checks.items():
            fields[k].append(v)
            if not v:
                failures.append({"file": lab["file"], "field": k, "gold": lab.get(k), "pred": _val(c.get(k))})
        # education
        edu = p.get("education") or []
        for pi, gi in M.align(edu, lab["education"], key=lambda x, g: M.token_jaccard(x.get("institution"), g["institution"])):
            g, x = lab["education"][gi], (edu[pi] if pi is not None else {})
            fields["education.degree_level"].append(x.get("degree_level") == g["degree_level"])
            fields["education.institution"].append(M.str_equal(x.get("institution"), g["institution"]))
        # experience
        exp = p.get("experience") or []
        key = lambda x, g: M.token_jaccard(f"{x.get('title')} {x.get('company')}", f"{g['title']} {g['company']}")  # noqa: E731
        for pi, gi in M.align(exp, lab["experience"], key=key):
            g, x = lab["experience"][gi], (exp[pi] if pi is not None else None)
            if x is None:
                for f in ("title", "company", "start", "end"):
                    fields[f"experience.{f}"].append(False)
                failures.append({"file": lab["file"], "field": "experience", "gold": g, "pred": None})
                continue
            ok = {
                "title": M.str_equal(x.get("title"), g["title"]),
                "company": M.str_equal(x.get("company"), g["company"]),
                "start": M.date_equal(x.get("start"), g["start"]),
                "end": M.date_equal(None if x.get("is_current") else x.get("end"), g["end"]),
            }
            for f, v in ok.items():
                fields[f"experience.{f}"].append(v)
                if not v:
                    failures.append({"file": lab["file"], "field": f"experience.{f}", "gold": g[f], "pred": x.get(f)})
        # certifications
        certs = p.get("certifications") or []
        for pi, gi in M.align(certs, lab["certifications"], key=lambda x, g: M.token_jaccard(x.get("name"), g["name"])):
            g, x = lab["certifications"][gi], (certs[pi] if pi is not None else {})
            fields["certifications.name"].append(M.str_equal(x.get("name"), g["name"]))
            fields["certifications.complete"].append(pi is not None and bool(x.get("is_complete")) == g["complete"])
        # skills
        sk = [s for s in p.get("skills") or [] if not str(s.get("skill_id", "")).startswith("raw:")]
        pred = {s["skill_id"] for s in sk}
        pred_demo = {s["skill_id"] for s in sk if set(s.get("contexts") or []) & {"experience", "project"}}
        skill_pairs.append((pred, set(lab["skills"])))
        demo_pairs.append((pred_demo, set(lab["demonstrated_skills"])))
        fp, fn = sorted(pred - set(lab["skills"])), sorted(set(lab["skills"]) - pred)
        if fp or fn:
            failures.append({"file": lab["file"], "field": "skills", "false_positives": fp, "false_negatives": fn})
    field_acc = {k: {"accuracy": M.accuracy(v), "n": len(v)} for k, v in sorted(fields.items())}
    all_flags = [x for v in fields.values() for x in v]
    return {
        "field_accuracy": field_acc,
        "overall_field_accuracy": M.accuracy(all_flags),
        "skills": M.micro_prf(skill_pairs),
        "demonstrated_skills": M.micro_prf(demo_pairs),
        "failures": failures,
    }


def eval_job(result, labels: dict) -> dict:
    job = dump(result.job)
    gold = labels["job"]
    reqs = job.get("requirements") or []

    def skill_set(priority: str) -> set:
        s = set()
        for r in reqs:
            if r.get("kind") == "skill" and r.get("priority") == priority:
                s.add(r.get("skill_id"))
                s.update(r.get("alternatives") or [])
        return s

    mand, pref = skill_set("mandatory"), skill_set("preferred")
    years = [r.get("min_years") for r in reqs if r.get("kind") == "experience" and r.get("min_years") is not None]
    degrees = [r.get("degree_level") for r in reqs if r.get("kind") == "education" and r.get("degree_level")]
    return {
        "mandatory_skills": {**M.set_prf(mand, gold["mandatory_skills"]),
                             "false_positives": sorted(mand - set(gold["mandatory_skills"])),
                             "false_negatives": sorted(set(gold["mandatory_skills"]) - mand)},
        "preferred_skills": {**M.set_prf(pref, gold["preferred_skills"]),
                             "false_positives": sorted(pref - set(gold["preferred_skills"])),
                             "false_negatives": sorted(set(gold["preferred_skills"]) - pref)},
        "min_years": {"pred": max(years) if years else None, "gold": gold.get("min_years"),
                      "correct": bool(years) and float(max(years)) == float(gold.get("min_years", -1))},
        "degree_level": {"pred": degrees, "gold": gold.get("degree_level"), "correct": gold.get("degree_level") in degrees},
    }


def eval_skill_matching(result, labels: dict) -> dict:
    job = dump(result.job)
    req_by_id = {r["requirement_id"]: r for r in job.get("requirements") or []}
    lenient_p, strict_p, gold_v, fps, fns = [], [], [], [], []
    unlabelled = 0
    for stem, lab in labels["resumes"].items():
        cid = result.candidate_by_file.get(lab["file"])
        smr = result.skills.get(cid) if cid else None
        if smr is None:
            continue
        for m in dump(smr).get("matches") or []:
            r = req_by_id.get(m["requirement_id"], {})
            ids = [r.get("skill_id") or m["requirement_id"].split(":", 1)[-1]] + list(r.get("alternatives") or [])
            keys = [f"skill:{i}" for i in ids if f"skill:{i}" in lab["requirement_matches"]]
            if not keys:
                unlabelled += 1
                continue
            g = any(lab["requirement_matches"][k] for k in keys)
            pl = m["match_type"] != "missing"
            lenient_p.append(pl)
            strict_p.append(m["match_type"] in ("exact", "synonym"))
            gold_v.append(g)
            item = {"file": lab["file"], "requirement_id": m["requirement_id"], "match_type": m["match_type"]}
            if pl and not g:
                fps.append(item)
            elif g and not pl:
                fns.append(item)
    if not gold_v:
        return not_measured("no labelled skill matches")
    return {
        "lenient_any_non_missing": M.binary_prf(lenient_p, gold_v),
        "strict_exact_or_synonym": M.binary_prf(strict_p, gold_v),
        "unlabelled_requirements": unlabelled,
        "false_positives": fps,
        "false_negatives": fns,
    }


def eval_ranking(result, labels: dict) -> dict:
    rk = dump(result.ranking)
    file_of = {cid: f for f, cid in result.candidate_by_file.items()}
    grade_by_file = {lab["file"]: lab["relevance_grade"] for lab in labels["resumes"].values()}
    entries = sorted(rk.get("entries") or [], key=lambda e: e["rank"])
    order = [e["candidate_id"] for e in entries]
    scores = {e["candidate_id"]: float(e["final_score"]) for e in entries}
    grades = {cid: grade_by_file[file_of[cid]] for cid in order if file_of.get(cid) in grade_by_file}
    out = rank_metrics(order, scores, grades)
    out["order"] = [{"rank": e["rank"], "file": file_of.get(e["candidate_id"]), "score": e["final_score"],
                     "grade": grades.get(e["candidate_id"])} for e in entries]
    return out


def eval_gaps(result, labels: dict) -> dict:
    pairs, pred_flags, gold_flags, failures = [], [], [], []
    per_cat: Dict[str, List[tuple]] = defaultdict(list)
    for stem, lab in labels["resumes"].items():
        cid = result.candidate_by_file.get(lab["file"])
        if cid is None or cid not in result.gaps:
            continue
        keys = {k for k in gap_keys_from_report(dump(result.gaps[cid]).get("gaps") or []) if k.split(":")[0] in GAP_CATEGORIES}
        qa = result.extraction_qa.get(cid)
        if qa is not None and any(c["name"] == "prompt_injection_text" and not c["passed"] for c in dump(qa).get("checks") or []):
            keys.add("prompt_injection")
        gold = set(lab["expected_gaps"])
        pairs.append((keys, gold))
        for cat in GAP_CATEGORIES:
            per_cat[cat].append(({k for k in keys if k.split(":")[0] == cat}, {k for k in gold if k.split(":")[0] == cat}))
        if keys != gold:
            failures.append({"file": lab["file"], "false_positives": sorted(keys - gold), "false_negatives": sorted(gold - keys)})
    if not pairs:
        return not_measured("no gap reports")
    return {"overall": M.micro_prf(pairs), "by_category": {c: M.micro_prf(v) for c, v in sorted(per_cat.items())},
            "failures": failures}


def eval_reports(result) -> dict:
    qa = dump(result.qa_final)
    checks = qa.get("checks") or []
    failed = [c for c in checks if not c["passed"]]
    return {
        "qa_final_passed": qa.get("passed"),
        "checks": len(checks),
        "pass_rate": (len(checks) - len(failed)) / len(checks) if checks else None,
        "failed_checks": len(failed),
        "failed": [{"name": c["name"], "severity": c["severity"], "candidate_id": c.get("candidate_id"), "detail": c["detail"]}
                   for c in failed],
        "reports_generated": len(result.reports or {}),
    }


def eval_runtime(result, wall_ms: int) -> dict:
    run = dump(result.run)
    by_agent: Dict[str, List[int]] = defaultdict(list)
    for t in run.get("tasks") or []:
        if t.get("duration_ms") is not None:
            by_agent[t["agent"]].append(t["duration_ms"])
    return {
        "wall_clock_ms": wall_ms,
        "run_duration_ms": run.get("duration_ms"),
        "status": run.get("status"),
        "per_stage_ms": {a: {"tasks": len(v), "total": sum(v), "mean": sum(v) / len(v), "max": max(v)}
                         for a, v in sorted(by_agent.items())},
        "failed_tasks": [t["task_id"] for t in run.get("tasks") or [] if t.get("status") == "failed"],
    }


def safe(fn, *a) -> dict:
    try:
        return fn(*a)
    except Exception as e:  # a broken stage must not hide the others
        return {**not_measured(f"{type(e).__name__}: {e}"), "trace": traceback.format_exc(limit=3)}


# ----------------------------------------------------------------- output


def _f(x) -> str:
    return f"{x:.3f}" if isinstance(x, (int, float)) and not isinstance(x, bool) else str(x)


def to_markdown(out: dict) -> str:
    m = out["metrics"]
    rows = []

    def get(d, *path):
        for p in path:
            if not isinstance(d, dict) or d.get("status") == NOT_MEASURED:
                return NOT_MEASURED
            d = d.get(p, NOT_MEASURED)
        return d

    rows += [
        ("Extraction", "overall field accuracy", get(m, "extraction", "overall_field_accuracy")),
        ("Extraction", "skill F1", get(m, "extraction", "skills", "f1")),
        ("Extraction", "demonstrated-skill F1", get(m, "extraction", "demonstrated_skills", "f1")),
        ("Job requirements", "mandatory skill F1", get(m, "job_requirements", "mandatory_skills", "f1")),
        ("Job requirements", "preferred skill F1", get(m, "job_requirements", "preferred_skills", "f1")),
        ("Job requirements", "min_years correct", get(m, "job_requirements", "min_years", "correct")),
        ("Job requirements", "degree correct", get(m, "job_requirements", "degree_level", "correct")),
        ("Skill matching", "F1 (any non-missing)", get(m, "skill_matching", "lenient_any_non_missing", "f1")),
        ("Skill matching", "F1 (exact/synonym)", get(m, "skill_matching", "strict_exact_or_synonym", "f1")),
        ("Ranking", "NDCG@5", get(m, "ranking", "ndcg@5")),
        ("Ranking", "NDCG@10", get(m, "ranking", "ndcg@10")),
        ("Ranking", "Spearman", get(m, "ranking", "spearman")),
        ("Ranking", "Kendall tau-b", get(m, "ranking", "kendall_tau_b")),
        ("Ranking", "pairwise accuracy", get(m, "ranking", "pairwise_accuracy")),
        ("Gap detection", "micro F1", get(m, "gaps", "overall", "f1")),
        ("Reports", "final QA pass rate", get(m, "reports", "pass_rate")),
        ("Reports", "failed QA checks", get(m, "reports", "failed_checks")),
        ("Runtime", "wall clock ms", get(m, "runtime", "wall_clock_ms")),
    ]
    lines = [
        f"# ASCEND benchmark - {out['dataset']}",
        "",
        f"Run at {out['run_at']} - LLM mode `{out['llm_mode']}`.",
        "",
        f"> Provenance: {out['provenance']}",
        "",
        "| Stage | Metric | Value |",
        "|---|---|---|",
    ]
    lines += [f"| {a} | {b} | {_f(c)} |" for a, b, c in rows]
    nm = [k for k, v in m.items() if isinstance(v, dict) and v.get("status") == NOT_MEASURED]
    if nm:
        lines += ["", "Not measured: " + ", ".join(f"{k} ({m[k]['reason']})" for k in nm)]
    lines += ["", f"Failure lists are in `latest.json` ({sum(len(v) for v in out['failures'].values())} items)."]
    return "\n".join(lines) + "\n"


def write_results(out: dict) -> Path:
    res = BENCH / "results"
    (res / "history").mkdir(parents=True, exist_ok=True)
    text = json.dumps(out, indent=2, default=str)
    (res / "latest.json").write_text(text, encoding="utf-8")
    (res / "latest.md").write_text(to_markdown(out), encoding="utf-8")
    stamp = out["run_at"].replace(":", "").replace("-", "")
    hist = res / "history" / f"{stamp}.json"
    hist.write_text(text, encoding="utf-8")
    return hist


# ------------------------------------------------------------------- main


def run(dataset: str, llm_mode: str) -> dict:
    ds = dataset_dir(dataset)
    has_resumes = (ds / "resumes").is_dir() and any((ds / "resumes").iterdir())
    if not (ds / "labels").is_dir() or not has_resumes:
        raise SystemExit(f"dataset '{dataset}' not found or empty at {ds} (see bench/README.md)")
    labels = load_labels(ds)
    files = [ds / "resumes" / lab["file"] for lab in labels["resumes"].values()]
    title = labels["job"].get("title") or labels["job_text"].splitlines()[0]

    from app.orchestrator.workflow import evaluate_offline  # lazy: written by the lead in parallel

    t0 = time.perf_counter()
    result = asyncio.run(evaluate_offline(title, labels["job_text"], files, llm_mode=llm_mode))
    wall = int((time.perf_counter() - t0) * 1000)

    metrics = {
        "extraction": safe(eval_extraction, result, labels),
        "job_requirements": safe(eval_job, result, labels),
        "skill_matching": safe(eval_skill_matching, result, labels),
        "ranking": safe(eval_ranking, result, labels),
        "gaps": safe(eval_gaps, result, labels),
        "reports": safe(eval_reports, result),
        "runtime": safe(eval_runtime, result, wall),
    }
    failures = {
        "extraction": metrics["extraction"].pop("failures", []),
        "skill_matching_false_positives": metrics["skill_matching"].pop("false_positives", []),
        "skill_matching_false_negatives": metrics["skill_matching"].pop("false_negatives", []),
        "gaps": metrics["gaps"].pop("failures", []),
        "final_qa": metrics["reports"].get("failed", []),
    }
    return {
        "run_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "dataset": dataset,
        "provenance": labels["provenance"],
        "llm_mode": llm_mode,
        "reference_date": os.environ.get("REFERENCE_DATE"),
        "n_resumes": len(files),
        "metrics": metrics,
        "failures": failures,
    }


def main() -> None:
    ap = argparse.ArgumentParser(description="ASCEND offline benchmark")
    ap.add_argument("--dataset", default="synthetic_v1", help="dataset folder under bench/datasets, or 'organiser'")
    ap.add_argument("--llm", default="none", choices=["none", "auto"])
    a = ap.parse_args()
    os.environ.setdefault("REFERENCE_DATE", "2026-12-01")
    out = run(a.dataset, a.llm)
    hist = write_results(out)
    print(to_markdown(out))
    print(f"wrote bench/results/latest.json, latest.md and {hist.relative_to(REPO)}")


if __name__ == "__main__":
    main()
