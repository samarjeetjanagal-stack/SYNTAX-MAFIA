"""Unit tests for bench/metrics.py and the pure scoring helpers of bench/run_benchmark.py."""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import pytest

BENCH = Path(__file__).resolve().parents[2] / "bench"
sys.path.insert(0, str(BENCH))

import metrics as M  # noqa: E402


def test_set_prf_known_example():
    r = M.set_prf({"a", "b", "c"}, {"b", "c", "d", "e"})
    assert (r["tp"], r["fp"], r["fn"]) == (2, 1, 2)
    assert r["precision"] == pytest.approx(2 / 3)
    assert r["recall"] == pytest.approx(0.5)
    assert r["f1"] == pytest.approx(2 * (2 / 3) * 0.5 / (2 / 3 + 0.5))


def test_set_prf_edge_cases():
    assert M.set_prf(set(), set())["f1"] == 1.0
    assert M.set_prf({"x"}, set())["precision"] == 0.0
    assert M.set_prf(set(), {"x"})["recall"] == 0.0


def test_micro_prf_sums_counts():
    r = M.micro_prf([({"a"}, {"a"}), ({"b"}, {"c"})])
    assert (r["tp"], r["fp"], r["fn"]) == (1, 1, 1)
    assert r["f1"] == pytest.approx(0.5)


def test_binary_prf():
    r = M.binary_prf([True, True, False, False], [True, False, True, False])
    assert (r["tp"], r["fp"], r["fn"], r["tn"]) == (1, 1, 1, 1)
    assert r["accuracy"] == 0.5
    with pytest.raises(ValueError):
        M.binary_prf([True], [])


def test_field_equality_helpers():
    assert M.str_equal("  Zara  Examplestrong ", "zara examplestrong")
    assert M.str_equal("B.S.", "b s")
    assert not M.str_equal("Acme", "Acme Ltd")
    assert M.phone_equal("+1 (555) 0141", "+1-555-0141")
    assert M.date_equal("2019-03", "2019-03")
    assert M.date_equal("2019-3", "2019-03")
    assert not M.date_equal("2019-04", "2019-03")
    assert M.date_equal("2019-07", "2019")  # gold has year precision
    assert not M.date_equal("2019", "2019-07")  # pred less precise than gold
    assert M.date_equal("present", None)
    assert M.date_equal(None, None)
    assert not M.date_equal(None, "2020")
    assert M.accuracy([True, False, True, True]) == 0.75
    assert M.accuracy([]) is None


def test_align_greedy():
    pred = [{"t": "Backend Engineer"}, {"t": "Data Analyst"}]
    gold = [{"t": "Data Analyst"}, {"t": "Senior Backend Engineer"}, {"t": "Chef"}]
    pairs = M.align(pred, gold, key=lambda p, g: M.token_jaccard(p["t"], g["t"]))
    assert pairs == [(1, 0), (0, 1), (None, 2)]


def test_ndcg_perfect_and_reversed():
    grades = {"a": 3, "b": 2, "c": 1, "d": 0}
    assert M.ndcg_at_k(["a", "b", "c", "d"], grades, 4) == pytest.approx(1.0)
    assert M.ndcg_at_k(["a", "b", "c", "d"], grades, 2) == pytest.approx(1.0)
    rev = M.ndcg_at_k(["d", "c", "b", "a"], grades, 4)
    assert 0 < rev < 1
    # known value: gains [0,1,3,7] at positions 1..4 vs ideal [7,3,1,0]
    dcg = 0 + 1 / math.log2(3) + 3 / math.log2(4) + 7 / math.log2(5)
    idcg = 7 + 3 / math.log2(3) + 1 / math.log2(4)
    assert rev == pytest.approx(dcg / idcg)


def test_ndcg_ties_are_perfect_either_way():
    grades = {"a": 2, "b": 2, "c": 0}
    assert M.ndcg_at_k(["b", "a", "c"], grades, 3) == pytest.approx(1.0)
    assert M.ndcg_at_k([], grades, 3) == 0.0
    assert M.ndcg_at_k(["a"], {"a": 0}, 1) == 0.0


