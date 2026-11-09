"""The API serving the built screens from its own address, for a hosted copy (D-101)."""

from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient

from app.api import errors, headers
from app.config import Settings
from app.main import serve_screens


def _client(tmp_path, base_url: str = "http://testserver") -> TestClient:
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<!doctype html><title>app</title>", encoding="utf-8")
    (dist / "assets" / "index-Ab12.js").write_text("console.log(1)", encoding="utf-8")
    (dist / "favicon.svg").write_text("<svg/>", encoding="utf-8")
    (tmp_path / "outside.txt").write_text("not for the web", encoding="utf-8")

    app = FastAPI()  # a fresh app, so the real one is not changed for other tests
    errors.install(app)
    headers.install(app)
    api = APIRouter(prefix="/api/v1")
    api.get("/health")(lambda: {"status": "ok"})
    app.include_router(api)
    serve_screens(app, dist)
    return TestClient(app, base_url=base_url)


def test_every_screen_address_gets_the_app_with_its_policy_and_no_caching(tmp_path):
    client = _client(tmp_path)
    for address in ("/", "/patients/3", "/help/clinician", "/login"):
        response = client.get(address)
        assert response.status_code == 200 and "<title>app</title>" in response.text, address
        assert response.headers["Cache-Control"] == "no-store"
        assert response.headers["Content-Security-Policy"] == headers.SCREENS_CSP


def test_the_builds_named_files_are_cached_for_a_year(tmp_path):
    client = _client(tmp_path)
    response = client.get("/assets/index-Ab12.js")
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "public, max-age=31536000, immutable"
    assert client.get("/favicon.svg").text == "<svg/>"


def test_the_api_comes_first_and_an_unknown_api_address_stays_a_json_error(tmp_path):
    client = _client(tmp_path)
    assert client.get("/api/v1/health").json() == {"status": "ok"}
    response = client.get("/api/v1/no-such-thing")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"
    assert response.headers["Content-Security-Policy"] == headers.API_CSP


def test_no_file_outside_the_build_can_be_read(tmp_path):
    response = _client(tmp_path).get("/%2E%2E/outside.txt")
    assert "not for the web" not in response.text


def test_an_address_no_file_can_have_gets_the_app_not_a_server_error(tmp_path, monkeypatch):
    # Linux refuses to look up a name with a null character (ValueError); Windows does not, so the
    # refusal is made to happen here on every system (Gemini review 42, R42-01).
    from pathlib import Path

    real_resolve = Path.resolve

    def resolve(self, *args, **kwargs):
        if "\x00" in str(self):
            raise ValueError("lstat: embedded null character in path")
        return real_resolve(self, *args, **kwargs)

    client = _client(tmp_path)
    monkeypatch.setattr(Path, "resolve", resolve)
    for address in ("/%00", "/x%00y/z"):
        response = client.get(address)
        assert response.status_code == 200 and "<title>app</title>" in response.text, address


def test_a_hosts_plain_postgres_address_uses_psycopg():
    neon = "postgresql://user:secret@ep-x.eu-central-1.aws.neon.tech/biochem?sslmode=require"
    assert Settings(database_url=neon).database_url == (
        "postgresql+psycopg://user:secret@ep-x.eu-central-1.aws.neon.tech/biochem?sslmode=require")
    assert Settings(database_url="postgres://u@h/d").database_url == "postgresql+psycopg://u@h/d"
    already = "postgresql+psycopg://u@127.0.0.1/biochem"
    assert Settings(database_url=already).database_url == already


def test_over_https_browsers_are_told_to_keep_to_https(tmp_path):
    # The hosted copy is reached over HTTPS through its proxy (uvicorn --proxy-headers) (D-103).
    https = _client(tmp_path, "https://testserver")
    for address in ("/", "/assets/index-Ab12.js", "/api/v1/health", "/api/v1/no-such-thing"):
        assert https.get(address).headers["Strict-Transport-Security"] == "max-age=31536000", address
    plain = _client(tmp_path / "plain")  # plain HTTP: development
    assert "Strict-Transport-Security" not in plain.get("/").headers
