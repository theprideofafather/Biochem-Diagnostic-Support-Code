"""Settings read from environment variables, or from the gitignored .env file in the repo root.
No secret is ever written in code (AGENTS.md)."""

from functools import lru_cache
from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=REPO_ROOT / ".env", extra="ignore")

    database_url: str = ""
    test_database_url: str = ""  # a separate database the tests may empty at will
    # Without a limit, a connection to a stopped server can hang for minutes on Windows.
    db_connect_timeout_seconds: int = 5
    max_upload_bytes: int = 5 * 1024 * 1024  # FR-ING-1; a CSV of many reports stays well below this
    upload_dir: Path = REPO_ROOT / "data" / "uploads"  # gitignored, outside the web root
    # Lab reports print local wall-clock times. Nigeria is on WAT (UTC+1) all year (D-040).
    lab_timezone: str = "Africa/Lagos"
    # Signs login tokens. Read from .env only; with no secret set, nobody can log in (D-055).
    jwt_secret: str = ""
    jwt_lifetime_minutes: int = 60  # short-lived (FR-SEC-2); then the user signs in again
    # After this many failed sign-ins for one email within the window, that email is refused until
    # the oldest of them is older than the window (D-083). No one has to unlock it.
    login_max_failures: int = 5
    login_window_minutes: int = 15
    # The built screens (frontend/dist). When set, the API serves them from its own address, so a
    # hosted copy is one service with no cross-site settings (D-101). Unset in development, where
    # Vite serves them.
    frontend_dist: Path | None = None
    # The AI assistant (D-144). The key comes from Google AI Studio and is read from .env only; with
    # no key or no model set, the assistant says it is not set up and nothing is sent anywhere.
    # The model is a setting, not code, because Google renames its models: list the ones your key
    # can use with scripts/check_gemini.py.
    gemini_api_key: str = ""
    gemini_model: str = ""
    gemini_timeout_seconds: int = 90

    @field_validator("database_url", "test_database_url")
    @classmethod
    def _psycopg_driver(cls, url: str) -> str:
        """A host such as Neon gives a plain postgresql:// address; SQLAlchemy would then look for
        psycopg2. The address is used as given otherwise, query (sslmode=require) included."""
        for plain in ("postgresql://", "postgres://"):
            if url.startswith(plain):
                return "postgresql+psycopg://" + url[len(plain):]
        return url


@lru_cache
def get_settings() -> Settings:
    return Settings()
