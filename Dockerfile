# The hosted demonstration copy (D-101): one container that builds the screens, then runs the API,
# which serves them from its own address. Settings come from the host's environment variables:
# DATABASE_URL and JWT_SECRET are required; PORT is given by the host.

# --- 1. Build the screens ----------------------------------------------------------------------
FROM node:24-slim AS screens
WORKDIR /repo/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
# The in-app user guide reads these Markdown files at build time (D-099).
COPY docs/user-guide/ /repo/docs/user-guide/
# VITE_DEMO=1 shows "Demonstration copy: every patient and result here is invented" on every screen.
# Off (D-104); the sign-in page still says the system holds synthetic data. Set to 1 to show it.
ARG VITE_DEMO=0
RUN VITE_DEMO=$VITE_DEMO npm run build

# --- 2. The API, serving the built screens -----------------------------------------------------
FROM python:3.14-slim
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    FRONTEND_DIST=/app/frontend/dist \
    UPLOAD_DIR=/tmp/uploads
WORKDIR /app/backend
COPY backend/requirements.txt ./
RUN pip install -r requirements.txt
COPY backend/ ./
COPY --from=screens /repo/frontend/dist /app/frontend/dist
# Run as an ordinary user, not root.
RUN useradd --create-home --uid 10001 app && chown -R app /app
USER app
# Each start brings the database to the latest version (a no-op when it already is), then serves.
# --proxy-headers: the host's HTTPS proxy says the request came over HTTPS.
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*'"]
