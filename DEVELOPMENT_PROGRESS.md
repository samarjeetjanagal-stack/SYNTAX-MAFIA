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
| CI workflow | not started | – |

## Tests

`cd backend && .venv/Scripts/python -m pytest -q` → **111 passed** (2026-12-12).

## Benchmark (synthetic_v1 — design-intent labels, NOT organiser ground truth)

| Metric | Value |
|---|---|
| Extraction overall field accuracy | 0.931 |
| Skill extraction F1 | 0.993 |
| JD mandatory skill F1 / preferred F1 | 1.000 / 0.909 |
| Skill matching F1 (any match) | 0.906 |
| Ranking NDCG@5 / NDCG@10 | 0.885 / 0.941 |
| Spearman / Kendall τ-b / pairwise accuracy | 0.828 / 0.715 / 0.910 |
| Gap detection micro F1 | 0.690 |
| Final QA pass rate | 1.000 |

## Known issues / next milestones

1. Gap detection precision (≈0.55–0.65): too many `missing_preferred` alarms; tune the absent/ambiguous rules.
2. Certification name extraction is weak on the synthetic set (n=4).
3. No OCR for scanned PDFs (rejected with a clear message).
4. Organiser ground truth not provided — `bench/ground_truth/organiser/` is ready for it.
5. Add a GitHub Actions workflow running pytest + frontend build.

## Repository sync

Branches `develop` and `main` are kept identical; every push is verified against GitHub.
