"""Record scope for quotations, orders and approval requests.

A sales document follows its customer account: it is in scope when the account is
(company, territory and its children, or account owner for `assigned_records`).
`assigned_records` also reaches documents the principal created themselves.
"""

from __future__ import annotations

import uuid

from sqlalchemy import ColumnElement, or_, select, true
from sqlalchemy.orm import InstrumentedAttribute, Session

from gbo_api.modules.crm import scoping as crm_scoping
from gbo_api.modules.crm.models import Organisation
from gbo_api.modules.identity.principal import Principal
from gbo_api.shared.errors import not_found


def document_filter(
    session: Session,
    principal: Principal,
    permission: str,
    organisation_id: InstrumentedAttribute[uuid.UUID],
    created_by: InstrumentedAttribute[uuid.UUID | None] | None = None,
) -> ColumnElement[bool]:
    scope = principal.scope_for(permission)
    if scope.company:
        return true()
    clauses: list[ColumnElement[bool]] = [
        organisation_id.in_(
            select(Organisation.id).where(
                crm_scoping.organisation_filter(session, principal, permission)
            )
        )
    ]
    if scope.assigned_only_for and created_by is not None:
        clauses.append(created_by == scope.assigned_only_for)
    return or_(*clauses)


def document_in_scope(
    session: Session,
    principal: Principal,
    permission: str,
    org: Organisation,
    created_by: uuid.UUID | None,
) -> bool:
    scope = principal.scope_for(permission)
    if scope.assigned_only_for and created_by == scope.assigned_only_for:
        return True
    return crm_scoping.organisation_in_scope(session, principal, permission, org)


def require_document(
    session: Session,
    principal: Principal,
    permission: str,
    org: Organisation,
    created_by: uuid.UUID | None,
    what: str,
) -> None:
    if not document_in_scope(session, principal, permission, org, created_by):
        raise not_found(f"{what} not found.")
