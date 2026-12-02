"""Liveness and readiness (OpenAPI: GET /health, GET /ready)."""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Literal

from alembic.config import Config
from alembic.script import ScriptDirectory
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy import text

from gbo_api.config import Settings
from gbo_api.shared.errors import error_body

router = APIRouter(tags=["Health"])
logger = logging.getLogger("gbo.health")


class Health(BaseModel):
    status: Literal["ok", "ready", "degraded"]
    timestamp: datetime
    version: str | None = None


def expected_migration_head(settings: Settings) -> str | None:
    if not settings.migrations_path.is_dir():
        return None
    config = Config()
    config.set_main_option("script_location", str(settings.migrations_path))
    return ScriptDirectory.from_config(config).get_current_head()


@router.get("/health", response_model=Health, summary="Liveness check")
def health(request: Request) -> Health:
    return Health(
        status="ok", timestamp=datetime.now(UTC), version=request.app.state.settings.app_version
    )


@router.get(
    "/ready",
    response_model=Health,
    summary="Readiness check",
    responses={503: {"description": "Dependency unavailable."}},
)
def ready(request: Request) -> Health | JSONResponse:
    checks: dict[str, str] = {}
    expected_head: str | None = request.app.state.migration_head
    try:
        with request.app.state.engine.connect() as conn:
            conn.execute(text("SELECT 1"))
            checks["database"] = "ok"
            current = conn.execute(text("SELECT version_num FROM alembic_version")).scalar()
            if expected_head is None or current == expected_head:
                checks["migrations"] = "ok"
            else:
                checks["migrations"] = f"at {current}, expected {expected_head}"
    except Exception as exc:
        logger.warning("Readiness check failed", exc_info=exc)
        checks.setdefault("database", "unavailable")

    if any(value != "ok" for value in checks.values()) or "migrations" not in checks:
        return JSONResponse(
            error_body("NOT_READY", "A required dependency is not ready.", {"checks": checks}),
            status_code=503,
        )
    return Health(
        status="ready", timestamp=datetime.now(UTC), version=request.app.state.settings.app_version
    )
