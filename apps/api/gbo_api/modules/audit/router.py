"""GET /admin/audit-events (OpenAPI v1.0, Administration)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import func, select

from gbo_api.modules.audit.models import AuditLog
from gbo_api.modules.identity.dependencies import require_permission
from gbo_api.modules.identity.principal import Principal
from gbo_api.shared.database import DbSession
from gbo_api.shared.errors import ApiError
from gbo_api.shared.pagination import PageMeta, Pagination

router = APIRouter(tags=["Administration"])


class AuditEventOut(BaseModel):
    id: uuid.UUID
    actor_id: uuid.UUID | None
    actor_type: str
    action: str
    entity_type: str
    entity_id: uuid.UUID | None
    occurred_at: datetime
    request_id: str | None
    reason: str | None
    change_summary: dict[str, Any]


class AuditEventPage(BaseModel):
    items: list[AuditEventOut]
    meta: PageMeta


def _to_out(row: AuditLog) -> AuditEventOut:
    return AuditEventOut(
        id=row.event_id,
        actor_id=row.actor_employee_id,
        actor_type=row.actor_type,
        action=row.action,
        entity_type=f"{row.schema_name}.{row.table_name}",
        entity_id=row.record_id,
        occurred_at=row.occurred_at,
        request_id=str(row.correlation_id) if row.correlation_id else None,
        reason=row.reason,
        change_summary={"before": row.old_values, "after": row.new_values},
    )


@router.get(
    "/admin/audit-events",
    response_model=AuditEventPage,
    summary="Search audit events",
    description="Restricted to authorised administrators/auditors. Audit records are append-only.",
)
def search_audit_events(
    session: DbSession,
    page: Pagination,
    _: Annotated[Principal, Depends(require_permission("audit.read", company_wide=True))],
    actor_id: Annotated[uuid.UUID | None, Query()] = None,
    entity_type: Annotated[
        str | None, Query(description="schema.table, e.g. core.employees", max_length=200)
    ] = None,
    entity_id: Annotated[uuid.UUID | None, Query()] = None,
    action: Annotated[str | None, Query(max_length=40)] = None,
) -> AuditEventPage:
    conditions = []
    if actor_id:
        conditions.append(AuditLog.actor_employee_id == actor_id)
    if entity_type:
        schema_name, _sep, table_name = entity_type.partition(".")
        if not table_name:
            raise ApiError(422, "VALIDATION_ERROR", "entity_type must be 'schema.table'.")
        conditions += [AuditLog.schema_name == schema_name, AuditLog.table_name == table_name]
    if entity_id:
        conditions.append(AuditLog.record_id == entity_id)
    if action:
        conditions.append(AuditLog.action == action)

    total = session.scalar(select(func.count()).select_from(AuditLog).where(*conditions)) or 0
    rows = session.scalars(
        select(AuditLog)
        .where(*conditions)
        .order_by(AuditLog.id.desc())
        .offset(page.offset)
        .limit(page.page_size)
    ).all()
    return AuditEventPage(items=[_to_out(r) for r in rows], meta=page.meta(total))
