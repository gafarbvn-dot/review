"""Write audit events in the same transaction as the change they describe."""

from __future__ import annotations

import uuid
from typing import Any, Literal

from fastapi.encoders import jsonable_encoder
from sqlalchemy.orm import Session

from gbo_api.modules.audit.models import AuditLog
from gbo_api.shared.observability import current_request_id

Action = Literal["insert", "update", "delete", "status_change", "access", "deny"]
ActorType = Literal["user", "system", "integration", "ai_agent"]

# Keys whose values must never reach the audit log (brief section 7).
_SENSITIVE_MARKERS = ("password", "secret", "token", "otp", "credential", "api_key")
REDACTED = "[redacted]"


def redact(values: dict[str, Any] | None) -> dict[str, Any] | None:
    if values is None:
        return None
    clean: dict[str, Any] = {}
    for key, value in values.items():
        if any(marker in key.lower() for marker in _SENSITIVE_MARKERS):
            clean[key] = REDACTED
        elif isinstance(value, dict):
            clean[key] = redact(value)
        else:
            clean[key] = value
    encoded: dict[str, Any] = jsonable_encoder(clean)
    return encoded


def diff(old: dict[str, Any], new: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """Return only the changed keys as (before, after) — the 'minimal change summary'."""
    changed = [k for k in new if old.get(k) != new.get(k)]
    return {k: old.get(k) for k in changed}, {k: new.get(k) for k in changed}


def record(
    session: Session,
    *,
    entity: str,
    action: Action,
    record_id: uuid.UUID | None,
    actor_employee_id: uuid.UUID | None,
    actor_type: ActorType = "user",
    old: dict[str, Any] | None = None,
    new: dict[str, Any] | None = None,
    reason: str | None = None,
) -> AuditLog:
    schema_name, _, table_name = entity.partition(".")
    if not table_name:
        raise ValueError(f"entity must be 'schema.table', got {entity!r}")
    event = AuditLog(
        schema_name=schema_name,
        table_name=table_name,
        record_id=record_id,
        action=action,
        actor_employee_id=actor_employee_id,
        actor_type=actor_type,
        old_values=redact(old),
        new_values=redact(new),
        reason=reason,
        correlation_id=current_request_id(),
    )
    session.add(event)
    return event
