"""Outbox relay and idempotency cleanup."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
import sqlalchemy as sa
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from gbo_api.shared import outbox
from gbo_api.shared.idempotency import IdempotencyRecord
from gbo_worker import jobs


@pytest.fixture
def factory(engine: sa.Engine) -> sessionmaker[Session]:
    return sessionmaker(engine, expire_on_commit=False)


def _enqueue(factory: sessionmaker[Session], topic: str = "test.topic", **kw: object) -> object:
    with factory.begin() as session:
        message = outbox.enqueue(session, topic=topic, payload={"n": 1}, **kw)  # type: ignore[arg-type]
        session.flush()
        return message.id


def _get(factory: sessionmaker[Session], message_id: object) -> outbox.OutboxMessage:
    with factory() as session:
        message = session.get(outbox.OutboxMessage, message_id)
        assert message is not None
        return message


def test_message_delivered_once(factory: sessionmaker[Session]) -> None:
    message_id = _enqueue(factory)
    delivered: list[dict[str, object]] = []
    handlers = {"test.topic": lambda m: delivered.append(m.payload)}

    assert jobs.relay_outbox(factory, handlers)["sent"] == 1
    assert jobs.relay_outbox(factory, handlers)["claimed"] == 0
    assert delivered == [{"n": 1}]
    message = _get(factory, message_id)
    assert message.status == "sent" and message.processed_at is not None


def test_failure_backs_off_then_dead_letters(factory: sessionmaker[Session]) -> None:
    message_id = _enqueue(factory, max_attempts=2)

    def boom(_: outbox.OutboxMessage) -> None:
        raise RuntimeError("provider down")

    handlers = {"test.topic": boom}
    assert jobs.relay_outbox(factory, handlers)["failed"] == 1
    message = _get(factory, message_id)
    assert message.status == "failed" and message.attempts == 1
    assert message.available_at > datetime.now(UTC) + timedelta(seconds=20)
    assert "provider down" in (message.last_error or "")

    # Not due yet: nothing is claimed.
    assert jobs.relay_outbox(factory, handlers)["claimed"] == 0

    with factory.begin() as session:
        session.execute(sa.update(outbox.OutboxMessage).values(available_at=datetime.now(UTC)))
    assert jobs.relay_outbox(factory, handlers)["dead"] == 1
    assert _get(factory, message_id).status == "dead"


def test_unknown_topic_is_not_dropped(factory: sessionmaker[Session]) -> None:
    message_id = _enqueue(factory, topic="nobody.listens")
    assert jobs.relay_outbox(factory, {})["failed"] == 1
    assert "No handler" in (_get(factory, message_id).last_error or "")


def test_dedupe_key_prevents_duplicate_messages(factory: sessionmaker[Session]) -> None:
    _enqueue(factory, dedupe_key="shipment:1:dispatched")
    with pytest.raises(IntegrityError):
        _enqueue(factory, dedupe_key="shipment:1:dispatched")


def test_backoff_is_capped() -> None:
    assert outbox.backoff(1) == timedelta(seconds=30)
    assert outbox.backoff(3) == timedelta(seconds=120)
    assert outbox.backoff(50) == outbox.MAX_BACKOFF


def test_purge_expired_idempotency_keys(factory: sessionmaker[Session]) -> None:
    now = datetime.now(UTC)
    with factory.begin() as session:
        for i, expires in enumerate((now - timedelta(hours=1), now + timedelta(hours=1))):
            session.add(
                IdempotencyRecord(
                    principal_key="employee:x",
                    idempotency_key=f"key-{i}-padding-padding",
                    http_method="POST",
                    request_path="/x",
                    request_hash="h",
                    response_status=201,
                    response_body={},
                    expires_at=expires,
                )
            )
    assert jobs.purge_idempotency_keys(factory) == 1
