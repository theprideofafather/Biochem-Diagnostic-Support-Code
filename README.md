# Intelligent Diagnostic Support System for Biochemical Laboratory Reports

Final year project, Department of Computer Science, LAUTECH.
Students: Adebiyi Emmanuel Moyinoluwa (Matric No. 2022001581) and Akinwande Kayode Olamide
(Matric No. 2022005185). Supervisor: Prof. W. O. Ismaila.

A web application that reads biochemical laboratory reports (CSV, text-based PDF and plain
text), checks every result against the reference range for the patient's sex and age, flags
abnormal and critical values, tracks each patient's results over time, and writes preliminary,
rule-based comments with their sources. It also reads respiratory and infection markers (CRP,
procalcitonin, pleural fluid ADA) and two tuberculosis tests that report a finding rather than a
number (GeneXpert MTB/RIF, sputum AFB smear), and offers an AI assistant on a patient's record that
suggests possible diagnoses for the clinician to weigh. It supports a clinician's judgement; it does
not replace it.

All data in this zip is invented. No real patient appears anywhere.

## What is in this zip

| Folder | What it holds |
|---|---|
| `backend/app/ingestion/` | Reading the files: layout detection, one parser per layout, test-name and unit normalisation, validation, the review queue |
| `backend/app/analysis/` | Reference-range flagging, change since the last result (delta), trends, comment rules, the possible-critical check |
| `backend/app/api/`, `backend/app/services/` | The REST API (FastAPI) and the database work behind it |
| `backend/app/models/`, `backend/migrations/` | The PostgreSQL tables (SQLAlchemy) and the migrations that create them (Alembic) |
| `backend/app/assistant/` | The AI assistant: what it is told about one patient (results, flags and comments, never a name or identifier), its instructions (no treatment advice), and the call to Google's Gemini service |
| `backend/seeds/` | Reference data: 24 tests (19 routine biochemistry, 3 respiratory and infection markers, 2 TB tests), 176 name variants, unit conversions, ranges and critical limits, thresholds, the TB tests' coded answers, 16 expert-reviewed comment rules and 9 rules checked against published guidance. Loaded into the database; none of it is in the code |
| `backend/tests/` | Backend tests (pytest) |
| `frontend/src/` | The screens (React, TypeScript, Tailwind CSS, Recharts) and their tests (Vitest) |
| `docs/user-guide/` | The user guide shown inside the app under **Help** |
| `scripts/` | Create a user, load the reference data, load a file, generate the invented test reports, and list the AI models a key can use |
| `test-reports/` | The invented reports used in the demonstration. See **`TEST_REPORTS.md`** |
| `Dockerfile`, `docker-compose.yml`, `.env.example` | Running the database locally, and building the hosted copy |

## Test results

| Suite | Result |
|---|---|
| Backend, pytest (24 November 2026) | **919 passed**, 0 failed |
| Frontend, Vitest (14 November 2026) | **105 passed**, 0 failed |
| Frontend production build (24 November 2026) | Succeeds |

Since the Vitest run, the only frontend change is one comment in `LoginPage.tsx`.

These were run on this zip's own contents. The tests of the evaluation scripts are not included
here (they need the evaluation data, which is not core code). Two tests read a small invented file
from `backend/tests/fixtures/` (`tb_report.csv`, `respiratory_report.csv`); those are test inputs,
not the demonstration reports in `test-reports/`.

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

### The AI assistant (optional)

Everything else works without it. To switch it on, get a free key from Google AI Studio
(aistudio.google.com, "Get API key"), put it in `.env` as `GEMINI_API_KEY=...`, then run

```bash
backend/.venv/Scripts/python scripts/check_gemini.py      # lists the models your key can use
```

and set `GEMINI_MODEL=` to one of them in `.env`. Restart the API. Use your own key and never share
or commit it. The free tier allows about 20 questions a day, shared by everyone using that key, and
resets at 09:00 Lagos time (winter), so save questions for the demonstration.

## Running the tests

```bash
cd backend && .venv/Scripts/python -m pytest -q     # needs the database running and TEST_DATABASE_URL in .env
cd frontend && npm test
```

More detail: `backend/README.md` and `frontend/README.md`.
