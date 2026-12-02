"""Employee and role-assignment administration. Every change is audited in-transaction."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import func, or_, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload
from sqlalchemy.orm.exc import StaleDataError

from gbo_api.modules.admin.schemas import (
    EmployeeCreate,
    EmployeeOut,
    EmployeePatch,
    RoleAssignmentCreate,
    RoleAssignmentOut,
    ScopeTarget,
    ScopeTargets,
)
from gbo_api.modules.audit import service as audit
from gbo_api.modules.identity.models import Employee, EmployeeRole, Role
from gbo_api.modules.identity.principal import COMPANY, Principal
from gbo_api.shared.concurrency import check_if_match
from gbo_api.shared.errors import ApiError, conflict, forbidden, not_found
from gbo_api.shared.pagination import PageParams

SUPER_ADMIN = "super_admin"
_AUDITED_FIELDS = (
    "employee_code",
    "full_name",
    "work_email",
    "phone",
    "department_id",
    "employment_status",
    "idp_issuer",
    "idp_subject",
)
_SCOPE_TABLES = {
    "department": "core.departments",
    "territory": "core.territories",
    "facility": "inventory.facilities",
}


def _snapshot(employee: Employee) -> dict[str, Any]:
    return {field: getattr(employee, field) for field in _AUDITED_FIELDS}


def to_out(employee: Employee) -> EmployeeOut:
    return EmployeeOut(
        id=employee.id,
        employee_code=employee.employee_code,
        full_name=employee.full_name,
        work_email=employee.work_email,
        phone=employee.phone,
        department_id=employee.department_id,
        employment_status=employee.employment_status,
        idp_issuer=employee.idp_issuer,
        idp_subject=employee.idp_subject,
        row_version=employee.row_version,
        created_at=employee.created_at,
        updated_at=employee.updated_at,
        role_assignments=[assignment_out(a) for a in employee.role_assignments],
    )


def assignment_out(assignment: EmployeeRole) -> RoleAssignmentOut:
    return RoleAssignmentOut(
        id=assignment.id,
        role_code=assignment.role.code,
        role_name=assignment.role.name,
        scope_type=assignment.scope_type,
        scope_id=assignment.scope_id,
        granted_at=assignment.granted_at,
        granted_by=assignment.granted_by,
    )


def get_employee(session: Session, employee_id: uuid.UUID) -> Employee:
    employee = session.scalars(
        select(Employee)
        .where(Employee.id == employee_id)
        .options(selectinload(Employee.role_assignments))
    ).first()
    if employee is None:
        raise not_found("Employee not found.")
    return employee


def list_employees(
    session: Session, page: PageParams, *, q: str | None, status: str | None
) -> tuple[list[Employee], int]:
    conditions = []
    if q:
        pattern = f"%{q.replace('%', r'\%').replace('_', r'\_')}%"
        conditions.append(
            or_(
                Employee.full_name.ilike(pattern),
                Employee.employee_code.ilike(pattern),
                Employee.work_email.ilike(pattern),
            )
        )
    if status:
        conditions.append(Employee.employment_status == status)
    total = session.scalar(select(func.count()).select_from(Employee).where(*conditions)) or 0
    rows = session.scalars(
        select(Employee)
        .where(*conditions)
        .options(selectinload(Employee.role_assignments))
        .order_by(Employee.full_name, Employee.id)
        .offset(page.offset)
        .limit(page.page_size)
    ).all()
    return list(rows), total


def _ensure_unique(session: Session, employee: Employee) -> None:
    checks = []
    if employee.employee_code:
        checks.append(("employee_code", Employee.employee_code == employee.employee_code))
    if employee.work_email:
        checks.append(("work_email", Employee.work_email == employee.work_email))
    if employee.idp_subject:
        checks.append(
            (
                "idp_subject",
                (Employee.idp_issuer == employee.idp_issuer)
                & (Employee.idp_subject == employee.idp_subject),
            )
        )
    for field, condition in checks:
        with session.no_autoflush:  # check before the pending change is written
            clash = session.scalars(
                select(Employee.id).where(condition, Employee.id != employee.id)
            ).first()
        if clash is not None:
            raise conflict(
                f"Another employee already has this {field}.",
                "DUPLICATE_EMPLOYEE",
                {"field": field, "existing_employee_id": str(clash)},
            )


def _flush(session: Session) -> None:
    try:
        session.flush()
    except IntegrityError as exc:
        raise conflict(
            "This change conflicts with an existing record.", "DUPLICATE_EMPLOYEE"
        ) from exc
    except StaleDataError as exc:
        raise ApiError(
            412, "PRECONDITION_FAILED", "This record was changed by someone else. Reload it."
        ) from exc


def create_employee(session: Session, principal: Principal, data: EmployeeCreate) -> Employee:
    employee = Employee(
        full_name=data.full_name,
        employee_code=data.employee_code,
        work_email=str(data.work_email) if data.work_email else None,
        phone=data.phone,
        department_id=data.department_id,
        idp_issuer=data.idp_issuer,
        idp_subject=data.idp_subject,
    )
    if data.department_id:
        _require_scope_target(session, "department", data.department_id)
    _ensure_unique(session, employee)
    session.add(employee)
    _flush(session)
    audit.record(
        session,
        entity="core.employees",
        action="insert",
        record_id=employee.id,
        actor_employee_id=principal.employee_id,
        new=_snapshot(employee),
    )
    return employee


def update_employee(
    session: Session,
    principal: Principal,
    employee_id: uuid.UUID,
    data: EmployeePatch,
    if_match: str | None,
) -> Employee:
    employee = get_employee(session, employee_id)
    check_if_match(if_match, employee.row_version)
    before = _snapshot(employee)

    changes = data.model_dump(include=data.model_fields_set)
    if "work_email" in changes and changes["work_email"] is not None:
        changes["work_email"] = str(changes["work_email"])
    if (
        changes.get("employment_status", "active") != "active"
        and employee.id == principal.employee_id
    ):
        raise conflict("You cannot deactivate your own account.", "SELF_DEACTIVATION")
    if changes.get("department_id"):
        _require_scope_target(session, "department", changes["department_id"])
    for field, value in changes.items():
        setattr(employee, field, value)

    _ensure_unique(session, employee)
    old, new = audit.diff(before, _snapshot(employee))
    if new:
        _flush(session)
        audit.record(
            session,
            entity="core.employees",
            action="status_change" if set(new) == {"employment_status"} else "update",
            record_id=employee.id,
            actor_employee_id=principal.employee_id,
            old=old,
            new=new,
        )
    return employee


def _require_scope_target(session: Session, scope_type: str, scope_id: uuid.UUID) -> None:
    table = _SCOPE_TABLES[scope_type]
    exists = session.execute(
        text(f"SELECT 1 FROM {table} WHERE id = :id"),  # noqa: S608 - table from fixed allowlist
        {"id": scope_id},
    ).first()
    if exists is None:
        raise ApiError(
            422,
            "VALIDATION_ERROR",
            f"No {scope_type} exists with id {scope_id}.",
            details={"field": "scope_id"},
        )


def assign_role(
    session: Session, principal: Principal, employee_id: uuid.UUID, data: RoleAssignmentCreate
) -> EmployeeRole:
    employee = get_employee(session, employee_id)
    role = session.scalars(select(Role).where(Role.code == data.role_code)).first()
    if role is None or not role.is_active:
        raise ApiError(
            422,
            "VALIDATION_ERROR",
            f"Unknown or inactive role '{data.role_code}'.",
            details={"field": "role_code"},
        )
    if role.code == SUPER_ADMIN and SUPER_ADMIN not in principal.roles:
        raise forbidden(
            "Only a Super Admin can grant the Super Admin role.", "PRIVILEGE_ESCALATION"
        )
    if data.scope_id is not None:
        _require_scope_target(session, data.scope_type, data.scope_id)

    duplicate = session.scalars(
        select(EmployeeRole.id).where(
            EmployeeRole.employee_id == employee.id,
            EmployeeRole.role_id == role.id,
            EmployeeRole.scope_type == data.scope_type,
            EmployeeRole.scope_id.is_(None)
            if data.scope_id is None
            else EmployeeRole.scope_id == data.scope_id,
        )
    ).first()
    if duplicate is not None:
        raise conflict(
            "The employee already has this role with this scope.",
            "DUPLICATE_GRANT",
            {"assignment_id": str(duplicate)},
        )

    assignment = EmployeeRole(
        employee_id=employee.id,
        role_id=role.id,
        scope_type=data.scope_type,
        scope_id=data.scope_id,
        granted_by=principal.employee_id,
    )
    session.add(assignment)
    try:
        session.flush()
    except IntegrityError as exc:
        raise conflict(
            "The employee already has this role with this scope.", "DUPLICATE_GRANT"
        ) from exc
    session.refresh(assignment)
    audit.record(
        session,
        entity="security.employee_roles",
        action="insert",
        record_id=assignment.id,
        actor_employee_id=principal.employee_id,
        new={
            "employee_id": employee.id,
            "role": role.code,
            "scope_type": data.scope_type,
            "scope_id": data.scope_id,
        },
    )
    return assignment


def revoke_role(
    session: Session, principal: Principal, employee_id: uuid.UUID, assignment_id: uuid.UUID
) -> None:
    assignment = session.scalars(
        select(EmployeeRole)
        .where(EmployeeRole.id == assignment_id)
        .with_for_update(of=EmployeeRole)
    ).first()
    if assignment is None or assignment.employee_id != employee_id:
        raise not_found("Role assignment not found.")
    role_code = assignment.role.code
    if role_code == SUPER_ADMIN:
        if SUPER_ADMIN not in principal.roles:
            raise forbidden(
                "Only a Super Admin can revoke the Super Admin role.", "PRIVILEGE_ESCALATION"
            )
        if assignment.scope_type == COMPANY:
            # Lock all super-admin grants so two concurrent revokes cannot both pass this check.
            remaining = session.execute(
                text(
                    """
                    SELECT er.id FROM security.employee_roles er
                    JOIN security.roles r ON r.id = er.role_id
                    JOIN core.employees e ON e.id = er.employee_id
                    WHERE r.code = :code AND er.scope_type = 'company'
                      AND e.employment_status = 'active' AND er.id <> :id
                    FOR UPDATE OF er
                    """
                ),
                {"code": SUPER_ADMIN, "id": assignment.id},
            ).all()
            if not remaining:
                raise conflict(
                    "This is the last active company-wide Super Admin; grant another first.",
                    "LAST_SUPER_ADMIN",
                )
    old = {
        "employee_id": assignment.employee_id,
        "role": role_code,
        "scope_type": assignment.scope_type,
        "scope_id": assignment.scope_id,
    }
    session.delete(assignment)
    session.flush()
    audit.record(
        session,
        entity="security.employee_roles",
        action="delete",
        record_id=assignment_id,
        actor_employee_id=principal.employee_id,
        old=old,
    )


def list_roles(session: Session) -> list[Role]:
    return list(
        session.scalars(
            select(Role).options(selectinload(Role.permissions)).order_by(Role.name)
        ).all()
    )


_SCOPE_TARGET_QUERIES = {
    "departments": "SELECT id, name, NULL AS kind, NULL::uuid AS parent_id, is_active "
    "FROM core.departments ORDER BY name",
    "territories": "SELECT id, name, territory_type AS kind, parent_id, is_active "
    "FROM core.territories ORDER BY name",
    "facilities": "SELECT id, facility_name AS name, facility_type AS kind, NULL::uuid AS parent_id, "
    "is_active FROM inventory.facilities ORDER BY facility_name",
}


def scope_targets(session: Session) -> ScopeTargets:
    found: dict[str, list[ScopeTarget]] = {}
    for key, sql in _SCOPE_TARGET_QUERIES.items():
        rows = session.execute(text(sql)).mappings()
        found[key] = [ScopeTarget(**row) for row in rows]
    return ScopeTargets(**found)
