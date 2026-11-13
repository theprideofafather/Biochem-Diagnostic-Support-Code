"""The security hardening of NFR-6 (D-083): every route needs a sign-in, every answer carries the
security headers, and failed sign-ins for one email are limited."""

import re
from datetime import timedelta

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.api import headers
from app.config import get_settings
from app.main import app
from app.models import LoginFailure, Role
from app.services import login_limit

from .conftest import PASSWORD

# The only routes anyone may call without signing in (FR-SEC-3).
OPEN = {("POST", "/api/v1/auth/login"), ("GET", "/api/v1/health")}


def _routes() -> list[tuple[str, str]]:
    """Every API route, from the app's own description of itself (its OpenAPI schema)."""
    return sorted((method.upper(), path) for path, operations in app.openapi()["paths"].items()
                  for method in operations)


def test_the_open_routes_are_still_routes():
    assert OPEN <= set(_routes())


@pytest.mark.parametrize(("method", "path"), [r for r in _routes() if r not in OPEN])
def test_every_other_route_needs_a_sign_in(client, method, path):
    # Walks the app's own routes, so a route added later without a role check fails here.
    response = client.request(method, re.sub(r"\{\w+\}", "1", path))

    assert response.status_code == 401, response.text
    assert response.json()["error"]["code"] == "not_authenticated"


@pytest.mark.parametrize("path", ["/api/v1/health", "/api/v1/patients", "/api/v1/nothing-here"])
def test_every_answer_carries_the_security_headers(client, path):
    response = client.get(path)

    assert {name: response.headers.get(name) for name in
            ("Cache-Control", "X-Content-Type-Options", "X-Frame-Options", "Referrer-Policy",
             "Content-Security-Policy")} == {
        "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY",
        "Referrer-Policy": "no-referrer", "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'"}


def test_an_unexpected_error_carries_them_too(client):
    # A 500 is answered outside the headers middleware, so its handler adds them (D-083).
    def broken():
        raise RuntimeError("the settings could not be read")
    app.dependency_overrides[get_settings] = broken  # the client fixture clears it afterwards

    response = TestClient(app, raise_server_exceptions=False).post(
        "/api/v1/auth/login", json={"email": "a@example.org", "password": PASSWORD})

    assert (response.status_code, response.json()["error"]["code"]) == (500, "internal_error")
    assert (response.headers.get("Cache-Control"), response.headers.get("X-Content-Type-Options"),
            response.headers.get("Content-Security-Policy")) == ("no-store", "nosniff", headers.API_CSP)


def _sign_in(client, email: str, password: str = PASSWORD):
    return client.post("/api/v1/auth/login", json={"email": email, "password": password})


def _fail(client, email: str, times: int) -> None:
    for _ in range(times):
        assert _sign_in(client, email, "a wrong password!").status_code == 401


def _failed_earlier(db, email: str, minutes_ago: list[int]) -> None:
    db.add_all(LoginFailure(email=email, at=func.now() - timedelta(minutes=m)) for m in minutes_ago)
    db.flush()


def test_five_failed_sign_ins_refuse_the_email_even_with_the_right_password(client, users, settings):
    email = users[Role.CLINICIAN].email
    _fail(client, email, settings.login_max_failures)

    response = _sign_in(client, email)

    assert response.status_code == 429
    assert response.json()["error"] == {"code": "too_many_attempts",
                                         "message": "Too many failed sign-ins for this email. Try again in 15 minutes."}
    assert response.headers["Retry-After"] == str(15 * 60)


def test_an_email_with_no_account_is_refused_the_same_way(client, users, settings):
    # Otherwise the limit would tell which emails have accounts.
    _fail(client, "nobody@example.org", settings.login_max_failures)

    response = _sign_in(client, "nobody@example.org")

    assert (response.status_code, response.json()["error"]["code"]) == (429, "too_many_attempts")


def test_the_limit_is_per_email_and_ignores_case_and_spaces(client, users, settings):
    _fail(client, " Clinician@Example.org", settings.login_max_failures)

    assert _sign_in(client, "clinician@example.org").status_code == 429
    assert _sign_in(client, users[Role.LAB_SCIENTIST].email).status_code == 200


