"""Employee and role administration (proposed OpenAPI additions — docs/api/openapi-changes.md)."""

from __future__ import annotations

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.responses import JSONResponse

from gbo_api.modules.admin import service
from gbo_api.modules.admin.schemas import (
    EmployeeCreate,
    EmployeeOut,
    EmployeePage,
    EmployeePatch,
    RoleAssignmentCreate,
    RoleAssignmentOut,
    RoleList,
    RoleOut,
    ScopeTargets,
)
from gbo_api.modules.identity.dependencies import require_permission
from gbo_api.modules.identity.principal import Principal
from gbo_api.shared.concurrency import IfMatchHeader, etag
from gbo_api.shared.database import DbSession
from gbo_api.shared.idempotency import IdempotencyKeyHeader, run_idempotent
from gbo_api.shared.pagination import Pagination

router = APIRouter(prefix="/admin", tags=["Administration"])

ReadEmployees = Annotated[
    Principal, Depends(require_permission("admin.employees.read", company_wide=True))
]
ManageEmployees = Annotated[
    Principal, Depends(require_permission("admin.employees.manage", company_wide=True))
]
ReadRoles = Annotated[Principal, Depends(require_permission("admin.roles.read", company_wide=True))]
AssignRoles = Annotated[
    Principal, Depends(require_permission("admin.roles.assign", company_wide=True))
]

_IDEMPOTENT: dict[int | str, dict[str, Any]] = {
    409: {"description": "Conflict or Idempotency-Key reused for a different request."}
}


@router.get(
    "/scope-targets",
    response_model=ScopeTargets,
    summary="Departments, territories and facilities a role grant can be limited to",
)
def list_scope_targets(session: DbSession, _: ReadEmployees) -> ScopeTargets:
    return service.scope_targets(session)


@router.get("/roles", response_model=RoleList, summary="List roles and their permissions")
def list_roles(session: DbSession, _: ReadRoles) -> RoleList:
    return RoleList(
        items=[
            RoleOut(
                id=r.id,
                code=r.code,
                name=r.name,
                description=r.description,
                is_active=r.is_active,
                permissions=[p.code for p in r.permissions],
            )
            for r in service.list_roles(session)
        ]
    )


@router.get("/employees", response_model=EmployeePage, summary="Search employees")
def list_employees(
    session: DbSession,
    page: Pagination,
    _: ReadEmployees,
    q: Annotated[str | None, Query(max_length=200)] = None,
    status: Annotated[str | None, Query(max_length=20)] = None,
) -> EmployeePage:
    rows, total = service.list_employees(session, page, q=q, status=status)
    return EmployeePage(items=[service.to_out(e) for e in rows], meta=page.meta(total))


@router.post(
    "/employees",
    status_code=201,
    response_model=EmployeeOut,
    responses=_IDEMPOTENT,
    summary="Create an employee record (optionally linked to an identity-provider subject)",
)
def create_employee(
    request: Request,
    body: EmployeeCreate,
    session: DbSession,
    principal: ManageEmployees,
    idempotency_key: IdempotencyKeyHeader,
) -> JSONResponse:
    def operation() -> tuple[int, Any, dict[str, str]]:
        employee = service.create_employee(session, principal, body)
        return (
            201,
            service.to_out(employee),
            {
                "ETag": etag(employee.row_version),
                "Location": f"/api/v1/admin/employees/{employee.id}",
            },
        )

    return run_idempotent(
        session,
        principal_key=principal.principal_key,
        key=idempotency_key,
        method="POST",
        path=request.url.path,
        body=body,
        ttl_hours=request.app.state.settings.idempotency_ttl_hours,
        operation=operation,
    )


@router.get("/employees/{employee_id}", response_model=EmployeeOut, summary="Get an employee")
def get_employee(
    employee_id: uuid.UUID, session: DbSession, response: Response, _: ReadEmployees
) -> EmployeeOut:
    employee = service.get_employee(session, employee_id)
    response.headers["ETag"] = etag(employee.row_version)
    return service.to_out(employee)


@router.patch(
    "/employees/{employee_id}",
    response_model=EmployeeOut,
    responses={412: {"description": "Record changed since it was read (If-Match mismatch)."}},
    summary="Update an employee",
)
def update_employee(
    employee_id: uuid.UUID,
    body: EmployeePatch,
    session: DbSession,
    response: Response,
    principal: ManageEmployees,
    if_match: IfMatchHeader = None,
) -> EmployeeOut:
    employee = service.update_employee(session, principal, employee_id, body, if_match)
    session.commit()
    response.headers["ETag"] = etag(employee.row_version)
    return service.to_out(employee)


@router.post(
    "/employees/{employee_id}/role-assignments",
    status_code=201,
    response_model=RoleAssignmentOut,
    responses=_IDEMPOTENT,
    summary="Grant a role to an employee with a record scope",
)
def assign_role(
    request: Request,
    employee_id: uuid.UUID,
    body: RoleAssignmentCreate,
    session: DbSession,
    principal: AssignRoles,
    idempotency_key: IdempotencyKeyHeader,
) -> JSONResponse:
    def operation() -> tuple[int, Any, dict[str, str]]:
        assignment = service.assign_role(session, principal, employee_id, body)
        return 201, service.assignment_out(assignment), {}

    return run_idempotent(
        session,
        principal_key=principal.principal_key,
        key=idempotency_key,
        method="POST",
        path=request.url.path,
        body=body,
        ttl_hours=request.app.state.settings.idempotency_ttl_hours,
        operation=operation,
    )


@router.delete(
    "/employees/{employee_id}/role-assignments/{assignment_id}",
    status_code=204,
    summary="Revoke a role assignment",
)
def revoke_role(
    employee_id: uuid.UUID,
    assignment_id: uuid.UUID,
    session: DbSession,
    principal: AssignRoles,
) -> Response:
    service.revoke_role(session, principal, employee_id, assignment_id)
    session.commit()
    return Response(status_code=204)
