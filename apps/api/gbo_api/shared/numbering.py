"""Per-period document numbers, e.g. LD/2026-27/000001.

D5 default (docs/decisions/0005-crm-provisional-rules.md): numbered per Indian
financial year (1 April - 31 March, Asia/Kolkata). The sequence row stays locked
until the caller's transaction ends, so numbers are unique and, for committed
transactions, consecutive.
"""

from __future__ import annotations

from datetime import date, datetime
from zoneinfo import ZoneInfo

from sqlalchemy import text
from sqlalchemy.orm import Session

BUSINESS_TZ = ZoneInfo("Asia/Kolkata")


def financial_year(day: date) -> str:
    start = day.year if day.month >= 4 else day.year - 1
    return f"{start}-{(start + 1) % 100:02d}"


def next_document_number(
    session: Session, doc_type: str, prefix: str, *, now: datetime | None = None
) -> str:
    moment = now or datetime.now(BUSINESS_TZ)
    period = financial_year(moment.astimezone(BUSINESS_TZ).date())
    value = session.execute(
        text(
            "INSERT INTO core.document_sequences (doc_type, period, next_value) "
            "VALUES (:doc_type, :period, 2) "
            "ON CONFLICT (doc_type, period) DO UPDATE "
            "SET next_value = core.document_sequences.next_value + 1 "
            "RETURNING next_value - 1"
        ),
        {"doc_type": doc_type, "period": period},
    ).scalar_one()
    return f"{prefix}/{period}/{int(value):06d}"