def test_four_failures_still_allow_a_sign_in_which_clears_them(client, users, settings):
    email = users[Role.CLINICIAN].email
    _fail(client, email, settings.login_max_failures - 1)
    assert _sign_in(client, email).status_code == 200

    _fail(client, email, settings.login_max_failures - 1)  # would be nine, if not cleared

    assert _sign_in(client, email).status_code == 200


def test_the_wait_ends_when_the_oldest_counted_failure_leaves_the_window(client, db, users):
    email = users[Role.CLINICIAN].email
    _failed_earlier(db, email, [10, 9, 3, 2, 1])

    response = _sign_in(client, email)

    assert response.status_code == 429
    assert response.headers["Retry-After"] == str(5 * 60)  # 15 minutes after the one 10 minutes ago
    assert response.json()["error"]["message"].endswith("Try again in 5 minutes.")


def test_failures_older_than_the_window_do_not_count_and_are_forgotten(client, db, users):
    email = users[Role.CLINICIAN].email
    _failed_earlier(db, email, [16, 16, 16, 16, 16])
    _failed_earlier(db, "someone@example.org", [20])

    assert _sign_in(client, email).status_code == 200
    _fail(client, "another@example.org", 1)

    assert db.scalars(select(LoginFailure.email)).all() == ["another@example.org"]


def test_a_refused_sign_in_does_not_extend_the_wait(client, db, users):
    # Only failed passwords count. Trying again while refused tests no password and adds nothing,
    # so the user is not kept out longer by their own retries.
    email = users[Role.CLINICIAN].email
    _failed_earlier(db, email, [14, 13, 12, 11, 10])
    for _ in range(3):
        assert _sign_in(client, email).status_code == 429

    assert db.scalar(select(func.count()).select_from(LoginFailure).where(LoginFailure.email == email)) == 5


def test_a_new_password_from_an_admin_lifts_the_limit(client, users, settings, login):
    clinician = users[Role.CLINICIAN]
    _fail(client, clinician.email, settings.login_max_failures)
    assert _sign_in(client, clinician.email).status_code == 429

    changed = client.patch(f"/api/v1/users/{clinician.id}", headers=login(Role.ADMIN),
                           json={"password": "a brand new password"})

    assert changed.status_code == 200, changed.text
    assert _sign_in(client, clinician.email, "a brand new password").status_code == 200


def test_a_sign_in_waits_while_another_for_the_same_email_is_running(client, db, db_engine, users):
    # Another request for this email holds its turn (D-083), so this one must wait before reading
    # the count; here it gives up after a short lock timeout instead of waiting.
    email = users[Role.CLINICIAN].email
    db.execute(text("SET LOCAL lock_timeout = '200ms'"))
    with Session(db_engine) as other:
        login_limit.take_turn(other, email)

        with pytest.raises(OperationalError, match="lock timeout"):
            _sign_in(client, email)


def test_no_route_is_hidden_from_the_route_walk():
    # The walk reads the OpenAPI schema, which leaves out a route marked include_in_schema=False, a
    # mounted app and a websocket (Gemini review 36, Q5). None may exist, so the walk sees them all.
    from starlette.routing import Mount, Route, WebSocketRoute

    from app.api import admin as admin_api, assistant, auth, clinical, reference, uploads
    from app.main import api

    # Each module's routes, which /api/v1 is put in front of, and the API router's own (the health check).
    included = [r for m in (admin_api, assistant, auth, clinical, reference, uploads) for r in m.router.routes]
    own = [r for r in api.routes if isinstance(r, APIRoute)]
    assert all(isinstance(r, APIRoute) and r.include_in_schema for r in included + own)
    every = {(method, api.prefix + r.path) for r in included for method in r.methods} | \
            {(method, r.path) for r in own for method in r.methods}
    assert every == set(_routes())
    # Outside the routers, only FastAPI's own pages for the API description.
    assert {r.path for r in app.routes if isinstance(r, Route)} == {"/openapi.json", "/docs", "/docs/oauth2-redirect", "/redoc"}
    assert not [r for r in [*app.routes, *api.routes] if isinstance(r, (Mount, WebSocketRoute))]
