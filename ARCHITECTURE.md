# Architecture — Project ASCEND

Multi-agent resume screening and candidate evaluation. One job description,
10–20 resumes, eight specialised agents coordinated by a central orchestrator,
every conclusion traceable to a line of a source document.

## 1. Design principles

1. **Evidence before conclusions.** Every extracted fact, skill match, gap and
   report claim carries `Evidence` (document id + line span + exact text).
   A skill with no evidence gets no credit (enforced by a schema validator).
2. **Deterministic core, LLM as a verified assistant.** Extraction, matching,
   scoring and ranking run on deterministic, testable code. When an LLM is
   available (Anthropic or a local Ollama model), it *proposes* additional
   items; each proposal is accepted only if it can be located in the source
   text. Rejected proposals are recorded (`ExtractionReport.llm_rejected_items`).
3. **Contracts between agents.** Agents never call each other. They receive
   validated pydantic objects from the orchestrator and return validated
   objects (`backend/app/schemas`). Unknown fields are rejected.
4. **Explainable arithmetic.** The final score is a weighted sum of five
   criterion scores in [0,1] times an explicit mandatory-requirement factor.
   Every number in a report is recomputed and checked by the QA agent.
5. **Uncertainty is explicit.** Missing evidence is never treated as proof of
   incompetence: gaps are labelled `absent`, `not_extracted` or `ambiguous`.

## 2. Repository layout

```
backend/
  app/
    schemas/        data contracts (common, resume, job, evaluation, agents)
    engine/         pure evaluation logic, no I/O (parsing, sections, extract,
                    taxonomy, dates, text, job_analysis, matching, experience,
                    gaps, scoring, reporting)
    agents/         the eight agents (thin wrappers around engine/)
    orchestrator/   engine.py (DAG executor) + workflow.py (the evaluation DAG)
    llm/            provider abstraction (none / ollama / anthropic)
    security/       upload validation, prompt-injection detection
    db/             SQLite persistence (versions, runs, events, outputs)
    api/            FastAPI routes
  tests/
bench/              datasets (synthetic, labelled), metrics, benchmark runner
frontend/           React + TypeScript + Vite + Tailwind + framer-motion
```

## 3. The agents

| # | Agent (module) | Input | Output | Parallelism |
|---|---|---|---|---|
| A | `resume_intelligence` (`agents/resume_intel.py`) | `StoredUpload` | `ResumeAnalysis` (document + `CandidateProfile`) | one task per resume, all concurrent |
| B | `job_intelligence` (`agents/job_intel.py`) | `JobInput` | `JobProfile` | concurrent with all A tasks |
| H1 | `quality_assurance` (stage=extraction) | `ResumeAnalysis` | `QAReport` | per resume, right after its A task; may request one corrective re-run of A |
| C | `skill_matching` (`agents/skill_match.py`) | `ResumeAnalysis`, `JobProfile`, `ScoringConfig` | `SkillMatchResult` | per candidate, as soon as H1(c) and B finish |
| D | `experience_qualification` (`agents/experience.py`) | `ResumeAnalysis`, `JobProfile` | `ExperienceAssessment` | per candidate, concurrent with C |
| E | `gap_detection` (`agents/gap_detection.py`) | `ResumeAnalysis`, `JobProfile`, `SkillMatchResult`, `ExperienceAssessment`, `QAReport` | `GapReport` | per candidate after C(c), D(c) |
| F | `candidate_ranking` (`agents/ranking.py`) | `JobProfile`, `ScoringConfig`, `list[CandidateBundle]`, previous `Ranking` | `Ranking` | once; soft-depends on every E(c) |
| G | `evaluation_report` (`agents/report.py`) | `JobProfile`, `Ranking`, `CandidateBundle` | `CandidateReport` | per candidate after F, concurrent |
| H2 | `quality_assurance` (stage=final) | `Ranking`, `list[CandidateReport]`, `list[CandidateBundle]`, `ScoringConfig` | `QAReport` | once, after all G |

### Execution DAG (full run, N resumes)

```
A(1..N) ─► H1(1..N) ─┐
                     ├─► C(c) ─┐
B ───────────────────┤         ├─► E(c) ─► F ─► G(1..N) ─► H2
                     └─► D(c) ─┘
```

* Hard dependency failure skips the dependent task; F *soft*-depends on the
  candidates, so one unreadable resume does not block the ranking.
