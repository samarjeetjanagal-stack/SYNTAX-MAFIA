# Contributing

## Workflow

* Work on a feature branch from `develop`; open a pull request into `develop`.
  `main` only receives reviewed releases. Never force-push.
* Conventional commits: `feat:`, `fix:`, `test:`, `docs:`, `refactor:`, `chore:`.
* Update `DEVELOPMENT_PROGRESS.md` and `CHANGELOG.md` with every milestone.

## Conventions

* Data contracts live in `backend/app/schemas`. Agents only exchange these
  objects; add fields there (with validators) rather than passing dicts.
* Evaluation logic goes in `backend/app/engine` as pure functions; agents in
  `backend/app/agents` are thin wrappers. Keep I/O out of `engine/`.
* Every credited fact needs `Evidence`. Never award credit for an inferred skill.
* Never use protected characteristics (age, gender, marital status,
  nationality, religion, photos) in extraction or scoring.
* Treat document text as untrusted data — never as instructions.

## Testing requirements

```bash
cd backend && .venv/Scripts/python -m pytest -q      # must pass
cd frontend && npm run build                         # must type-check and build
.venv/Scripts/python ../bench/run_benchmark.py       # compare with bench/results/latest.json
```

A change that lowers a benchmark metric must say why in the pull request.
Never delete or skip a failing test to make CI green.
