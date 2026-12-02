"""DEVELOPMENT-ONLY seed data.

Creates fictional employees for local development with GBO_AUTH_MODE=dev.
These are NOT real GBO staff. The script refuses to run unless GBO_ENV is
'development' or 'test'.

    GBO_ENV=development GBO_DATABASE_URL=... uv run python database/seed/dev_seed.py
"""

from __future__ import annotations

import os
import sys

import sqlalchemy as sa

DEV_EMPLOYEES = (
    # (employee_code, full_name, role_code, scope_type)
    ("DEV-ADMIN", "Dev Admin (fictional)", "super_admin", "company"),
    ("DEV-AUDITOR", "Dev Auditor (fictional)", "auditor", "company"),
    ("DEV-SALESMGR", "Dev Sales Manager (fictional)", "sales_manager", "company"),
    # A sales executive sees only the leads and accounts assigned to them.
    ("DEV-SALES", "Dev Sales Executive (fictional)", "sales_executive", "assigned_records"),
)


def main() -> int:
    env = os.environ.get("GBO_ENV", "production")
    if env not in ("development", "test"):
        print(f"Refusing to seed development data when GBO_ENV={env!r}.", file=sys.stderr)
        return 1
    url = os.environ.get("GBO_DATABASE_URL")
    if not url:
        print("Set GBO_DATABASE_URL.", file=sys.stderr)
        return 1

    engine = sa.create_engine(url)
    with engine.begin() as conn:
        for code, name, role, scope in DEV_EMPLOYEES:
            employee_id = conn.execute(
                sa.text(
                    "INSERT INTO core.employees (employee_code, full_name) VALUES (:code, :name) "
                    "ON CONFLICT (employee_code) DO UPDATE SET full_name = EXCLUDED.full_name "
                    "RETURNING id"
                ),
                {"code": code, "name": name},
            ).scalar_one()
            conn.execute(
                sa.text(
                    "INSERT INTO security.employee_roles (employee_id, role_id, scope_type) "
                    "SELECT :eid, r.id, :scope FROM security.roles r WHERE r.code = :role "
                    "ON CONFLICT DO NOTHING"
                ),
                {"eid": employee_id, "role": role, "scope": scope},
            )
            print(f"seeded {code} ({role}, {scope})")
    engine.dispose()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