def test_spearman_and_kendall():
    a = {"x": 1, "y": 2, "z": 3, "w": 4}
    assert M.spearman(a, a) == pytest.approx(1.0)
    assert M.kendall_tau_b(a, a) == pytest.approx(1.0)
    rev = {k: -v for k, v in a.items()}
    assert M.spearman(a, rev) == pytest.approx(-1.0)
    assert M.kendall_tau_b(a, rev) == pytest.approx(-1.0)
    # one adjacent swap of 4 items: rho = 1 - 6*2/(4*15) = 0.8, tau = (5-1)/6
    sw = {"x": 1, "y": 2, "z": 4, "w": 3}
    assert M.spearman(a, sw) == pytest.approx(0.8)
    assert M.kendall_tau_b(a, sw) == pytest.approx(4 / 6)
    assert M.spearman({"x": 1}, {"x": 1}) is None


def test_kendall_tau_b_with_ties():
    # scipy.stats.kendalltau([1,2,3,4],[1,1,2,2]).statistic == 0.8164965809
    a = {"p": 1, "q": 2, "r": 3, "s": 4}
    b = {"p": 1, "q": 1, "r": 2, "s": 2}
    assert M.kendall_tau_b(a, b) == pytest.approx(0.8164965809)
    # spearman with ties uses average ranks: scipy gives 0.894427191
    assert M.spearman(a, b) == pytest.approx(0.894427191)


def test_pairwise_accuracy():
    grades = {"a": 3, "b": 2, "c": 2, "d": 0}
    assert M.pairwise_accuracy(["a", "b", "c", "d"], grades) == 1.0
    assert M.pairwise_accuracy(["d", "c", "b", "a"], grades) == 0.0
    # tie pair (b,c) is ignored; swapping a and b breaks 1 of 5 pairs
    assert M.pairwise_accuracy(["b", "a", "c", "d"], grades) == pytest.approx(4 / 5)
    assert M.pairwise_accuracy(["a"], {"a": 1}) is None


def test_order_to_scores_roundtrip():
    s = M.order_to_scores(["a", "b", "c"])
    assert s["a"] > s["b"] > s["c"]
    assert M.spearman(s, {"a": 3, "b": 2, "c": 1}) == pytest.approx(1.0)


# ------------------------------------------------------- run_benchmark helpers
import run_benchmark as RB  # noqa: E402


def test_run_benchmark_imports_lazily():
    # the workflow module may not exist yet; importing the runner must not need it
    assert "app.orchestrator.workflow" not in RB.__dict__


def test_dataset_labels_are_consistent():
    ds = BENCH / "datasets" / "synthetic_v1"
    if not (ds / "MANIFEST.json").exists():
        pytest.skip("dataset not generated")
    man = json.loads((ds / "MANIFEST.json").read_text(encoding="utf-8"))
    assert "not organiser ground truth" in man["provenance"]
    labels = RB.load_labels(ds)
    assert len(labels["resumes"]) == 16
    job = labels["job"]
    for stem, lab in labels["resumes"].items():
        assert (ds / "resumes" / lab["file"]).exists()
        assert set(lab["requirement_matches"]) == {f"skill:{s}" for s in job["mandatory_skills"] + job["preferred_skills"]}
        assert 0 <= lab["relevance_grade"] <= 3
        assert set(lab["demonstrated_skills"]) <= set(lab["skills"])
        if lab["phone"]:
            assert lab["phone"].startswith("+1 (202) 555-01")
        assert lab["email"].endswith("@example.com")


def test_gap_key_mapping():
    assert RB.gap_keys_from_report([
        {"category": "missing_mandatory", "requirement_id": "skill:docker"},
        {"category": "missing_contact", "requirement_id": None},
        {"category": "employment_gap", "requirement_id": None},
    ]) == {"missing_mandatory:skill:docker", "missing_contact", "employment_gap"}


def test_rank_metrics_helper():
    grades = {"c1": 3, "c2": 2, "c3": 0}
    m = RB.rank_metrics(["c1", "c2", "c3"], {"c1": 90.0, "c2": 70.0, "c3": 10.0}, grades)
    assert m["ndcg@5"] == pytest.approx(1.0)
    assert m["spearman"] == pytest.approx(1.0)
    assert m["kendall_tau_b"] == pytest.approx(1.0)
    assert m["pairwise_accuracy"] == 1.0


