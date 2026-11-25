"""Login, tokens and the role matrix (FR-SEC-1 to FR-SEC-3, REQUIREMENTS §2, D-055)."""

from datetime import UTC, datetime, timedelta

import jwt
import pytest
from sqlalchemy import select

from app.auth import tokens
from app.models import AuditEntry, Role
from tests.api.conftest import PASSWORD

FAILED = {"error": {"code": "login_failed", "message": "Email or password is incorrect."}}


def test_a_user_signs_in_and_the_token_says_who_they_are(client, users, db):
    response = client.post("/api/v1/auth/login", json={"email": " Clinician@Example.org ", "password": PASSWORD})

    assert response.status_code == 200
    body = response.json()
    assert body["user"] == {"id": users[Role.CLINICIAN].id, "email": "clinician@example.org",
                            "full_name": "Test clinician", "role": "clinician"}
    me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {body['access_token']}"})
    assert me.json()["role"] == "clinician"
    assert db.scalar(select(AuditEntry.action).where(AuditEntry.user_id == users[Role.CLINICIAN].id)) == "login"


def test_the_password_hash_is_never_sent(client, login):
    me = client.get("/api/v1/auth/me", headers=login(Role.ADMIN))

    assert set(me.json()) == {"id", "email", "full_name", "role"}


@pytest.mark.parametrize("credentials", [
    {"email": "clinician@example.org", "password": "the wrong password"},
    {"email": "nobody@example.org", "password": PASSWORD},
])
def test_a_wrong_email_or_password_gets_one_message(client, users, credentials):
    response = client.post("/api/v1/auth/login", json=credentials)

    assert (response.status_code, response.json()) == (401, FAILED)


def test_a_deactivated_user_is_told_only_after_the_right_password(client, users, db):
    # D-162: a wrong password still gets the one message, so a stranger learns nothing.
    users[Role.CLINICIAN].is_active = False
    db.flush()

    wrong = client.post("/api/v1/auth/login", json={"email": "clinician@example.org", "password": "the wrong password"})
    right = client.post("/api/v1/auth/login", json={"email": "clinician@example.org", "password": PASSWORD})

    assert (wrong.status_code, wrong.json()) == (401, FAILED)
    assert (right.status_code, right.json()) == (403, {"error": {
        "code": "account_deactivated", "message": "This account has been deactivated. Contact your administrator."}})
    assert "access_token" not in right.json()


def test_deactivating_a_user_ends_their_session_at_once(client, login, users, db):
    headers = login(Role.CLINICIAN)
    users[Role.CLINICIAN].is_active = False
    db.flush()

    assert client.get("/api/v1/auth/me", headers=headers).status_code == 401


def test_a_role_change_applies_to_a_token_already_issued(client, login, users, db):
    headers = login(Role.CLINICIAN)
    assert client.get("/api/v1/quarantine", headers=headers).status_code == 403
    users[Role.CLINICIAN].role = Role.LAB_SCIENTIST
    db.flush()

    assert client.get("/api/v1/quarantine", headers=headers).status_code == 200


def _token(settings, user_id, **changes):
    now = datetime.now(UTC)
    claims = {"sub": str(user_id), "iat": now, "exp": now + timedelta(minutes=5)} | changes
    return jwt.encode(claims, settings.jwt_secret, algorithm="HS256")


@pytest.mark.parametrize("make", [
    lambda s, uid: None,  # no token at all
    lambda s, uid: "not-a-token",
    lambda s, uid: _token(s, uid, exp=datetime.now(UTC) - timedelta(seconds=1)),  # expired
    lambda s, uid: jwt.encode({"sub": str(uid), "iat": datetime.now(UTC), "exp": datetime.now(UTC) + timedelta(minutes=5)},
                              "some-other-secret-of-at-least-32-chars", algorithm="HS256"),
    lambda s, uid: jwt.encode({"sub": str(uid), "iat": datetime.now(UTC), "exp": datetime.now(UTC) + timedelta(minutes=5)},
                              None, algorithm="none"),  # unsigned
    lambda s, uid: _token(s, 999_999),  # a user who doesn't exist
    lambda s, uid: _token(s, uid, sub="admin"),  # not a user id
], ids=["missing", "garbage", "expired", "wrong-secret", "alg-none", "unknown-user", "bad-subject"])
def test_an_invalid_token_is_refused(client, settings, users, make):
    token = make(settings, users[Role.ADMIN].id)
    headers = {} if token is None else {"Authorization": f"Bearer {token}"}

    response = client.get("/api/v1/auth/me", headers=headers)

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "not_authenticated"
    assert response.headers["WWW-Authenticate"] == "Bearer"


def test_a_token_lasts_the_configured_time(settings):
    now = datetime(2026, 10, 28, 12, 0, tzinfo=UTC)

    _, expires = tokens.issue(7, settings, now)

    assert expires == now + timedelta(minutes=settings.jwt_lifetime_minutes)


@pytest.mark.parametrize("secret", ["", "short"])
def test_no_token_is_issued_without_a_long_secret(settings, secret):
    with pytest.raises(RuntimeError, match="JWT_SECRET"):
        tokens.issue(7, settings.model_copy(update={"jwt_secret": secret}))


# The matrix in REQUIREMENTS §2, one request per capability: admins don't see patient data,
# clinicians don't upload or review quarantine.
ALLOWED = {
    ("GET", "/api/v1/quarantine"): {Role.LAB_SCIENTIST},
    ("GET", "/api/v1/uploads"): {Role.LAB_SCIENTIST},
    ("GET", "/api/v1/patients"): {Role.LAB_SCIENTIST, Role.CLINICIAN},
    ("GET", "/api/v1/flags"): {Role.LAB_SCIENTIST, Role.CLINICIAN},
    ("GET", "/api/v1/biomarkers"): set(Role),
    ("GET", "/api/v1/insight-rules"): set(Role),
}


@pytest.mark.parametrize("role", list(Role))
@pytest.mark.parametrize(("method", "path"), list(ALLOWED))
def test_each_role_reaches_only_what_the_matrix_allows(client, login, role, method, path):
    response = client.request(method, path, headers=login(role))

    assert response.status_code == (200 if role in ALLOWED[(method, path)] else 403), response.text
    if response.status_code == 403:
        assert response.json()["error"]["code"] == "forbidden"


def test_only_a_lab_scientist_may_upload(client, login):
    files = {"file": ("r.csv", b"x", "text/csv")}
    for role in (Role.ADMIN, Role.CLINICIAN):
        assert client.post("/api/v1/uploads", headers=login(role), files=files).status_code == 403


def test_errors_share_one_shape(client, login):
    unknown = client.get("/api/v1/nothing-here", headers=login(Role.ADMIN))
    invalid = client.post("/api/v1/auth/login", json={"email": "a@b.c"})

    assert unknown.status_code == 404 and set(unknown.json()["error"]) == {"code", "message"}
    assert invalid.status_code == 422 and invalid.json()["error"]["code"] == "invalid_request"
    assert "password" in invalid.json()["error"]["message"]


def test_a_nul_character_in_the_login_is_a_bad_request(client, users):
    # Gemini review 18, R18-01: without the check, the lookup fails in PostgreSQL with a server error.
    response = client.post("/api/v1/auth/login", json={"email": "a\u0000b@example.org", "password": PASSWORD})

    assert (response.status_code, response.json()["error"]["code"]) == (422, "invalid_request")
