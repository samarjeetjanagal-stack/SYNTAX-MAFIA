# ASCEND — Multi-Agent Candidate Intelligence

[![CI](https://github.com/samarjeetjanagal-stack/SYNTAX-MAFIA/actions/workflows/ci.yml/badge.svg)](https://github.com/samarjeetjanagal-stack/SYNTAX-MAFIA/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-backend-009688?logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React-TypeScript-61DAFB?logo=react&logoColor=black)
![Tests](https://img.shields.io/badge/tests-141%20passing-brightgreen)

**Screening 200 resumes fairly and quickly is hard. ASCEND runs eight specialised AI agents that read every
resume, match it to the job, rank the candidates and write an evaluation report, with every claim linked to the
exact line of the resume it came from.**

Built for the VertechX 14.0 AI Agent Arena hackathon by team SYNTAX-MAFIA.

![ASCEND dashboard](docs/screenshots/dashboard.png)

| Agents at work | Evidence behind every score | Change the job, re-rank in seconds |
|---|---|---|
| ![Agent execution](docs/screenshots/agents.png) | ![Candidate detail](docs/screenshots/candidate.png) | ![Rank movement](docs/screenshots/rerank.png) |

A 34-second silent walkthrough is in [`docs/screenshots/demo-walkthrough.mp4`](docs/screenshots/demo-walkthrough.mp4).

### Results (measured on a 16-resume labelled synthetic set, not organiser data)

| What | Result |
|---|---|
| Information extraction (field accuracy) | **0.995** |
| Skill matching (exact match, precision / recall) | **1.00 / 1.00** |
| Ranking quality (NDCG@10) | **0.970** |
| Missing-information detection (F1) | **0.995** |
| Reports passing the final QA check | **100 %** |
| Automated tests (CI on every push) | **141** |

### Why it is built this way

- **Multi-agent, not one big prompt:** eight agents with typed contracts between them run as a DAG with retries,
  timeouts and caching; a QA agent sends faulty output back for correction.
- **Evidence-first:** every skill, year of experience and gap cites the resume line it came from, so nothing is invented.
- **Works without an LLM:** runs fully offline and gives the same result every time; a local or cloud LLM is optional and
  its output is verified before use.
- **Fair by design:** no protected characteristics are extracted or used, and instructions hidden inside resumes are
  treated as untrusted text.
- **Re-ranking is cheap:** changing the requirements or weights creates a new version and reuses cached agent outputs.

> Decision support only. Rankings are recommendations for a human recruiter.

## Problem statement compliance (VertechX 14.0 · AI Agent Arena)

| Problem statement item | Where it is met | How to check |
|---|---|---|
| Multi-agent system screening resumes against a job description | 8 agents + DAG orchestrator (`backend/app/agents`, `backend/app/orchestrator`) | Agent execution page, or `run.json` from the CLI |
| Extract structured information | Resume Intelligence agent: contact, education, roles + dates, skills, certifications, each linked to its source line | `out/candidates/<resume>.json` |
| Match skills to job requirements | Job Requirement + Contextual Skill Matching agents (exact / synonym / related / transferable, evidence line per match) | `out/skill_matches.csv` |
| **Ranking Agent** – generate candidate rankings | `candidate_ranking` agent: weighted, explainable score, mandatory-requirement policy, deterministic tie-break | `out/ranking.csv`, Rankings page |
| **Report Agent** – generate evaluation reports | `evaluation_report` agent: one evidence-cited report per candidate (MD / PDF / JSON), verified by the QA agent | `out/reports/`, Reports page |
| 10–20 sample resumes | 16 resumes (PDF, DOCX, TXT) in `bench/datasets/synthetic_v1/resumes` | Load demo dataset |
| One job description | `examples/job_description.txt` (= the demo job) | Job workspace |
| Candidates with missing information | r09 (no dates), r10 (year-only dates), r11 (no phone, incomplete certification), r14 (no section headings), r15 (unclear degree) | `out/missing_information.csv`, Gaps panel on each candidate |
| Candidates with irrelevant experience | r12 head chef, r13 maths teacher (ranked last; experience counted as 0 relevant years) | Rankings page |
| Change job requirements and re-rank | Editing requirements, the description or the weights creates a new version; the run reuses cached agent outputs and shows rank movement | `--rerank-with examples/job_changed_requirements.txt` → `out/rerank/rank_changes.csv`; Dynamic evaluation page |

| Judging criterion | Our output | Self-measured on the synthetic set (not organiser ground truth) |
|---|---|---|
| 1. Information extraction accuracy | `candidates/*.json` | field accuracy 0.995, skill F1 0.996 |
| 2. Skill matching precision / recall | `skill_matches.csv` | exact-match P/R/F1 1.00 / 1.00 / 1.00 |
| 3. Ranking accuracy vs reference ranking | `ranking.csv` | NDCG@10 0.970, Spearman 0.881, pairwise 0.944 |
| 4. Missing information detection | `missing_information.csv` + gap reports | gap detection F1 0.995 |
| 5. Correctness of final reports | `reports/` | final QA pass rate 1.00 (every claim re-checked against the data and the ranking) |

### Scoring against organiser ground truth (one command)

```bash
cd backend
python -m app.cli screen --job <job.txt> --resumes <folder of resumes> --out ../out \
    --rerank-with <changed_job.txt>        # optional: the "changing requirements" scenario
```

Writes `ranking.csv`, `candidates/*.json`, `skill_matches.csv`, `missing_information.csv`, `reports/*.md|pdf`,
`job_requirements.json`, `run.json` and (with `--rerank-with`) `rerank/` + `rank_changes.csv`. Fully deterministic by
default (`--llm none`); `--llm auto|ollama|anthropic` adds verified LLM assistance. Organiser labels can also be scored
directly: put them in `bench/ground_truth/organiser/` and run `python bench/run_benchmark.py --dataset organiser`.

## Core capabilities

| Need | How ASCEND does it |
|---|---|
| Extract candidate information | PDF / DOCX / TXT parsing, section detection, rule-based extraction of contact, experience (with durations), education, projects, certifications, skills — each value linked to the exact source lines; optional LLM assistance whose proposals are only accepted when found in the document |
| Analyse the job description | Mandatory vs preferred requirements, skills (with any-of alternatives), minimum years, degree, certifications, all with evidence lines |
| Match skills contextually | 160+ skill taxonomy: exact, synonym (k8s → Kubernetes), related (Django ~ Python), transferable (Azure ~ AWS); *demonstrated* in roles/projects vs only *claimed* in a skills list |
| Evaluate experience | Role relevance, relevant vs total months (overlaps merged), education level/field, certifications, inconsistencies |
| Detect missing information | Every gap labelled **absent**, **not extracted** or **ambiguous**, with severity and human-review flags |
| Score and rank | Configurable weights, explicit mandatory policy (penalise / gate / none), deterministic tie-breaks, per-criterion explanations |
| Reports | Per-candidate Markdown / PDF / JSON reports; every strength cites evidence; QA re-verifies the arithmetic and evidence |
| Dynamic re-ranking | Change weights or requirements → only affected agents re-run (cached results are reused and shown as such); ranking versions are stored and comparable |
| Accuracy lab | Repeatable benchmark: extraction F1, matching P/R/F1, NDCG / Spearman / Kendall, gap detection, report validation |

## The agents

| | Agent | Job |
|---|---|---|
| A | Resume Intelligence | parse + extract structured profile with evidence |
| B | Job Requirement Intelligence | structured, prioritised requirements |
| C | Contextual Skill Matching | requirement-by-requirement matching with evidence strength |
| D | Experience & Qualification | relevance, years, education, certifications |
| E | Information Gap Detection | absent vs not-extracted vs ambiguous |
| F | Candidate Ranking | weighted, explainable, versioned ranking |
| G | Evaluation Report | evidence-backed reports (MD/PDF/JSON) |
| H | Quality Assurance & Verification | validates extraction (can request a corrective re-run) and the final ranking/reports |

See [ARCHITECTURE.md](ARCHITECTURE.md) for the DAG, contracts and scoring model.

## Technology

Python 3.12 · FastAPI · pydantic v2 · asyncio · SQLite · pypdf · python-docx ·
reportlab · rapidfuzz — React 18 · TypeScript · Vite · Tailwind CSS ·
framer-motion (CSS-3D tilt / flip / carousel / parallax effects).
LLM (optional): Anthropic Claude (`claude-opus-5-5`) or any local Ollama model.

## Run in VS Code

Open the `SYNTAX-MAFIA` folder in VS Code (File > Open Folder), accept the recommended extensions, then:

1. **First time only:** `Terminal > Run Task... > Setup: install everything` (creates `backend/.venv`, installs Python
   and Node packages, builds the UI). VS Code then uses `backend/.venv` as the Python interpreter automatically.
2. **Run and Debug** (Ctrl+Shift+D), choose a configuration and press **F5**. Breakpoints work in all of them.

| Configuration | What it does |
|---|---|
| ASCEND: app (backend + UI on :8000) | builds the UI, starts the API and opens http://localhost:8000 |
| ASCEND: full stack with hot reload (:5173) | API on :8000 + Vite dev server on :5173 for UI editing |
| ASCEND: screen resumes (CLI) + rerank | runs all 8 agents on the sample resumes, re-ranks with changed requirements, writes `out/` |
| ASCEND: benchmark | scores the pipeline on the labelled dataset, writes `bench/results/latest.md` |
| ASCEND: all tests | runs every backend test (also available in the Testing panel) |

The same actions are under `Terminal > Run Task...` (Run app, Run tests, Run benchmark, Screen resumes, Build frontend).

## Quick start

```bash
# backend
cd backend
python -m venv .venv
.venv/Scripts/activate            # Windows  (source .venv/bin/activate on macOS/Linux)
pip install -r requirements.txt
uvicorn app.main:app --port 8000

# frontend (dev, proxies /api to :8000)
cd ../frontend
npm install
npm run dev                       # http://localhost:5173
```

Production-style single server: `cd frontend && npm run build`, then start the
backend — it serves `frontend/dist` at http://localhost:8000.

### Environment

| Variable | Default | Meaning |
|---|---|---|
| `LLM_PROVIDER` | `auto` | `auto` (Anthropic if a key is set, else local Ollama if running, else none), `anthropic`, `ollama`, `none` |
| `ANTHROPIC_API_KEY` | – | enables Claude (`ANTHROPIC_MODEL`, default `claude-opus-5-5`) |
| `OLLAMA_URL` / `OLLAMA_MODEL` | `http://localhost:11434` / `qwen3.5:9b` | local model |
| `LLM_ASSIST` | `weak` | `always`, `weak` (only for weak extractions), `never` |
| `API_TOKEN` | – | when set, all mutating endpoints need `Authorization: Bearer <token>` |
| `MAX_UPLOAD_MB` / `MAX_FILES_PER_BATCH` / `MAX_PDF_PAGES` | 10 / 25 / 20 | upload limits |
| `REFERENCE_DATE` | today | pin "today" (YYYY-MM-DD) for reproducible durations |

## Demo (for judges)

1. Start the backend and open the app.
2. Dashboard → **Load demo dataset** (a clearly labelled synthetic job + 16 resumes).
3. **Agent Execution Center** → *Run evaluation* — watch the real task graph execute.
4. **Rankings** → open a candidate → evidence, gaps, score explanation, report download.
5. **Job workspace** → change weights or requirements → *Run evaluation* again:
   cached agents are reused, only affected ones run; **Dynamic evaluation** compares versions.
6. **Benchmark lab** → measured accuracy on the synthetic dataset.

## Tests and benchmark

```bash
cd backend && .venv/Scripts/python -m pytest -q
.venv/Scripts/python ../bench/generate_dataset.py
.venv/Scripts/python ../bench/run_benchmark.py
```

Results: [bench/results/latest.md](bench/results/latest.md). The bundled
dataset is synthetic; see [EVALUATION_METHODOLOGY.md](EVALUATION_METHODOLOGY.md).

## Documentation

[ARCHITECTURE](ARCHITECTURE.md) · [API](API_DOCUMENTATION.md) ·
[Evaluation methodology](EVALUATION_METHODOLOGY.md) ·
[Development progress](DEVELOPMENT_PROGRESS.md) · [Changelog](CHANGELOG.md) ·
[Contributing](CONTRIBUTING.md)
