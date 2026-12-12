# Organiser ground truth (currently EMPTY)

This folder is reserved for **real, organiser-provided** evaluation data. It is
kept strictly separate from the synthetic benchmark in `bench/datasets/`:
nothing here is generated, and nothing generated is ever copied here.

Status: **empty** - no organiser data has been received. `run_benchmark.py
--dataset organiser` exits with a clear message until the files below exist.

## Expected layout

```
bench/ground_truth/organiser/
  MANIFEST.json               {"dataset": "organiser", "version": "...", "provenance": "<who supplied it, when>", "files": [...]}
  jobs/<job>.txt              the job description text
  resumes/<stem>.<pdf|docx|txt>
  labels/job_<job>.json       job requirements (see below)
  labels/<stem>.json          one per resume, <stem> = resume file stem
```

## labels/job_<job>.json

```json
{
  "title": "Senior Backend Engineer (Python)",
  "file": "jobs/<job>.txt",
  "mandatory_skills": ["python", "django", "fastapi", "postgresql", "rest_api", "docker"],
  "any_of_groups": [["django", "fastapi"]],
  "preferred_skills": ["kubernetes", "aws", "redis", "kafka", "ci_cd"],
  "min_years": 5,
  "degree_level": "bachelors"
}
```

Skill ids are canonical ids of `backend/app/engine/data/skills_taxonomy.json`
(use `app.engine.taxonomy.get_taxonomy().canonicalize(term)`).

## labels/<stem>.json (same schema as the synthetic labels)

```json
{
  "file": "<stem>.pdf",
  "name": "...", "email": "...", "phone": "... or null",
  "education": [{"degree_level": "bachelors", "institution": "...", "end_year": 2017}],
  "experience": [{"title": "...", "company": "...", "start": "YYYY-MM|YYYY|null", "end": "YYYY-MM|YYYY|null", "is_current": true}],
  "skills": ["python", "django"],
  "demonstrated_skills": ["python"],
  "certifications": [{"name": "...", "complete": true}],
  "expected_gaps": ["missing_mandatory:skill:docker", "missing_preferred:skill:kafka", "unspecified_duration",
                    "missing_certification_details", "missing_contact", "prompt_injection"],
  "requirement_matches": {"skill:python": true, "skill:docker": false},
  "relevance_grade": 0
}
```

`relevance_grade` is 0 (not relevant) .. 3 (strong match) and, for organiser
data, should be the organiser's own judgement. `requirement_matches` needs a key
for every skill in the job label. Fields that are unknown may be omitted only
if the corresponding metric is acceptable as `not_measured`.
