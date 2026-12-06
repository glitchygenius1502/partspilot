# syntax=docker/dockerfile:1.7
# PartsPilot as one container: the API serves the built frontend (with a strict CSP).
# Locally, run it with compose.yaml, which publishes on 127.0.0.1 and nowhere else. On Render
# (render.yaml), the platform's HTTPS proxy is the only way in.

# --- the frontend build ----------------------------------------------------------------------------
FROM node:22-alpine AS web
WORKDIR /src/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# --- the API ---------------------------------------------------------------------------------------
FROM python:3.12-slim AS app
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy
COPY --from=ghcr.io/astral-sh/uv:0.13 /uv /bin/uv
WORKDIR /app
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY backend/ ./
RUN uv sync --frozen --no-dev
COPY --from=web /src/frontend/dist /app/static

RUN useradd --system --uid 10001 --home /app partspilot && chown -R partspilot /app
USER partspilot

# Inside the container the API listens on all of the container's interfaces so the published port
# can reach it; compose.yaml publishes that port on the host's loopback only.
ENV PP_STATIC_DIR=/app/static \
    PP_HOST=0.0.0.0 \
    PP_PORT=8000 \
    PP_CORS_ORIGINS=http://127.0.0.1:8000,http://localhost:8000
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s --start-period=20s \
  CMD ["/app/.venv/bin/python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=2)"]
CMD ["/app/.venv/bin/uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-server-header"]
