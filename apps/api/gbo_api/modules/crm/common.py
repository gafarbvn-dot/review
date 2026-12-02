"""Helpers shared by the CRM services."""

from __future__ import annotations

import uuid
from collections.abc import Iterable

from sqlalchemy import Select, select
from sqlalchemy.orm import Session

from gbo_api.modules.crm.models import Territory
from gbo_api.modules.crm.schemas import EmployeeRef
from gbo_api.modules.identity.models import Employee, EmployeeRole, Permission, RolePermission
from gbo_api.shared.errors import ApiError


def employee_refs(
    session: Session, ids: Iterable[uuid.UUID | None]
) -> dict[uuid.UUID, EmployeeRef]:
    wanted = {i for i in ids if i is not None}
    if not wanted:
        return {}
    rows = session.scalars(select(Employee).where(Employee.id.in_(wanted)))
    return {
        e.id: EmployeeRef(id=e.id, full_name=e.full_name, employee_code=e.employee_code)
        for e in rows
    }


# Leads and accounts may only be owned by people who can work them (holders of
# crm.leads.manage), not by read-only roles such as auditors.
OWNER_PERMISSION = "crm.leads.manage"


def assignable_employees() -> Select[tuple[Employee]]:
    """Active employees who may own leads and customer accounts."""
    return select(Employee).where(
        Employee.employment_status == "active",
        Employee.id.in_(
            select(EmployeeRole.employee_id)
            .join(RolePermission, RolePermission.role_id == EmployeeRole.role_id)
            .join(Permission, Permission.id == RolePermission.permission_id)
            .where(Permission.code == OWNER_PERMISSION)
        ),
    )


def require_assignable_employee(session: Session, employee_id: uuid.UUID, field: str) -> None:
    found = session.scalar(
        assignable_employees().where(Employee.id == employee_id).with_only_columns(Employee.id)
    )
    if found is None:
        raise ApiError(
            422,
            "VALIDATION_ERROR",
            "Choose an active employee who works leads.",
            details={"field": field},
        )


def require_territory(
    session: Session, territory_id: uuid.UUID, field: str = "territory_id"
) -> None:
    territory = session.get(Territory, territory_id)
    if territory is None or not territory.is_active:
        raise ApiError(
            422, "VALIDATION_ERROR", "Unknown or inactive territory.", details={"field": field}
        )
