"""Job bodies, kept free of Celery so they can be tested directly."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import asdict
from typing import Any

from sqlalchemy.orm import Session, sessionmaker

from gbo_api.shared import idempotency, outbox

logger = logging.getLogger("gbo.worker")


def relay_outbox(
    factory: sessionmaker[Session], handlers: Mapping[str, outbox.Handler], limit: int = 50
) -> dict[str, Any]:
    result = asdict(outbox.relay(factory, handlers, limit=limit))
    if result["claimed"]:
        logger.info("Outbox relay", extra={"fields": result})
    return result


def purge_idempotency_keys(factory: sessionmaker[Session]) -> int:
    with factory.begin() as session:
        deleted = idempotency.purge_expired(session)
    if deleted:
        logger.info("Purged expired idempotency keys", extra={"fields": {"deleted": deleted}})
    return deleted
