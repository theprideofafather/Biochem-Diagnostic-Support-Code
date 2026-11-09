# Intelligent Diagnostic Support System for Biochemical Laboratory Reports

Final year project, Department of Computer Science, LAUTECH.
Student: Emmanuel. Supervisor: Prof. W. O. Ismaila.

A web application that reads biochemical laboratory reports (CSV, text-based PDF and plain
text), checks every result against the reference range for the patient's sex and age, flags
abnormal and critical values, tracks each patient's results over time, and writes preliminary,
rule-based comments with their sources. It supports a clinician's judgement; it does not replace it.

All data in this zip is invented. No real patient appears anywhere.

## What is in this zip

| Folder | What it holds |
|---|---|
| `backend/app/ingestion/` | Reading the files: layout detection, one parser per layout, test-name and unit normalisation, validation, the review queue |
| `backend/app/analysis/` | Reference-range flagging, change since the last result (delta), trends, comment rules, the possible-critical check |
| `backend/app/api/`, `backend/app/services/` | The REST API (FastAPI) and the database work behind it |
| `backend/app/models/`, `backend/migrations/` | The PostgreSQL tables (SQLAlchemy) and the migrations that create them (Alembic) |
| `backend/seeds/` | Reference data: 19 tests, 145 name variants, unit conversions, ranges and critical limits, thresholds, 16 comment rules. Loaded into the database; none of it is in the code |
| `backend/tests/` | Backend tests (pytest) |
| `frontend/src/` | The screens (React, TypeScript, Tailwind CSS, Recharts) and their tests (Vitest) |
| `docs/user-guide/` | The user guide shown inside the app under **Help** |
| `scripts/` | Create a user, load the reference data, load a file, and generate the invented test reports |
| `test-reports/` | The invented reports used in the demonstration. See **`TEST_REPORTS.md`** |
| `Dockerfile`, `docker-compose.yml`, `.env.example` | Running the database locally, and building the hosted copy |

## Test results (9 November 2026)

| Suite | Result |
|---|---|
| Backend, pytest | **825 passed**, 0 failed |
| Frontend, Vitest | **92 passed**, 0 failed |
| Frontend production build | Succeeds |

These were run on this zip's own contents. The tests of the evaluation scripts are not included
here (they need the evaluation data, which is not core code).

## Running it on a laptop

Needs Python 3.14, Node.js 24 and Docker Desktop. Commands are for Git Bash on Windows.

```bash
cp .env.example .env              # then choose your own passwords and a long JWT_SECRET
docker compose up -d db           # PostgreSQL

cd backend
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements-dev.txt
.venv/Scripts/alembic upgrade head          # create the tables
cd ..
backend/.venv/Scripts/python scripts/create_user.py admin@example.org "Admin" admin
backend/.venv/Scripts/python scripts/create_user.py lab@example.org "Lab Scientist" lab_scientist
backend/.venv/Scripts/python scripts/create_user.py doctor@example.org "Clinician" clinician
backend/.venv/Scripts/python scripts/seed_db.py --as admin@example.org     # reference data

cd backend && .venv/Scripts/python -m uvicorn app.main:app      # the API on port 8000
cd frontend && npm install && npm run dev                       # the screens on port 5173 (second terminal)
```

Open http://localhost:5173 and sign in.

## Running the tests

```bash
cd backend && .venv/Scripts/python -m pytest -q     # needs the database running and TEST_DATABASE_URL in .env
cd frontend && npm test
```

More detail: `backend/README.md` and `frontend/README.md`.
