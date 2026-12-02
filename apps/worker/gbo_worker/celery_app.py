"""Celery application. Start with:

celery -A gbo_worker.celery_app worker --loglevel=INFO
celery -A gbo_worker.celery_app beat --loglevel=INFO
"""

from __future__ import annotations

import os
from functools import cache
from typing import Any

from celery import Celery
from sqlalchemy.orm import Session, sessionmaker

from gbo_api.shared.database import make_engine, make_sessionmaker
from gbo_api.shared.observability import configure_logging
from gbo_worker import jobs
from gbo_worker.handlers import HANDLERS

BROKER_URL = os.environ.get("GBO_REDIS_URL", "redis://localhost:6379/0")

app = Celery("gbo_worker", broker=BROKER_URL)
app.conf.update(
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    task_ignore_result=True,
    timezone="UTC",
    beat_schedule={
        "relay-outbox": {"task": "gbo_worker.relay_outbox", "schedule": 10.0},
        "purge-idempotency-keys": {"task": "gbo_worker.purge_idempotency_keys", "schedule": 3600.0},
    },
)


@cache
def _sessionmaker() -> sessionmaker[Session]:
    configure_logging(os.environ.get("GBO_LOG_LEVEL", "INFO"))
    url = os.environ.get("GBO_DATABASE_URL")
    if not url:
        raise RuntimeError("GBO_DATABASE_URL is required for the worker.")
    return make_sessionmaker(make_engine(url))


@app.task(name="gbo_worker.relay_outbox")  # type: ignore[untyped-decorator]
def relay_outbox() -> dict[str, Any]:
    return jobs.relay_outbox(_sessionmaker(), HANDLERS)


@app.task(name="gbo_worker.purge_idempotency_keys")  # type: ignore[untyped-decorator]
def purge_idempotency_keys() -> int:
    return jobs.purge_idempotency_keys(_sessionmaker())
