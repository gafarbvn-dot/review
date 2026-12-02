"""Reference data: proposed roles and phase-1 permissions.

Role list comes from the build prompt section 7 ("suggested roles, to be confirmed
by GBO"). The role -> permission grants are a DRAFT matrix documented in
docs/role-permission-matrix.md and must be confirmed by GBO before pilot.
No employees are created here.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-02
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ROLES: tuple[tuple[str, str, str], ...] = (
    ("super_admin", "Super Admin", "System configuration and user/role administration"),
    ("executive", "Executive", "Cross-functional dashboards and approved business records"),
    ("sales_manager", "Sales Manager", "Sales team, customer accounts, pricing approvals"),
    ("sales_executive", "Sales Executive", "Assigned leads, customers, quotations and orders"),
    ("dispatch_logistics", "Dispatch / Logistics", "Dispatches, shipments, tracking, POD, claims"),
    ("warehouse_operator", "Warehouse Operator", "Stock, batches, reservations, movements"),
    ("production_manager", "Production Manager", "Production plans, BOMs, output batches, QC"),
    ("finance", "Finance", "Tally sync, receivables snapshots, reconciliation"),
    ("agronomist", "Agronomist", "Farmer cases, farms and recommendations"),
    ("technical_reviewer", "Technical Reviewer", "Review and approve technical recommendations"),
    ("export_manager", "Export Manager", "Export customers, orders and shipments"),
    ("auditor", "Auditor", "Read-only audit and permitted business records"),
)

MODULE_VIEWS = (
    "command_centre.view",
    "crm.view",
    "sales.view",
    "products.view",
    "inventory.view",
    "manufacturing.view",
    "logistics.view",
    "finance.view",
    "agronomy.view",
    "reports.view",
)

PERMISSIONS: tuple[tuple[str, str], ...] = (
    ("command_centre.view", "Open the Command Centre module"),
    ("crm.view", "Open the CRM & Customers module"),
    ("sales.view", "Open the Sales & Orders module"),
    ("products.view", "Open the Products & Pricing module"),
    ("inventory.view", "Open the Inventory module"),
    ("manufacturing.view", "Open the Manufacturing module"),
    ("logistics.view", "Open the Dispatch & Logistics module"),
    ("finance.view", "Open the Finance & Tally module"),
    ("agronomy.view", "Open the Agronomy Support module"),
    ("reports.view", "Open the Reports module"),
    ("admin.view", "Open the Administration module"),
    ("admin.employees.read", "View employees and their role assignments"),
    ("admin.employees.manage", "Create and update employee records and identity links"),
    ("admin.roles.read", "View roles and permissions"),
    ("admin.roles.assign", "Grant and revoke employee roles"),
    ("audit.read", "Search the audit log"),
)

GRANTS: dict[str, tuple[str, ...]] = {
    "super_admin": tuple(code for code, _ in PERMISSIONS),
    "executive": MODULE_VIEWS,
    "sales_manager": (
        "command_centre.view",
        "crm.view",
        "sales.view",
        "products.view",
        "inventory.view",
        "logistics.view",
        "reports.view",
    ),
    "sales_executive": ("crm.view", "sales.view", "products.view", "inventory.view"),
    "dispatch_logistics": ("sales.view", "inventory.view", "logistics.view"),
    "warehouse_operator": ("inventory.view", "logistics.view", "products.view"),
    "production_manager": ("manufacturing.view", "inventory.view", "products.view"),
    "finance": ("command_centre.view", "finance.view", "sales.view", "reports.view"),
    "agronomist": ("agronomy.view", "crm.view", "products.view"),
    "technical_reviewer": ("agronomy.view", "products.view", "manufacturing.view"),
    "export_manager": ("crm.view", "sales.view", "logistics.view", "products.view"),
    "auditor": (
        *MODULE_VIEWS,
        "admin.view",
        "admin.employees.read",
        "admin.roles.read",
        "audit.read",
    ),
}


def upgrade() -> None:
    bind = op.get_bind()
    for code, name, description in ROLES:
        bind.execute(
            sa.text(
                "INSERT INTO security.roles (code, name, description) "
                "VALUES (:code, :name, :description) ON CONFLICT (code) DO NOTHING"
            ),
            {"code": code, "name": name, "description": description},
        )
    for code, description in PERMISSIONS:
        bind.execute(
            sa.text(
                "INSERT INTO security.permissions (code, description) "
                "VALUES (:code, :description) ON CONFLICT (code) DO NOTHING"
            ),
            {"code": code, "description": description},
        )
    for role, permissions in GRANTS.items():
        for permission in permissions:
            bind.execute(
                sa.text(
                    "INSERT INTO security.role_permissions (role_id, permission_id) "
                    "SELECT r.id, p.id FROM security.roles r, security.permissions p "
                    "WHERE r.code = :role AND p.code = :permission "
                    "ON CONFLICT DO NOTHING"
                ),
                {"role": role, "permission": permission},
            )


def downgrade() -> None:
    bind = op.get_bind()
    bind.execute(
        sa.text("DELETE FROM security.roles WHERE code = ANY(:codes)"),
        {"codes": [code for code, _, _ in ROLES]},
    )
    bind.execute(
        sa.text("DELETE FROM security.permissions WHERE code = ANY(:codes)"),
        {"codes": [code for code, _ in PERMISSIONS]},
    )
