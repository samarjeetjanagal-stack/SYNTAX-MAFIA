# Development progress

_Last updated: 2026-12-12_

## Status

| Area | Status | Evidence |
|---|---|---|
| Data contracts | done | `backend/app/schemas` |
| Orchestrator (parallel DAG, retries, timeouts, validation, cache, QA correction) | done, tested | `tests/test_orchestrator.py` (9 tests) |
| Agents A–H | done, tested | unit tests per agent + `tests/test_end_to_end.py` |
| API + persistence + SSE | done, tested | `tests/test_end_to_end.py::test_api_flow_and_dynamic_rerank` |
| Dynamic re-ranking (cache reuse, versioned rankings, compare) | done, tested | same test: weights change → A/C cached, F re-runs |
| Frontend (9 pages, 3D animations) | done, builds with zero type errors | `npm run build`; manually exercised against the live backend (demo load → run → rankings) |
| Benchmark lab | done | `bench/results/latest.md` |
| CI workflow | done | `.github/workflows/ci.yml` |

## Tests

`cd backend && .venv/Scripts/python -m pytest -q` → **141 passed** (2026-12-12).
CI (`.github/workflows/ci.yml`) runs the tests, checks the dataset regenerates identically, runs the benchmark with
a regression gate, and type-checks + builds the frontend.

## Benchmark (synthetic_v1 — design-intent labels, NOT organiser ground truth)

| Metric | Round 1 | Round 2 | Round 3 (now) |
|---|---|---|---|
| Extraction overall field accuracy | 0.931 | **0.949** | 0.995 |
| Certification name accuracy (n=4) | 0.25 | **1.00** | 1.00 |
| Skill extraction F1 | 0.993 | 0.993 | 0.996 |
| JD mandatory / preferred skill F1 | 1.000 / 0.909 | 1.000 / **1.000** | 1.000 / 1.000 |
| Skill matching F1 (any match) | 0.906 | 0.906 | 0.906 |
| Ranking NDCG@5 / NDCG@10 | 0.885 / 0.941 | 0.885 / **0.970** | 0.885 / 0.970 |
| Spearman / Kendall τ-b / pairwise accuracy | 0.828 / 0.715 / 0.910 | **0.881 / 0.784 / 0.944** | 0.881 / 0.784 / 0.944 |
| Gap detection micro F1 | 0.690 (old labels) / 0.798 (current labels) | **0.990** | **0.995** |
| Final QA pass rate | 1.000 | 1.000 | 1.000 |

Note on gap F1: round 2 also expanded the labels, so 0.690 → 0.990 mixed two effects. Re-scoring the round-1 code
against the current labels gives 0.798: the like-for-like improvement is **0.798 → 0.990 → 0.995**.

Round 3 (after an independent adversarial review that confirmed 16 defects): DOCX role headers, Chef/Puppet taxonomy,
education in resumes without headings, non-software "engineer/architect" titles, certification role/level matching,
exam codes, "similar certification" scoped to its own clause, held-vs-mentioned certifications, certification clauses
no longer drop skills, Benchmark Lab showing real metrics, no-cache index.html, and the `app.cli` screening command.

Round 2 changes (each one a real defect, not threshold tuning):
1. Job analysis turned "… or a similar cloud certification" into an extra *cloud computing* skill requirement.
2. "AWS" alone in a skills list met the *AWS Solutions Architect* certification (subset fuzzy match).
3. Roles titled "Software Engineer" / "Web Developer" counted as 0 relevant years when bullets named no technology.
4. "or a similar certification" was ignored; a related AWS certification now partially meets it.
5. The issuer was inferred from a vendor word in the certification name ("AWS Certified Developer" → Amazon),
   hiding incomplete certifications; "- Associate" was cut from names; unknown issuers stayed in the name.
6. Experience below the required years (but above half) produced no gap at all; it is now a warning.
7. A required skill covered only by a related skill was hidden from the gap report.
8. The labels covered only skill gaps; experience, degree and certification gap labels were added from the
   generator's source records (rules documented in `bench/README.md`), so correct non-skill alarms are no
   longer scored as false positives.

Remaining benchmark errors (left visible on purpose):
* r10: year-only dates are reported as `unspecified_duration` (approximate); labels only count missing dates.
* One degree-level miss (education.degree_level 0.9375).

Review findings still open (lower impact): certification parsing of some formats (issuer after "|" or "(",
"Name - Level - Issuer", "Expires 2025"), and gap-message wording for certification/education partial matches.

## Known issues / next milestones

2. No OCR for scanned PDFs (rejected with a clear message).
3. Organiser ground truth not provided — `bench/ground_truth/organiser/` is ready for it.
4. One synthetic job only; a second job description would test generalisation.

## Repository sync

Branches `develop` and `main` are kept identical; every push is verified against GitHub.
