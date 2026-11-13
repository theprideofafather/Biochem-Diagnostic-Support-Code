# Backend

Python 3.14, FastAPI. Run these commands from the `backend/` folder (Git Bash on Windows).

## Set up once

```bash
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements-dev.txt
```

`.venv/` is gitignored. On macOS or Linux, use `.venv/bin/python` instead of `.venv/Scripts/python`.

If Windows refuses to load a SQLAlchemy file ("An Application Control policy has blocked this
file"), Smart App Control is blocking its compiled speed-ups. Reinstall it as plain Python; it
works the same, slightly slower (D-064):

```bash
DISABLE_SQLALCHEMY_CEXT=1 .venv/Scripts/python -m pip install --force-reinstall --no-deps --no-binary sqlalchemy sqlalchemy==2.1.6
```

## Start the database

PostgreSQL runs in Docker. Start Docker Desktop, then from the repo root:

```bash
cp .env.example .env        # once; then choose your own passwords in .env (it is gitignored)
docker compose up -d db
cd backend
.venv/Scripts/alembic upgrade head                                   # create or update the tables
cd ..
backend/.venv/Scripts/python scripts/create_user.py you@example.org "Your Name" admin
backend/.venv/Scripts/python scripts/seed_db.py --as you@example.org   # reference data and ranges
backend/.venv/Scripts/python scripts/load_file.py path/to/report.csv --as you@example.org
```

Use `127.0.0.1` in the database URLs, not `localhost` (D-040). The tests use their own database
(`TEST_DATABASE_URL`) and empty it on every run; never point it at the development database.

## Run the tests

```bash
.venv/Scripts/python -m pytest -q
```

The tests in `tests/db/` need PostgreSQL running; without it they are skipped with the reason shown.

## Run the API

```bash
.venv/Scripts/python -m uvicorn app.main:app --reload
```

Then open http://127.0.0.1:8000/api/v1/health or http://127.0.0.1:8000/docs. Signing in needs
`JWT_SECRET` in `.env` (see `.env.example`). In `/docs`, call `POST /auth/login`, copy the
`access_token`, and paste it under **Authorize**.

## Where things are

- `app/ingestion/detect.py`: which layout a file uses (FR-ING-5).
- `app/ingestion/parsers/`: one module per report layout. `csv_long.py` is layout L1, `csv_wide.py`
  is L2, and `csv_common.py` holds what they share.
- `app/ingestion/pipeline.py`: `ingest_csv` detects the layout, parses and normalises a file.
- `app/ingestion/normalise.py`: aliases, units, validation, quarantine (pure functions, D-004).
- `seeds/`: starting reference data, with its review status in `seeds/README.md`.
- `tests/unit/`: fast tests with no database.
- `app/models/`: the database tables; `migrations/`: Alembic migrations that create them.
- `app/services/`: database work: seeding and loading reference data, saving uploads, users, audit log,
  and what the clinical screens read (`clinical.py`).
- `app/api/`: the HTTP routes; `deps.py` holds the login and role checks, `errors.py` the error shape.
- `app/auth/tokens.py`: issuing and checking login tokens. `app/schemas/`: what each route sends back.
- `tests/api/`: the routes, against the test database, including the role matrix.
- `tests/db/`: tests against a real PostgreSQL test database, each rolled back afterwards.
