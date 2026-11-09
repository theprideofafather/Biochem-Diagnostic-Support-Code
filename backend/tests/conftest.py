"""Shared test setup: the reference data read from the seed files, and the test database (created
and migrated on first use) with a session whose changes are rolled back after every test. The
database tests are skipped when TEST_DATABASE_URL is not set or PostgreSQL is not running."""

from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, make_url, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.ingestion.reference_data import ReferenceData, load_reference_data
from app.models import Role, User
from app.services.reference import seed_reference_data
from app.services.users import create_user, find_user

BACKEND_DIR = Path(__file__).resolve().parents[1]
SEEDS_DIR = BACKEND_DIR / "seeds"
FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"
SEED_USER = "seed@example.org"
TIMEOUT = {"connect_timeout": 5}  # a stopped server would otherwise stall the run before skipping


@pytest.fixture(scope="session")
def ref() -> ReferenceData:
    return load_reference_data(SEEDS_DIR)


def _ensure_database(url: str) -> None:
    """Create the test database on first use; the server's own "postgres" database is used to do it."""
    target = make_url(url)
    admin = create_engine(target.set(database="postgres"), isolation_level="AUTOCOMMIT", connect_args=TIMEOUT)
    with admin.connect() as connection:
        exists = connection.execute(text("SELECT 1 FROM pg_database WHERE datname = :name"),
                                    {"name": target.database}).scalar()
        if not exists:
            connection.execute(text(f'CREATE DATABASE "{target.database}"'))
    admin.dispose()


@pytest.fixture(scope="session")
def db_engine():
    """An empty test database, migrated to the latest version once per test run. Skipped, with the
    reason shown, when no test database is configured or PostgreSQL isn't running."""
    url = get_settings().test_database_url
    if not url:
        pytest.skip("TEST_DATABASE_URL is not set (see .env.example)")
    try:
        _ensure_database(url)
    except OperationalError:
        pytest.skip("PostgreSQL is not reachable; start it with: docker compose up -d db")
    engine = create_engine(url, connect_args=TIMEOUT)
    with engine.begin() as connection:
        connection.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public"))
    config = Config(BACKEND_DIR / "alembic.ini")
    config.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    config.attributes["configure_logger"] = False
    command.upgrade(config, "head")
    # The reference data every upload test needs, committed once; each test then rolls back.
    with Session(engine) as session, session.begin():
        user = create_user(session, SEED_USER, "Seed Loader", Role.ADMIN, "a long seeding password")
        seed_reference_data(session, SEEDS_DIR, user)
    yield engine
    engine.dispose()


@pytest.fixture
def db(db_engine):
    """A session whose work is rolled back after the test, so tests don't see each other's rows.
    A commit inside the code under test only ends a savepoint."""
    connection = db_engine.connect()
    transaction = connection.begin()
    session = Session(bind=connection, join_transaction_mode="create_savepoint", expire_on_commit=False)
    yield session
    session.close()
    transaction.rollback()
    connection.close()


@pytest.fixture
def seed_user(db) -> User:
    """The admin who loaded the test database's reference data."""
    return find_user(db, SEED_USER)
