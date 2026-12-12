# Changelog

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
- Gap detection F1 0.690 → 0.990; extraction field accuracy 0.931 → 0.949; NDCG@10 0.941 → 0.970;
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
