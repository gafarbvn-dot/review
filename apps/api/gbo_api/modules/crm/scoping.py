"""Record scopes for CRM data.

A lead is in scope when the principal holds the permission
  - company-wide, or
  - for a territory that is the lead's territory or one of its ancestors, or
  - as `assigned_records` and the lead is assigned to them.
An organisation is in scope by its sales territory or its account owner the same way.
Unassigned records without a territory are visible to company scope only.
"""

from __future__ import annotations

import uuid

from sqlalchemy import ColumnElement, false, or_, select, text, true
from sqlalchemy.orm import Session

from gbo_api.modules.crm.models import Lead, Organisation, OrganisationTerritory
from gbo_api.modules.identity.principal import Principal, Scope
from gbo_api.shared.errors import not_found


def territory_closure(session: Session, roots: frozenset[uuid.UUID]) -> set[uuid.UUID]:
    """The given territories and all of their descendants."""
    if not roots:
        return set()
    rows = session.execute(
        text(
            """
            WITH RECURSIVE tree AS (
                SELECT id FROM core.territories WHERE id = ANY(:roots)
                UNION
                SELECT t.id FROM core.territories t JOIN tree ON t.parent_id = tree.id
            )
            SELECT id FROM tree
            """
        ),
        {"roots": list(roots)},
    ).scalars()
    return set(rows)


def _scope(principal: Principal, permission: str) -> Scope:
    return principal.scope_for(permission)


def lead_filter(session: Session, principal: Principal, permission: str) -> ColumnElement[bool]:
    scope = _scope(principal, permission)
    if scope.company:
        return true()
    clauses: list[ColumnElement[bool]] = []
    territories = territory_closure(session, scope.territory_ids)
    if territories:
        clauses.append(Lead.territory_id.in_(territories))
    if scope.assigned_only_for:
        clauses.append(Lead.assigned_to == scope.assigned_only_for)
    return or_(*clauses) if clauses else false()


def organisation_filter(
    session: Session, principal: Principal, permission: str
) -> ColumnElement[bool]:
    scope = _scope(principal, permission)
    if scope.company:
        return true()
    clauses: list[ColumnElement[bool]] = []
    territories = territory_closure(session, scope.territory_ids)
    if territories:
        clauses.append(
            Organisation.id.in_(
                select(OrganisationTerritory.organisation_id).where(
                    OrganisationTerritory.territory_id.in_(territories)
                )
            )
        )
    if scope.assigned_only_for:
        clauses.append(Organisation.account_owner_id == scope.assigned_only_for)
    return or_(*clauses) if clauses else false()


def lead_in_scope(session: Session, principal: Principal, permission: str, lead: Lead) -> bool:
    scope = _scope(principal, permission)
    if scope.company:
        return True
    if scope.assigned_only_for and lead.assigned_to == scope.assigned_only_for:
        return True
    return lead.territory_id is not None and lead.territory_id in territory_closure(
        session, scope.territory_ids
    )


def organisation_in_scope(
    session: Session, principal: Principal, permission: str, org: Organisation
) -> bool:
    scope = _scope(principal, permission)
    if scope.company:
        return True
    if scope.assigned_only_for and org.account_owner_id == scope.assigned_only_for:
        return True
    territory = org.sales_territory_id
    return territory is not None and territory in territory_closure(session, scope.territory_ids)


def require_lead(session: Session, principal: Principal, permission: str, lead: Lead) -> None:
    # Out-of-scope records look exactly like missing ones: no existence oracle.
    if not lead_in_scope(session, principal, permission, lead):
        raise not_found("Lead not found.")


def require_organisation(
    session: Session, principal: Principal, permission: str, org: Organisation
) -> None:
    if not organisation_in_scope(session, principal, permission, org):
        raise not_found("Organisation not found.")
