"""The security headers sent with every answer (NFR-6, D-083).

Answers hold patient data, so no browser or proxy may keep a copy (no-store); no page may show the
API in a frame; the browser takes each answer as the type it says it is; and no address with an
id in it is passed on to another site. The API sends only JSON, so its answers may also load
nothing (the content security policy). The interactive docs at /docs load their own scripts and
are left without that one.
"""

from fastapi import FastAPI, Request

HEADERS = {
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
}
API_CSP = "default-src 'none'; frame-ancestors 'none'"
# The screens, when the API serves them (D-101): their own code, styles, fonts and images only, and
# requests to this address only. Nothing inline, nothing from another site.
SCREENS_CSP = ("default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; font-src 'self'; "
               "connect-src 'self'; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'")
# FastAPI's interactive docs load their scripts from a CDN, so they get neither policy.
DOCS_PATHS = ("/docs", "/redoc", "/openapi.json")


# Over HTTPS (the hosted copy, behind its proxy), browsers are told to use only HTTPS for a year,
# so a later visit can't be quietly downgraded to plain HTTP (D-103).
HSTS = {"Strict-Transport-Security": "max-age=31536000"}


def for_request(request: Request) -> dict[str, str]:
    path = request.url.path
    extra = HSTS if request.url.scheme == "https" else {}
    if path.startswith("/api/"):
        return HEADERS | extra | {"Content-Security-Policy": API_CSP}
    if path.startswith(DOCS_PATHS):
        return HEADERS | extra
    return HEADERS | extra | {"Content-Security-Policy": SCREENS_CSP}


def install(app: FastAPI) -> None:
    """Adds the headers to every answer the app's routes and error handlers give. An unexpected
    error is answered outside this middleware, so its handler adds them itself (errors.py)."""
    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        for name, value in for_request(request).items():
            response.headers.setdefault(name, value)
        return response
