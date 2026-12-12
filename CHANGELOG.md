# Changelog

## 1.2.0 — 2026-12-12

### Added
- `python -m app.cli screen`: runs the full pipeline on any resume folder + job description and writes ranking,
  structured profiles, skill matches, missing-information list and reports; `--rerank-with` covers the
  "changing requirements" scenario with `rank_changes.csv`.
- Problem-statement compliance table in the README; `examples/` job description and changed-requirements job.
- Regression tests for every confirmed review finding (`tests/test_review_fixes.py`) and the CLI (`tests/test_cli.py`).

### Fixed
- Non-software "engineer"/"architect" titles (civil, sound, sales, building...) counted as software experience.
- Certification matching: role and level words must agree (Associate does not meet Professional), exam codes
  (SAA-C03, AZ-104, CKA...) recognised, "similar certification" only from its own clause and vendor, resume lines
  that merely mention a certification (or "preparing for") no longer count as holding it.
- Certification clauses in a job description no longer drop the other skills in the same clause.
- Education is found in resumes without section headings; DOCX role headers; Chef/Puppet are not Ansible.
- Benchmark Lab cards showed "not measured" for measured metrics; index.html is no longer cached stale.

### Benchmark (synthetic labels, not organiser ground truth)
- Extraction field accuracy 0.949 → 0.995; gap detection F1 0.990 → 0.995 (like-for-like from round 1: 0.798).

## 1.1.0 — 2026-12-12

### Fixed
- Certification clauses in a job description no longer create skill requirements ("cloud certification" ≠ cloud skill).
- Certification matching requires the certification's own words; a bare vendor word no longer satisfies it.
- Certification parsing keeps level suffixes ("- Associate"), separates any stated issuer, and never infers an issuer.
- Software-development job titles count as relevant experience even when bullets name no technology.
- "Or a similar certification" is honoured (same vendor / cloud family = partially met).
- Experience shortfalls and requirements met only through related skills now appear in the gap report.

### Added
- Experience, degree and certification gap labels in the synthetic dataset, derived from source records.
- Regression tests for every fix (`backend/tests/test_regressions.py`).
- GitHub Actions CI: tests, dataset reproducibility, benchmark regression gate, frontend build.

### Benchmark
- Gap detection F1 0.690 → 0.990 (mixes a label expansion; like-for-like 0.798 → 0.990); extraction field accuracy 0.931 → 0.949; NDCG@10 0.941 → 0.970;
  pairwise accuracy 0.910 → 0.944.

## 1.0.0 — 2026-12-12

### Added
- Typed data contracts for all agents (pydantic v2, unknown fields rejected, evidence required for any credit).
- Central DAG orchestrator: parallel execution, hard/soft dependencies, retries with backoff, timeouts,
  output-contract validation, content-addressed caching, QA-driven corrective re-runs, event stream and agent message log.
- Eight agents: Resume Intelligence, Job Requirement Intelligence, Contextual Skill Matching,
  Experience & Qualification, Information Gap Detection, Candidate Ranking, Evaluation Report, Quality Assurance.
- 162-skill taxonomy (synonyms, related, transferable categories, ambiguity flags).
- Optional LLM assistance (Anthropic Claude or local Ollama) with verification of every proposal against the source text.
- FastAPI backend: versioned jobs / requirements / scoring configs, secure uploads (content sniffing, size/page limits,
  zip-bomb guard), background runs with SSE stream, ranking versions and comparison, MD/PDF/JSON reports, demo loader.
- SQLite persistence of runs, events, messages, task outputs, rankings.
- React + TypeScript frontend: dashboard, job workspace, resume upload, agent execution center (live DAG + CSS-3D agent
  constellation), rankings (3D tilt podium), candidate detail (flip card, evidence viewer), reports, dynamic evaluation,
  benchmark lab.
- Synthetic labelled benchmark dataset (16 resumes, PDF/DOCX/TXT) and benchmark runner with extraction, matching,
  ranking, gap-detection and report-validation metrics.

### Fixed
- Settings now read environment variables at construction (tests could silently use a local LLM).
- Synthetic dataset used invalid 8-digit phone numbers; regenerated with the standard fictional format
  (extraction field accuracy 0.861 → 0.931, gap F1 0.634 → 0.690, ranking metrics unchanged).
