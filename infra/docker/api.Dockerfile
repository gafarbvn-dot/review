# GBO IP API (FastAPI). Build from the repository root:
#   docker build -f infra/docker/api.Dockerfile -t gbo-ip-api .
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
RUN uv sync --frozen --no-dev --package gbo-api

FROM python:3.12-slim-bookworm
RUN useradd --system --uid 10001 --home /app gbo
WORKDIR /app
COPY --from=build /app /app
COPY apps/api/alembic.ini apps/api/alembic.ini
COPY database database
ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1 GBO_ENV=production
USER gbo
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health').status==200 else 1)"
CMD ["uvicorn", "--factory", "gbo_api.main:create_app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--no-server-header"]
