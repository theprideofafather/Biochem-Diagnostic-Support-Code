"""The application itself: the FastAPI app with its error handling, security headers and
compression, every API route under /api/v1, the health check, and, for a hosted copy, the built
screens served from the same address (D-101)."""

from pathlib import Path

from fastapi import APIRouter, FastAPI
from fastapi.responses import FileResponse, JSONResponse
from starlette.exceptions import HTTPException
from starlette.middleware.gzip import GZipMiddleware
from starlette.staticfiles import StaticFiles

from app import db
from app.api import admin, assistant, auth, clinical, errors, headers, reference, uploads
from app.auth import tokens
from app.config import get_settings

app = FastAPI(title="Biochem Lab Diagnostic Support")
errors.install(app)
headers.install(app)
# Answers of 500 bytes or more go compressed to a browser that accepts it: the chart's 50 points are
# 107 KB as JSON and 4 KB compressed, which matters on a slow hospital network (D-088).
app.add_middleware(GZipMiddleware)

api = APIRouter(prefix="/api/v1")
for module in (auth, uploads, clinical, reference, admin, assistant):
    api.include_router(module.router)


@api.get("/health")
def health() -> JSONResponse:
    """Liveness, database and sign-in check (DESIGN §5, D-103). The reason a check failed is not shown
    to clients beyond which part failed."""
    if not db.database_ok():
        return JSONResponse({"status": "error", "database": "unreachable"}, status_code=503)
    if not tokens.secret_ok(get_settings()):  # nobody could sign in (D-103)
        return JSONResponse({"status": "error", "database": "ok", "sign_in": "not configured"}, status_code=503)
    return JSONResponse({"status": "ok", "database": "ok"})


app.include_router(api)


class _HashedFiles(StaticFiles):
    """The build's files are named by their content (index-B5B5DI1m.js), so a browser may keep them
    for a year: a new release has new names. Saves the slow-network user ~500 KB on every visit."""

    def file_response(self, *args, **kwargs):
        response = super().file_response(*args, **kwargs)
        response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        return response


def serve_screens(app: FastAPI, dist: Path) -> None:
    """Serve the built screens from the API's own address (D-101). Registered after the API, so its
    routes come first; any other address gets index.html and the app's own router takes over."""
    root = dist.resolve()
    app.mount("/assets", _HashedFiles(directory=root / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def screens(path: str) -> FileResponse:
        if path == "api" or path.startswith("api/"):
            raise HTTPException(404, "Not Found")  # an unknown API address stays a JSON error
        if path and (file := _file_in(root, path)):
            return FileResponse(file)  # favicon and the like, at the top of the build
        return FileResponse(root / "index.html")


def _file_in(root: Path, path: str) -> Path | None:
    """The file at path inside the build, or None. An address no file can have (a null character,
    which Linux refuses to look up) is simply not a file, not a server error (Gemini review 42, R42-01)."""
    try:
        file = (root / path).resolve()
        return file if file.is_file() and file.is_relative_to(root) else None
    except (OSError, ValueError):
        return None


if get_settings().frontend_dist:
    serve_screens(app, get_settings().frontend_dist)
