"""GET /me — who am I and what may I do (proposed addition to the OpenAPI)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter
from pydantic import BaseModel

from gbo_api.modules.identity.dependencies import CurrentPrincipal

router = APIRouter(tags=["Identity"])


class GrantOut(BaseModel):
    role: str
    permission: str
    scope_type: str
    scope_id: uuid.UUID | None


class MeOut(BaseModel):
    employee_id: uuid.UUID
    employee_code: str | None
    full_name: str
    auth_method: str
    mfa_verified: bool
    roles: list[str]
    permissions: list[str]
    grants: list[GrantOut]


@router.get("/me", response_model=MeOut, summary="Current employee, roles and permissions")
def me(principal: CurrentPrincipal) -> MeOut:
    return MeOut(
        employee_id=principal.employee_id,
        employee_code=principal.employee_code,
        full_name=principal.full_name,
        auth_method=principal.auth_method,
        mfa_verified=principal.mfa_verified,
        roles=sorted(principal.roles),
        permissions=sorted(principal.permissions),
        grants=[
            GrantOut(
                role=g.role, permission=g.permission, scope_type=g.scope_type, scope_id=g.scope_id
            )
            for g in sorted(principal.grants, key=lambda g: (g.role, g.permission))
        ],
    )
