# GBO IP background worker (Celery). Build from the repository root:
#   docker build -f infra/docker/worker.Dockerfile -t gbo-ip-worker .
FROM ghcr.io/astral-sh/uv:0.13.9 AS uv

FROM python:3.12-slim-bookworm AS build
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app
COPY pyproject.toml uv.lock ./
COPY apps/api/pyproject.toml apps/api/pyproject.toml
COPY apps/worker/pyproject.toml apps/worker/pyproject.toml
COPY apps/api/gbo_api apps/api/gbo_api
COPY apps/worker/gbo_worker apps/worker/gbo_worker
RUN uv sync --frozen --no-dev --package gbo-worker

FROM python:3.12-slim-bookworm
RUN useradd --system --uid 10001 --home /app gbo
WORKDIR /app
COPY --from=build /app /app
ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1 GBO_ENV=production
USER gbo
CMD ["celery", "-A", "gbo_worker.celery_app", "worker", "--loglevel=INFO"]
