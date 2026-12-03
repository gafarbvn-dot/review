"""ORM mappings for dispatches (phase 4a). Shipments and delivery follow in 4b."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import BigInteger, DateTime, FetchedValue, ForeignKey, Integer, Numeric, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from gbo_api.shared.database import Base


def _versioned(column: Any) -> dict[str, Any]:
    return {"version_id_col": column, "eager_defaults": True}


class Dispatch(Base):
    __tablename__ = "dispatches"
    __table_args__ = {"schema": "logistics"}  # noqa: RUF012

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    dispatch_number: Mapped[str] = mapped_column(Text)
    sales_order_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sales.sales_orders.id"))
    facility_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("inventory.facilities.id"))
    dispatch_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(Text, default="planned")
    invoice_reference: Mapped[str | None] = mapped_column(Text)
    eway_bill_number: Mapped[str | None] = mapped_column(Text)
    notes: Mapped[str | None] = mapped_column(Text)
    dispatched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    dispatched_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("core.employees.id"))
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancel_reason: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("core.employees.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), server_onupdate=FetchedValue()
    )
    row_version: Mapped[int] = mapped_column(Integer, nullable=False)

    items: Mapped[list[DispatchItem]] = relationship(
        order_by="DispatchItem.line_no", cascade="all, delete-orphan"
    )

    __mapper_args__ = _versioned(row_version)


class DispatchItem(Base):
    __tablename__ = "dispatch_items"
    __table_args__ = {"schema": "logistics"}  # noqa: RUF012

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    dispatch_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("logistics.dispatches.id"))
    line_no: Mapped[int] = mapped_column(Integer)
    order_item_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sales.order_items.id"))
    product_variant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("products.product_variants.id")
    )
    batch_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("inventory.batches.id"))
    quantity_packed: Mapped[Decimal] = mapped_column(Numeric(18, 4))
    unit: Mapped[str | None] = mapped_column(Text)
    package_count: Mapped[Decimal | None] = mapped_column(Numeric(14, 3))
    gross_weight_kg: Mapped[Decimal | None] = mapped_column(Numeric(14, 3))


class DispatchStatusChange(Base):
    __tablename__ = "dispatch_status_history"
    __table_args__ = {"schema": "logistics"}  # noqa: RUF012

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    dispatch_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("logistics.dispatches.id"))
    old_status: Mapped[str | None] = mapped_column(Text)
    new_status: Mapped[str] = mapped_column(Text)
    changed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("core.employees.id"))
    changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    reason: Mapped[str | None] = mapped_column(Text)