* A tasks are cached by `sha256(document) + extractor version + LLM model`.
  C/D/E are cached by `(candidate, job version, matching parameters)`.

### Dynamic re-ranking

| What changed | Run kind | Re-executed | Reused |
|---|---|---|---|
| weights / mandatory policy | `rescore` | F, G, H2 | A, B, C, D, E |
| skill credit parameters | `rescore` | C, E, F, G, H2 | A, B, D |
| requirements edited by the user | `requirements_changed` | B (keeps user list), C, D, E, F, G, H2 | A |
| description text / new resumes | `full` | everything not cached | cached A |

Every ranking records its `job_version` and `config_version`; all candidates
in one ranking share the same pair. Rankings are versioned and comparable.

## 4. Data contracts (summary)

See `backend/app/schemas/*.py` — they are the source of truth.

* `Evidence{source, doc_id, section, line_start, line_end, text}` — line
  indices refer to `SourceDocument.lines`.
* `CandidateProfile` — contact, sections, education, experience (with
  `duration_months`, `None` when dates are missing), projects, certifications,
  skills (`SkillMention` with `contexts`: `skills_section` = claimed,
  `experience`/`project` = demonstrated), `total_experience_months`
  (overlaps merged), `ExtractionReport` (method, confidences, warnings).
* `JobProfile.requirements: Requirement[]` — `skill` (with canonical
  `skill_id` and `alternatives`), `experience` (`min_years`), `education`
  (`degree_level`, `fields_of_study`), `certification`; each `mandatory`
  or `preferred`.
* `SkillMatch` — `match_type ∈ {exact, synonym, related, transferable,
  missing}`, `evidence_strength ∈ {demonstrated, claimed, none}`,
  `similarity`, `score`, evidence, rationale.
* `ExperienceAssessment` — role relevance, relevant months, requirement
  checks for experience / education / certification, criterion scores.
* `Gap{category, status ∈ {absent, not_extracted, ambiguous}, severity}`.
* `ScoringConfig` — weights (validated, normalised), mandatory policy
  (`penalize` | `gate` | `none`), credit factors.
* `CandidateEvaluation` / `Ranking` / `CandidateReport` / `QAReport`.

## 5. Scoring model

```
criterion scores (each in [0,1]):
  required_skills  = mean credit over MANDATORY skill requirements
  preferred_skills = mean credit over PREFERRED skill requirements
  experience       = from D: years vs min_years (capped) x relevance of roles
  education        = from D: degree level / field vs requirement
  projects_certs   = from D: relevant projects + required/preferred certifications

skill credit = 1.0 exact|synonym, related_skill_credit, transferable_skill_credit, 0 missing;
               multiplied by claimed_skill_credit when only listed (not demonstrated)

weighted_sum  = Σ normalised_weight[c] * score[c]
penalty       = penalize: 1 - mandatory_penalty * (missing mandatory / total mandatory)
                gate:     1 (ordering puts complete candidates first)
                none:     1
final_score   = round(100 * weighted_sum * penalty, 2)
```

A criterion with no requirements in the job is scored `1.0` only if the
weight is non-zero *and* there is nothing to check; its explanation says so.

Tie-break: equal final scores (to 0.01) are ordered by mandatory coverage,
then `required_skills`, then `experience`, then candidate name — always
deterministic, recorded in `CandidateEvaluation.tie_break`.

## 6. Security

* Upload allow-list by *content sniffing* (PDF magic bytes, DOCX zip with
  `word/document.xml`, UTF-8 text), size and page limits, encrypted PDFs
  rejected, filenames never used as paths.
* Resume and job text are untrusted: LLM prompts wrap them in `<document>`
  tags with a guard system prompt; outputs are schema-constrained and every
  item is verified against the source. Injection phrases ("ignore previous
  instructions", "rank me first") are detected and surfaced as QA findings;
  they cannot change scores because scoring is code, not a prompt.
* No protected characteristics are extracted or used (no age, gender,
  photo, marital status, nationality, religion); the extractor drops date of
  birth / gender lines and QA checks for them.
* Optional bearer token (`API_TOKEN`) for mutating endpoints; CORS allow-list.

## 7. Persistence

SQLite (`backend/var/ascend.sqlite3`): jobs, job_versions, scoring_configs,
documents, task_cache, runs, run_events, agent_messages, outputs,
rankings, reports. Each ranking stores the job version + config version and
the full evaluation JSON, so any past ranking can be reproduced and compared.