def _oracle_result(labels):
    """A fake pipeline result built from the labels themselves (plain dicts): must score perfectly."""
    from types import SimpleNamespace

    job = labels["job"]
    reqs = [{"requirement_id": f"skill:{s}", "kind": "skill", "priority": "mandatory", "skill_id": s, "alternatives": []}
            for s in job["mandatory_skills"]]
    reqs += [{"requirement_id": f"skill:{s}", "kind": "skill", "priority": "preferred", "skill_id": s, "alternatives": []}
             for s in job["preferred_skills"]]
    reqs += [{"requirement_id": "exp:total", "kind": "experience", "priority": "mandatory", "min_years": job["min_years"]},
             {"requirement_id": "edu:degree", "kind": "education", "priority": "mandatory", "degree_level": job["degree_level"]}]
    r = SimpleNamespace(job={"requirements": reqs}, analyses={}, skills={}, gaps={}, extraction_qa={}, candidate_by_file={},
                        reports={}, qa_final={"checks": [{"name": "x", "passed": True, "severity": "info", "detail": ""}],
                                              "passed": True},
                        run={"tasks": [{"task_id": "t1", "agent": "resume_intelligence", "duration_ms": 5, "status": "succeeded"}]})
    entries = []
    for i, (stem, lab) in enumerate(sorted(labels["resumes"].items(), key=lambda kv: -kv[1]["relevance_grade"])):
        cid = f"c{i}"
        r.candidate_by_file[lab["file"]] = cid
        fv = lambda v: {"value": v} if v else None  # noqa: E731
        r.analyses[lab["file"]] = {"profile": {
            "contact": {"name": fv(lab["name"]), "email": fv(lab["email"]), "phone": fv(lab["phone"])},
            "education": lab["education"],
            "experience": [dict(e) for e in lab["experience"]],
            "certifications": [{"name": c["name"], "is_complete": c["complete"]} for c in lab["certifications"]],
            "skills": [{"skill_id": s, "contexts": ["experience"] if s in lab["demonstrated_skills"] else ["skills_section"]}
                       for s in lab["skills"]],
        }}
        r.skills[cid] = {"matches": [{"requirement_id": k, "match_type": "exact" if v else "missing"}
                                     for k, v in lab["requirement_matches"].items()]}
        gaps = []
        for g in lab["expected_gaps"]:
            if g == "prompt_injection":
                continue
            cat, _, rid = g.partition(":")
            gaps.append({"category": cat, "requirement_id": rid or None})
        r.gaps[cid] = {"gaps": gaps}
        r.extraction_qa[cid] = {"checks": [{"name": "prompt_injection_text",
                                            "passed": "prompt_injection" not in lab["expected_gaps"]}]}
        entries.append({"rank": i + 1, "candidate_id": cid, "final_score": 100 - 5 * i + lab["relevance_grade"]})
    r.ranking = {"entries": entries}
    return r


def test_oracle_result_scores_perfectly(monkeypatch):
    monkeypatch.setenv("REFERENCE_DATE", "2026-12-01")
    ds = BENCH / "datasets" / "synthetic_v1"
    if not (ds / "MANIFEST.json").exists():
        pytest.skip("dataset not generated")
    labels = RB.load_labels(ds)
    res = _oracle_result(labels)
    ex = RB.eval_extraction(res, labels)
    assert ex["overall_field_accuracy"] == 1.0, ex["failures"][:3]
    assert ex["skills"]["f1"] == 1.0 and ex["demonstrated_skills"]["f1"] == 1.0
    jb = RB.eval_job(res, labels)
    assert jb["mandatory_skills"]["f1"] == 1.0 and jb["min_years"]["correct"] and jb["degree_level"]["correct"]
    sm = RB.eval_skill_matching(res, labels)
    assert sm["lenient_any_non_missing"]["f1"] == 1.0 and not sm["false_positives"]
    rk = RB.eval_ranking(res, labels)
    assert rk["ndcg@5"] == pytest.approx(1.0) and rk["pairwise_accuracy"] == 1.0
    gp = RB.eval_gaps(res, labels)
    assert gp["overall"]["f1"] == 1.0, gp["failures"]
    assert RB.eval_reports(res)["pass_rate"] == 1.0
    assert RB.eval_runtime(res, 10)["per_stage_ms"]["resume_intelligence"]["total"] == 5
    out = {"run_at": "2026-12-01T00:00:00Z", "dataset": "synthetic_v1", "provenance": labels["provenance"],
           "llm_mode": "none", "metrics": {"extraction": ex, "ranking": rk, "gaps": RB.not_measured("x")},
           "failures": {"a": []}}
    md = RB.to_markdown(out)
    assert "NDCG@5" in md and "not_measured" in md
