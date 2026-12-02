"""Baseline: supplied GBO-IP PostgreSQL physical schema v1.0, applied unchanged.

The SQL lives in database/baseline/ and is checksum-verified so the baseline
cannot drift silently. All corrections are made in later migrations
(see docs/spec-review.md section 8 and docs/decisions/0002-*.md).

Revision ID: 0001
Revises:
Create Date: 2026-12-02
"""

import hashlib
from collections.abc import Sequence
from pathlib import Path

from alembic import op

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

BASELINE = (
    Path(__file__).resolve().parents[2] / "baseline" / "GBO_IP_PostgreSQL_Physical_Database_v1.sql"
)
BASELINE_SHA256 = "6a6b478349f8731d637139c07e91f61f52f6764447581199063579c655d13fa3"

SCHEMAS = (
    "intelligence",
    "agronomy",
    "integration",
    "finance",
    "logistics",
    "manufacturing",
    "inventory",
    "products",
    "sales",
    "crm",
    "security",
    "core",
)


def _baseline_sql() -> str:
    raw = BASELINE.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if digest != BASELINE_SHA256:
        raise RuntimeError(
            f"Baseline SQL checksum mismatch ({digest}). The supplied v1 schema must not be "
            "edited; make changes in a new migration."
        )
    # Alembic owns the transaction, so drop the script's own BEGIN/COMMIT lines.
    lines = [
        ln for ln in raw.decode("utf-8").splitlines() if ln.strip() not in ("BEGIN;", "COMMIT;")
    ]
    return "\n".join(lines)


def upgrade() -> None:
    op.get_bind().exec_driver_sql(_baseline_sql())


def downgrade() -> None:
    for schema in SCHEMAS:
        op.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
