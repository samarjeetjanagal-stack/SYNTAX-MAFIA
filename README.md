# ASCEND — Multi-Agent Candidate Intelligence

AI-powered resume screening and candidate evaluation built as a **genuine
multi-agent system**: eight specialised agents, a central DAG orchestrator,
typed data contracts between agents, parallel execution, output validation,
a QA agent that can send work back for correction, and evidence-linked,
explainable rankings that update instantly when requirements or weights change.

> Decision support only. Rankings are recommendations for a human recruiter;
> no protected characteristics are extracted or used.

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
