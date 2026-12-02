from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, model_validator

from gbo_api.modules.identity.principal import SCOPED_BY_ID
from gbo_api.shared.pagination import PageMeta

EmploymentStatus = Literal["active", "inactive", "on_leave", "exited"]
ScopeType = Literal["company", "department", "territory", "facility", "assigned_records"]


class _Strict(BaseModel):
    # Reject unknown fields: protects against mass assignment.
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


def _check_idp_pair(issuer: str | None, subject: str | None) -> None:
    if (issuer is None) != (subject is None):
        raise ValueError("idp_issuer and idp_subject must be provided together.")


class EmployeeCreate(_Strict):
    full_name: str = Field(min_length=1, max_length=200)
    employee_code: str | None = Field(default=None, min_length=1, max_length=40)
    work_email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=30)
    department_id: uuid.UUID | None = None
    idp_issuer: str | None = Field(default=None, max_length=500)
    idp_subject: str | None = Field(default=None, max_length=255)

    @model_validator(mode="after")
    def _idp(self) -> EmployeeCreate:
        _check_idp_pair(self.idp_issuer, self.idp_subject)
        return self


class EmployeePatch(_Strict):
    full_name: str | None = Field(default=None, min_length=1, max_length=200)
    work_email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=30)
    department_id: uuid.UUID | None = None
    employment_status: EmploymentStatus | None = None
    idp_issuer: str | None = Field(default=None, max_length=500)
    idp_subject: str | None = Field(default=None, max_length=255)

    @model_validator(mode="after")
    def _validate(self) -> EmployeePatch:
        if not self.model_fields_set:
            raise ValueError("Provide at least one field to update.")
        if "full_name" in self.model_fields_set and self.full_name is None:
            raise ValueError("full_name cannot be null.")
        if "employment_status" in self.model_fields_set and self.employment_status is None:
            raise ValueError("employment_status cannot be null.")
        if {"idp_issuer", "idp_subject"} & self.model_fields_set:
            _check_idp_pair(self.idp_issuer, self.idp_subject)
        return self


class RoleAssignmentCreate(_Strict):
    role_code: str = Field(min_length=1, max_length=60)
    scope_type: ScopeType = "company"
    scope_id: uuid.UUID | None = None

    @model_validator(mode="after")
    def _scope(self) -> RoleAssignmentCreate:
        needs_id = self.scope_type in SCOPED_BY_ID
        if needs_id and self.scope_id is None:
            raise ValueError(f"scope_id is required for scope_type '{self.scope_type}'.")
        if not needs_id and self.scope_id is not None:
            raise ValueError(f"scope_id must be empty for scope_type '{self.scope_type}'.")
        return self


class RoleAssignmentOut(BaseModel):
    id: uuid.UUID
    role_code: str
    role_name: str
    scope_type: str
    scope_id: uuid.UUID | None
    granted_at: datetime
    granted_by: uuid.UUID | None


class EmployeeOut(BaseModel):
    id: uuid.UUID
    employee_code: str | None
    full_name: str
    work_email: str | None
    phone: str | None
    department_id: uuid.UUID | None
    employment_status: str
    idp_issuer: str | None
    idp_subject: str | None
    row_version: int
    created_at: datetime
    updated_at: datetime
    role_assignments: list[RoleAssignmentOut]


class EmployeePage(BaseModel):
    items: list[EmployeeOut]
    meta: PageMeta


class RoleOut(BaseModel):
    id: uuid.UUID
    code: str
    name: str
    description: str | None
    is_active: bool
    permissions: list[str]


class RoleList(BaseModel):
    items: list[RoleOut]


class ScopeTarget(BaseModel):
    id: uuid.UUID
    name: str
    kind: str | None
    parent_id: uuid.UUID | None
    is_active: bool


class ScopeTargets(BaseModel):
    """Records a role grant can be limited to, for the admin scope picker."""

    departments: list[ScopeTarget]
    territories: list[ScopeTarget]
    facilities: list[ScopeTarget]
