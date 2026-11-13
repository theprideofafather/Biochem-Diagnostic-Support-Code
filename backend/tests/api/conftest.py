"""The API against the test database. Every request in a test shares the test's session, so all
of it is rolled back afterwards, like the other database tests."""

import pytest
from fastapi.testclient import TestClient
from pwdlib import PasswordHash
from pwdlib.hashers.argon2 import Argon2Hasher

from app.api.deps import get_session
from app.config import Settings, get_settings
from app.main import app
from app.models import Role, User
from app.services import users as user_service
from app.services.users import create_user

PASSWORD = "a long test password"
HEADER = "patient_ref,sex,dob,age,collected_at,test,value,unit,ref_range\n"


@pytest.fixture(autouse=True)
def fast_hashing(monkeypatch):
    """Argon2 with the library's recommended settings takes about a second a hash on the
    development laptop (D-006, D-128). The tests check login logic, not hashing strength, so they
    use the cheapest Argon2 settings."""
    cheap = PasswordHash((Argon2Hasher(time_cost=1, memory_cost=1024, parallelism=1),))
    monkeypatch.setattr(user_service, "_hasher", cheap)
    monkeypatch.setattr(user_service, "_NOBODY_HASH", cheap.hash("no account has this password"))


@pytest.fixture
def settings(tmp_path) -> Settings:
    # The AI settings are blanked, so a real key in .env can never make a test call Google (D-144).
    return Settings(jwt_secret="test-secret-" + "x" * 40, upload_dir=tmp_path / "uploads",
                    gemini_api_key="", gemini_model="")


@pytest.fixture
def client(db, settings):
    app.dependency_overrides[get_session] = lambda: db
    app.dependency_overrides[get_settings] = lambda: settings
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def users(db) -> dict[Role, User]:
    return {role: create_user(db, f"{role.value}@example.org", f"Test {role.value}", role, PASSWORD) for role in Role}


@pytest.fixture
def login(client, users):
    """Headers carrying a token for a user of this role."""
    def login(role: Role) -> dict[str, str]:
        response = client.post("/api/v1/auth/login", json={"email": users[role].email, "password": PASSWORD})
        assert response.status_code == 200, response.text
        return {"Authorization": f"Bearer {response.json()['access_token']}"}
    return login


@pytest.fixture
def as_lab(login) -> dict[str, str]:
    return login(Role.LAB_SCIENTIST)


@pytest.fixture
def send(client, as_lab):
    """Upload CSV text as the lab scientist; returns the response."""
    def send(text: str, filename: str = "report.csv"):
        return client.post("/api/v1/uploads", headers=as_lab,
                           files={"file": (filename, text.encode("utf-8"), "text/csv")})
    return send
