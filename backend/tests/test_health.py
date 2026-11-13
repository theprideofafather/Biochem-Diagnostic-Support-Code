"""The health check (DESIGN §5, D-103): "ok" only when the database answers and sign-in is set up."""

from fastapi.testclient import TestClient

import app.main as main_module
from app import db
from app.config import Settings
from app.main import app


def _secret(monkeypatch, secret: str) -> None:
    """The health check reads the token secret; pinned here so no machine's .env decides the result."""
    monkeypatch.setattr(main_module, "get_settings", lambda: Settings(jwt_secret=secret))


def test_health_reports_ok_when_the_database_answers(monkeypatch):
    monkeypatch.setattr(db, "database_ok", lambda: True)
    _secret(monkeypatch, "s" * 40)

    response = TestClient(app).get("/api/v1/health")

    assert (response.status_code, response.json()) == (200, {"status": "ok", "database": "ok"})


def test_health_reports_503_when_the_database_is_down(monkeypatch):
    monkeypatch.setattr(db, "database_ok", lambda: False)

    response = TestClient(app).get("/api/v1/health")

    assert (response.status_code, response.json()) == (503, {"status": "error", "database": "unreachable"})


def test_health_reports_503_when_nobody_could_sign_in(monkeypatch):
    # A hosted copy deployed without JWT_SECRET (or a short one) must fail its health check, so the
    # host keeps the previous version instead of going live unable to sign anyone in (D-103).
    monkeypatch.setattr(db, "database_ok", lambda: True)
    for secret in ("", "s" * 31):
        _secret(monkeypatch, secret)
        response = TestClient(app).get("/api/v1/health")
        assert (response.status_code, response.json()) == (
            503, {"status": "error", "database": "ok", "sign_in": "not configured"})


def test_database_ok_is_false_for_an_unreachable_server(monkeypatch):
    # Port 1 on this machine has no PostgreSQL; the check must say so instead of raising.
    db.get_engine.cache_clear()
    settings = type("S", (), {"database_url": "postgresql+psycopg://x:y@127.0.0.1:1/z", "db_connect_timeout_seconds": 1})
    monkeypatch.setattr(db, "get_settings", settings)
    try:
        assert db.database_ok() is False
    finally:
        db.get_engine.cache_clear()
