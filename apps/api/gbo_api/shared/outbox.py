"""Transactional outbox.

Business code calls `enqueue()` inside its own transaction. The worker calls
`relay()` to deliver messages after commit — so no WhatsApp message (or other
side effect) is ever sent from inside a long-running database transaction.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import DateTime, Integer, Text, func, or_, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, Session, mapped_column, sessionmaker

from gbo_api.shared.database import Base
from gbo_api.shared.observability import current_request_id

logger = logging.getLogger("gbo.outbox")

STALE_LOCK = timedelta(minutes=10)
MAX_BACKOFF = timedelta(hours=1)


class OutboxMessage(Base):
    __tablename__ = "outbox_messages"
    __table_args__ = {"schema": "core"}  # noqa: RUF012

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    topic: Mapped[str] = mapped_column(Text)
    aggregate_type: Mapped[str | None] = mapped_column(Text)
    aggregate_id: Mapped[uuid.UUID | None] = mapped_column()
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    dedupe_key: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, default="pending")
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, default=10)
    available_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    locked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text)
    correlation_id: Mapped[uuid.UUID | None] = mapped_column()
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


Handler = Callable[[OutboxMessage], None]


def enqueue(
    session: Session,
    *,
    topic: str,
    payload: dict[str, Any],
    aggregate_type: str | None = None,
    aggregate_id: uuid.UUID | None = None,
    dedupe_key: str | None = None,
    max_attempts: int = 10,
) -> OutboxMessage:
    message = OutboxMessage(
        topic=topic,
        payload=payload,
        aggregate_type=aggregate_type,
        aggregate_id=aggregate_id,
        dedupe_key=dedupe_key,
        max_attempts=max_attempts,
        correlation_id=current_request_id(),
    )
    session.add(message)
    return message


def backoff(attempts: int) -> timedelta:
    exponent = min(max(attempts - 1, 0), 16)  # cap before it can overflow timedelta
    return min(timedelta(seconds=30 * 2**exponent), MAX_BACKOFF)


@dataclass
class RelayResult:
    claimed: int = 0
    sent: int = 0
    failed: int = 0
    dead: int = 0


def _claim(session: Session, limit: int) -> list[uuid.UUID]:
    now = datetime.now(UTC)
    rows = session.scalars(
        select(OutboxMessage)
        .where(
            or_(
                (OutboxMessage.status.in_(("pending", "failed")))
                & (OutboxMessage.available_at <= now),
                (OutboxMessage.status == "processing")
                & (OutboxMessage.locked_at < now - STALE_LOCK),
            )
        )
        .order_by(OutboxMessage.available_at)
        .limit(limit)
        .with_for_update(skip_locked=True)
    ).all()
    for row in rows:
        row.status = "processing"
        row.locked_at = now
        row.attempts += 1
    return [row.id for row in rows]


def relay(
    factory: sessionmaker[Session], handlers: Mapping[str, Handler], *, limit: int = 50
) -> RelayResult:
    result = RelayResult()
    with factory.begin() as session:
        claimed = _claim(session, limit)
    result.claimed = len(claimed)

    for message_id in claimed:
        with factory.begin() as session:
            message = session.get(OutboxMessage, message_id)
            if message is None:
                continue
            handler = handlers.get(message.topic)
            try:
                if handler is None:
                    raise LookupError(f"No handler registered for topic {message.topic!r}")
                handler(message)
            except Exception as exc:
                message.last_error = f"{type(exc).__name__}: {exc}"[:2000]
                message.locked_at = None
                if message.attempts >= message.max_attempts:
                    message.status = "dead"
                    result.dead += 1
                    logger.error(
                        "Outbox message dead-lettered",
                        extra={"fields": {"id": str(message.id), "topic": message.topic}},
                    )
                else:
                    message.status = "failed"
                    message.available_at = datetime.now(UTC) + backoff(message.attempts)
                    result.failed += 1
            else:
                message.status = "sent"
                message.processed_at = datetime.now(UTC)
                message.locked_at = None
                message.last_error = None
                result.sent += 1
    return result
