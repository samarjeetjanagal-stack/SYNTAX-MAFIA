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

`cd backend && .venv/Scripts/python -m pytest -q` → **116 passed** (2026-12-12).
CI (`.github/workflows/ci.yml`) runs the tests, checks the dataset regenerates identically, runs the benchmark with
a regression gate, and type-checks + builds the frontend.

## Benchmark (synthetic_v1 — design-intent labels, NOT organiser ground truth)

| Metric | Round 1 | Round 2 (now) |
|---|---|---|
| Extraction overall field accuracy | 0.931 | **0.949** |
| Certification name accuracy (n=4) | 0.25 | **1.00** |
| Skill extraction F1 | 0.993 | 0.993 |
| JD mandatory / preferred skill F1 | 1.000 / 0.909 | 1.000 / **1.000** |
| Skill matching F1 (any match) | 0.906 | 0.906 |
| Ranking NDCG@5 / NDCG@10 | 0.885 / 0.941 | 0.885 / **0.970** |
| Spearman / Kendall τ-b / pairwise accuracy | 0.828 / 0.715 / 0.910 | **0.881 / 0.784 / 0.944** |
| Gap detection micro F1 | 0.690 | **0.990** |
| Final QA pass rate | 1.000 | 1.000 |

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
* r14 (no section headings): the degree is not extracted, so a degree gap is raised (flagged for human review).

## Known issues / next milestones

1. Education and experience extraction on resumes without section headings (r14).
2. No OCR for scanned PDFs (rejected with a clear message).
3. Organiser ground truth not provided — `bench/ground_truth/organiser/` is ready for it.
4. One synthetic job only; a second job description would test generalisation.

## Repository sync

Branches `develop` and `main` are kept identical; every push is verified against GitHub.
