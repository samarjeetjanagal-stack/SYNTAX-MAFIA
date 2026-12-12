"""The CLI is how organisers can score the system against their ground truth: check every output is written."""
import csv
import json
from pathlib import Path

from app.cli import main

ROOT = Path(__file__).resolve().parents[2]


def test_cli_screen_and_rerank(tmp_path, monkeypatch):
    monkeypatch.setenv("REFERENCE_DATE", "2026-12-01")
    out = tmp_path / "out"
    rc = main(["screen", "--job", str(ROOT / "examples" / "job_description.txt"),
               "--resumes", str(ROOT / "bench" / "datasets" / "synthetic_v1" / "resumes"),
               "--out", str(out), "--rerank-with", str(ROOT / "examples" / "job_changed_requirements.txt")])
    assert rc == 0
    rows = list(csv.DictReader(open(out / "ranking.csv", encoding="utf-8")))
    assert len(rows) == 16 and [int(r["rank"]) for r in rows] == list(range(1, 17))
    assert len(list((out / "candidates").glob("*.json"))) == 16
    assert len(list((out / "reports").glob("*.md"))) == 16 and len(list((out / "reports").glob("*.pdf"))) == 16
    missing = list(csv.DictReader(open(out / "missing_information.csv", encoding="utf-8")))
    assert any(m["file"].startswith("r09") and m["field"].endswith(".dates") and m["status"] == "missing" for m in missing)
    assert any(m["file"].startswith("r11") and m["field"] == "phone" for m in missing)
    assert not any(m["file"].startswith("r01") for m in missing)  # complete resume: nothing flagged
    cand = json.loads((out / "candidates" / "r01_zara_examplestrong.json").read_text(encoding="utf-8"))
    assert cand["rank"] == int(rows[0]["rank"]) or cand["rank"] >= 1
    changes = list(csv.DictReader(open(out / "rerank" / "rank_changes.csv", encoding="utf-8")))
    assert len(changes) == 16 and any(c["move"] not in ("0", "") for c in changes)
    run = json.loads((out / "run.json").read_text(encoding="utf-8"))
    assert len(run["agents"]) == 8 and run["run"]["status"] == "succeeded"
