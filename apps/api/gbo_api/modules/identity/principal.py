"""The authenticated principal and record-scope evaluation.

A grant is (permission, scope_type, scope_id). Scope types:
  company           - all records
  department        - records belonging to that department
  territory         - records in that territory
  facility          - records at that facility
  assigned_records  - records owned by / assigned to the principal
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field

COMPANY = "company"
DEPARTMENT = "department"
TERRITORY = "territory"
FACILITY = "facility"
ASSIGNED = "assigned_records"
SCOPE_TYPES = (COMPANY, DEPARTMENT, TERRITORY, FACILITY, ASSIGNED)
SCOPED_BY_ID = (DEPARTMENT, TERRITORY, FACILITY)


@dataclass(frozen=True)
class Grant:
    role: str
    permission: str
    scope_type: str
    scope_id: uuid.UUID | None


@dataclass(frozen=True)
class Scope:
    """The union of all record scopes a principal holds for one permission."""

    company: bool = False
    department_ids: frozenset[uuid.UUID] = frozenset()
    territory_ids: frozenset[uuid.UUID] = frozenset()
    facility_ids: frozenset[uuid.UUID] = frozenset()
    assigned_only_for: uuid.UUID | None = None

    @property
    def is_empty(self) -> bool:
        return not (
            self.company
            or self.department_ids
            or self.territory_ids
            or self.facility_ids
            or self.assigned_only_for
        )

    def allows(
        self,
        *,
        department_id: uuid.UUID | None = None,
        territory_id: uuid.UUID | None = None,
        facility_id: uuid.UUID | None = None,
        owner_employee_id: uuid.UUID | None = None,
    ) -> bool:
        if self.company:
            return True
        if department_id is not None and department_id in self.department_ids:
            return True
        if territory_id is not None and territory_id in self.territory_ids:
            return True
        if facility_id is not None and facility_id in self.facility_ids:
            return True
        return (
            self.assigned_only_for is not None
            and owner_employee_id is not None
            and owner_employee_id == self.assigned_only_for
        )


@dataclass(frozen=True)
class Principal:
    employee_id: uuid.UUID
    employee_code: str | None
    full_name: str
    auth_method: str  # "oidc" | "dev"
    roles: frozenset[str]
    grants: tuple[Grant, ...] = field(default_factory=tuple)
    mfa_verified: bool = False

    @property
    def permissions(self) -> frozenset[str]:
        return frozenset(g.permission for g in self.grants)

    def has_permission(self, permission: str) -> bool:
        return any(g.permission == permission for g in self.grants)

    def scope_for(self, permission: str) -> Scope:
        relevant = [g for g in self.grants if g.permission == permission]
        return Scope(
            company=any(g.scope_type == COMPANY for g in relevant),
            department_ids=frozenset(
                g.scope_id for g in relevant if g.scope_type == DEPARTMENT and g.scope_id
            ),
            territory_ids=frozenset(
                g.scope_id for g in relevant if g.scope_type == TERRITORY and g.scope_id
            ),
            facility_ids=frozenset(
                g.scope_id for g in relevant if g.scope_type == FACILITY and g.scope_id
            ),
            assigned_only_for=(
                self.employee_id if any(g.scope_type == ASSIGNED for g in relevant) else None
            ),
        )

    def has_company_scope(self, permission: str) -> bool:
        return self.scope_for(permission).company

    @property
    def principal_key(self) -> str:
        return f"employee:{self.employee_id}"
