# API documentation

Base URL: `http://localhost:8000/api`. JSON everywhere unless noted. Response
bodies use the pydantic contracts in `backend/app/schemas` (field names are
identical). When `API_TOKEN` is set, every non-GET request needs
`Authorization: Bearer <token>`.

Errors: `{"detail": "<message>"}` with HTTP 400 (validation), 401 (token),
404 (unknown id), 409 (a run is already active for the job), 413 (file too
large), 415 (unsupported file type), 422 (schema validation; FastAPI format).

## System

| Method | Path | Response |
|---|---|---|
| GET | `/health` | `{status: "ok", version, llm: {provider, model, available, stats}, reference_date}` |
| GET | `/agents` | `[{name, title, description, output, uses_llm}]` — the eight agents |
| GET | `/taxonomy` | `{version, skills: [{id, name, category}]}` |

## Jobs

| Method | Path | Body | Response |
|---|---|---|---|
| GET | `/jobs` | – | `JobSummary[]` |
| POST | `/jobs` | `{title, description}` | `JobDetail` |
| GET | `/jobs/{job_id}` | – | `JobDetail` |
| PUT | `/jobs/{job_id}/description` | `{title?, description}` | `JobDetail` (new job version, requirements re-extracted on the next run) |
| PUT | `/jobs/{job_id}/requirements` | `{requirements: Requirement[]}` | `JobDetail` (new job version, user requirements authoritative) |
| PUT | `/jobs/{job_id}/config` | `ScoringConfig` without `version` | `JobDetail` (new config version) |
| DELETE | `/jobs/{job_id}` | – | `{deleted: true}` |

```ts
JobSummary = { job_id, title, created_at, job_version, config_version,
               candidate_count, latest_run: RunSummary | null }
JobDetail  = JobSummary & {
  description: string,
  profile: JobProfile | null,          // latest analysed requirements (null before first run)
  pending_requirements: Requirement[] | null, // user-edited, not yet evaluated
  config: ScoringConfig,
  candidates: CandidateSummary[],
  ranking: Ranking | null,             // latest ranking
  stale: boolean                       // true when job/config/resumes changed since the latest ranking
}
CandidateSummary = { candidate_id, document_id, file_name, size_bytes, uploaded_at,
                     name: string | null, status: "uploaded" | "extracted" | "failed" }
```

## Resumes

| Method | Path | Body | Response |
|---|---|---|---|
| POST | `/jobs/{job_id}/resumes` | multipart, field `files` (repeatable) | `{accepted: CandidateSummary[], rejected: [{file_name, reason}]}` |
| DELETE | `/jobs/{job_id}/candidates/{candidate_id}` | – | `{deleted: true}` |
| GET | `/jobs/{job_id}/candidates/{candidate_id}` | – | `CandidateDetail` |
| GET | `/jobs/{job_id}/candidates/{candidate_id}/report.md` | – | `text/markdown` |
| GET | `/jobs/{job_id}/candidates/{candidate_id}/report.pdf` | – | `application/pdf` |
| GET | `/jobs/{job_id}/candidates/{candidate_id}/report.json` | – | `CandidateReport` |

Accepted types: PDF, DOCX, TXT/MD (content-sniffed). Limits: `MAX_UPLOAD_MB`
(10), `MAX_FILES_PER_BATCH` (25), `MAX_PDF_PAGES` (20).

```ts
CandidateDetail = {
  summary: CandidateSummary,
  document: SourceDocument | null,     // lines = the evidence coordinate system
  profile: CandidateProfile | null,
  skills: SkillMatchResult | null,
  experience: ExperienceAssessment | null,
  gaps: GapReport | null,
  extraction_qa: QAReport | null,
  evaluation: CandidateEvaluation | null,   // from the latest ranking
  report: CandidateReport | null,
  ranking_id: string | null
}
```

## Runs (agent execution)

| Method | Path | Body | Response |
|---|---|---|---|
| POST | `/jobs/{job_id}/runs` | `{kind?: "auto" \| "full" \| "rescore" \| "requirements_changed"}` | `RunSummary` (202, runs in background) |
| GET | `/runs/{run_id}` | – | `RunSummary` (live task statuses) |
| GET | `/runs/{run_id}/events?after=<seq>` | – | `RunEvent[]` |
| GET | `/runs/{run_id}/stream` | – | `text/event-stream`; each `data:` is a `RunEvent`; ends after `run_finished` |
| GET | `/runs/{run_id}/messages` | – | `AgentMessage[]` |
| GET | `/runs/{run_id}/tasks/{task_id}/output` | – | the task's output JSON (for inspection) |

`kind: "auto"` picks the cheapest correct run: `rescore` when only the scoring
config changed, `requirements_changed` when only requirements changed, else
`full`. Cached tasks appear with status `cached`.

## Rankings

| Method | Path | Response |
|---|---|---|
| GET | `/jobs/{job_id}/rankings` | `[{ranking_id, run_id, job_version, config_version, created_at, entries: RankingEntry[]}]` newest first |
| GET | `/jobs/{job_id}/rankings/{ranking_id}` | `Ranking` |
| GET | `/jobs/{job_id}/rankings/compare?a=<id>&b=<id>` | `{a, b, rows: [{candidate_id, name, rank_a, rank_b, score_a, score_b, rank_delta, score_delta}], config_diff, job_diff}` |

## Benchmarks and demo

| Method | Path | Response |
|---|---|---|
| GET | `/benchmarks/latest` | latest `bench/results/latest.json` or `{available: false}` |
| GET | `/benchmarks/history` | `[{run_at, dataset, summary}]` |
| POST | `/demo/load` | creates a demo job + uploads the synthetic demo resumes; `JobDetail` (`title` starts with "[DEMO]") |
