"""One error shape for every response: {"error": {"code": "...", "message": "..."}} (DESIGN §5).
Internal details never reach the client; an unexpected error is logged on the server only."""

import logging

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api import headers

log = logging.getLogger(__name__)

CODES = {400: "bad_request", 401: "not_authenticated", 403: "forbidden", 404: "not_found", 405: "method_not_allowed",
         409: "conflict", 413: "too_large", 422: "invalid_request", 429: "too_many_requests"}


class ApiError(HTTPException):
    """An error with its own code, e.g. ApiError(409, "duplicate_file", "This exact file was ...")."""

    def __init__(self, status_code: int, code: str, message: str, headers: dict[str, str] | None = None):
        super().__init__(status_code, message, headers)
        self.code = code


def _body(code: str, message: str) -> dict:
    return {"error": {"code": code, "message": message}}


def install(app: FastAPI) -> None:
    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, error: StarletteHTTPException) -> JSONResponse:
        code = getattr(error, "code", None) or CODES.get(error.status_code, "error")
        return JSONResponse(_body(code, str(error.detail)), error.status_code, headers=error.headers)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request: Request, error: RequestValidationError) -> JSONResponse:
        # Which field was wrong and why, without echoing the input back.
        problems = "; ".join(f"{'.'.join(str(p) for p in e['loc'][1:]) or 'body'}: {e['msg']}" for e in error.errors())
        return JSONResponse(_body("invalid_request", problems), 422)

    @app.exception_handler(Exception)
    async def unexpected(request: Request, error: Exception) -> JSONResponse:
        log.exception("Unexpected error on %s %s", request.method, request.url.path)
        # Answered outside the headers middleware, so the security headers are added here (D-083).
        return JSONResponse(_body("internal_error", "Something went wrong on the server."), 500,
                            headers=headers.for_request(request))
