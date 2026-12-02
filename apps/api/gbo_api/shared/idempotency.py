"""Idempotency-Key handling for retryable create/command requests.

The stored response is written in the same transaction as the business change,
so a retry either sees the committed result or nothing at all. A concurrent
duplicate loses the unique-constraint race and replays the winner's response.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any

from fastapi import Header
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from sqlalchemy import DateTime, Integer, Text, delete, func, select, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Mapped, Session, mapped_column

from gbo_api.shared.database import Base
from gbo_api.shared.errors import conflict

REPLAY_HEADER = "Idempotent-Replayed"
_UNIQUE_CONSTRAINT = "uq_idempotency_principal_key"


class IdempotencyRecord(Base):
    __tablename__ = "idempotency_keys"
    __table_args__ = {"schema": "core"}  # noqa: RUF012

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    principal_key: Mapped[str] = mapped_column(Text)
    idempotency_key: Mapped[str] = mapped_column(Text)
    http_method: Mapped[str] = mapped_column(Text)
    request_path: Mapped[str] = mapped_column(Text)
    request_hash: Mapped[str] = mapped_column(Text)
    response_status: Mapped[int] = mapped_column(Integer)
    response_body: Mapped[Any] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


IdempotencyKeyHeader = Annotated[
    str,
    Header(
        alias="Idempotency-Key",
        min_length=16,
        max_length=128,
        description="Client-generated unique key; retries with the same key return the original result.",
    ),
]
OptionalIdempotencyKeyHeader = Annotated[
    str | None,
    Header(
        alias="Idempotency-Key",
        min_length=16,
        max_length=128,
        description="Recommended. Retries with the same key return the original result.",
    ),
]


def request_hash(body: Any) -> str:
    canonical = json.dumps(jsonable_encoder(body), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()


def _lookup(
    session: Session, *, principal_key: str, key: str, method: str, path: str, body_hash: str
) -> JSONResponse | None:
    record = session.scalars(
        select(IdempotencyRecord).where(
            IdempotencyRecord.principal_key == principal_key,
            IdempotencyRecord.idempotency_key == key,
        )
    ).first()
    if record is None:
        return None
    if record.expires_at <= datetime.now(UTC):
        session.delete(record)
        session.flush()
        return None
    if (record.http_method, record.request_path, record.request_hash) != (method, path, body_hash):
        raise conflict(
            "This Idempotency-Key was already used for a different request.",
            "IDEMPOTENCY_KEY_REUSED",
        )
    return JSONResponse(
        record.response_body, status_code=record.response_status, headers={REPLAY_HEADER: "true"}
    )


def run_idempotent(
    session: Session,
    *,
    principal_key: str,
    key: str,
    method: str,
    path: str,
    body: Any,
    ttl_hours: int,
    operation: Callable[[], tuple[int, Any, dict[str, str]]],
) -> JSONResponse:
    """Execute `operation` at most once per (principal, key) and commit with its response.

    `operation` performs the business change (without committing) and returns
    (status_code, response_body, extra_headers).
    """
    body_hash = request_hash(body)
    # Serialise requests that share a key: a concurrent retry waits here until the
    # first attempt commits (or rolls back), then replays its stored response.
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:lock_key, 0))"),
        {"lock_key": f"idempotency:{principal_key}:{key}"},
    )
    replay = _lookup(
        session, principal_key=principal_key, key=key, method=method, path=path, body_hash=body_hash
    )
    if replay is not None:
        session.commit()
        return replay

    status_code, response_body, headers = operation()
    encoded = jsonable_encoder(response_body)
    session.add(
        IdempotencyRecord(
            principal_key=principal_key,
            idempotency_key=key,
            http_method=method,
            request_path=path,
            request_hash=body_hash,
            response_status=status_code,
            response_body=encoded,
            expires_at=datetime.now(UTC) + timedelta(hours=ttl_hours),
        )
    )
    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        constraint = getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
        if constraint != _UNIQUE_CONSTRAINT:
            raise
        replay = _lookup(
            session,
            principal_key=principal_key,
            key=key,
            method=method,
            path=path,
            body_hash=body_hash,
        )
        if replay is None:
            raise
        return replay
    return JSONResponse(encoded, status_code=status_code, headers=headers)


def maybe_idempotent(
    session: Session,
    *,
    principal_key: str,
    key: str | None,
    method: str,
    path: str,
    body: Any,
    ttl_hours: int,
    operation: Callable[[], tuple[int, Any, dict[str, str]]],
) -> JSONResponse:
    """`run_idempotent` when the client sent a key; otherwise run once and commit."""
    if key is not None:
        return run_idempotent(
            session,
            principal_key=principal_key,
            key=key,
            method=method,
            path=path,
            body=body,
            ttl_hours=ttl_hours,
            operation=operation,
        )
    status_code, response_body, headers = operation()
    session.commit()
    return JSONResponse(jsonable_encoder(response_body), status_code=status_code, headers=headers)


def purge_expired(session: Session) -> int:
    result = session.execute(
        delete(IdempotencyRecord).where(IdempotencyRecord.expires_at <= func.now())
    )
    return int(getattr(result, "rowcount", 0) or 0)
