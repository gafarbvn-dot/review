"""ORM mappings for the identity tables (core.employees, security.*).

Only columns this module uses are mapped; the table definitions live in migrations.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, FetchedValue, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from gbo_api.shared.database import Base


class Department(Base):
    __tablename__ = "departments"
    __table_args__ = {"schema": "core"}  # noqa: RUF012

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    code: Mapped[str] = mapped_column(Text)
    name: Mapped[str] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, server_default="true")


class Employee(Base):
    __tablename__ = "employees"
    __table_args__ = {"schema": "core"}  # noqa: RUF012

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    employee_code: Mapped[str | None] = mapped_column(Text)
    full_name: Mapped[str] = mapped_column(Text)
    work_email: Mapped[str | None] = mapped_column(Text)
    phone: Mapped[str | None] = mapped_column(Text)
    department_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("core.departments.id"))
    employment_status: Mapped[str] = mapped_column(Text, server_default="active")
    idp_issuer: Mapped[str | None] = mapped_column(Text)
    idp_subject: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), server_onupdate=FetchedValue()
    )
    row_version: Mapped[int] = mapped_column(Integer, nullable=False)

    role_assignments: Mapped[list[EmployeeRole]] = relationship(
        back_populates="employee",
        foreign_keys="EmployeeRole.employee_id",
        order_by="EmployeeRole.granted_at",
    )

    __mapper_args__ = {"version_id_col": row_version, "eager_defaults": True}  # noqa: RUF012


class Role(Base):
    __tablename__ = "roles"
    __table_args__ = {"schema": "security"}  # noqa: RUF012

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    code: Mapped[str] = mapped_column(Text)
    name: Mapped[str] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, server_default="true")

    permissions: Mapped[list[Permission]] = relationship(
        secondary="security.role_permissions", order_by="Permission.code"
    )


class Permission(Base):
    __tablename__ = "permissions"
    __table_args__ = {"schema": "security"}  # noqa: RUF012

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    code: Mapped[str] = mapped_column(Text)
    description: Mapped[str] = mapped_column(Text)


class RolePermission(Base):
    __tablename__ = "role_permissions"
    __table_args__ = {"schema": "security"}  # noqa: RUF012

    role_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("security.roles.id"), primary_key=True)
    permission_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("security.permissions.id"), primary_key=True
    )


class EmployeeRole(Base):
    __tablename__ = "employee_roles"
    __table_args__ = {"schema": "security"}  # noqa: RUF012

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    employee_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("core.employees.id"))
    role_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("security.roles.id"))
    scope_type: Mapped[str] = mapped_column(String)
    scope_id: Mapped[uuid.UUID | None] = mapped_column()
    granted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    granted_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("core.employees.id"))

    employee: Mapped[Employee] = relationship(
        back_populates="role_assignments", foreign_keys=[employee_id]
    )
    role: Mapped[Role] = relationship(lazy="joined", innerjoin=True)

    __mapper_args__ = {"eager_defaults": True}  # noqa: RUF012
