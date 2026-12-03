"""ORM mappings for product master, pricing, quotations, orders and approvals.

DDL lives in migrations (0001 baseline, 0005 sales slice).
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    ARRAY,
    BigInteger,
    Boolean,
    Date,
    DateTime,
    FetchedValue,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from gbo_api.shared.database import Base


def _versioned(column: Any) -> dict[str, Any]:
    return {"version_id_col": column, "eager_defaults": True}


def _updated_at() -> Mapped[datetime]:
    return mapped_column(
        DateTime(timezone=True), server_default=func.now(), server_onupdate=FetchedValue()
    )


# --- products -----------------------------------------------------------------------
class ProductCategory(Base):
    __tablename__ = "product_categories"
    __table_args__ = {"schema": "products"}  # noqa: RUF012

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    parent_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("products.product_categories.id")
    )
    name: Mapped[str] = mapped_column(Text)
    row_version: Mapped[int] = mapped_column(Integer, nullable=False)

    __mapper_args__ = _versioned(row_version)


class Product(Base):
    __tablename__ = "products"
    __table_args__ = {"schema": "products"}  # noqa: RUF012

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    sku: Mapped[str] = mapped_column(Text)
    product_name: Mapped[str] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text)
    category_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("products.product_categories.id")
    )
    product_type: Mapped[str] = mapped_column(Text, default="finished_good")
    product_class: Mapped[str] = mapped_column(Text, default="other")
    base_uom: Mapped[str] = mapped_column(Text)
    hsn_sac: Mapped[str | None] = mapped_column(Text)
    gst_rate: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    is_batch_tracked: Mapped[bool] = mapped_column(Boolean, default=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = _updated_at()
    row_version: Mapped[int] = mapped_column(Integer, nullable=False)

    variants: Mapped[list[ProductVariant]] = relationship(
        back_populates="product", order_by="ProductVariant.variant_name"
    )

    __mapper_args__ = _versioned(row_version)


class ProductVariant(Base):
    __tablename__ = "product_variants"
    __table_args__ = {"schema": "products"}  # noqa: RUF012

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    product_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("products.products.id"))
    sku: Mapped[str] = mapped_column(Text)
    variant_name: Mapped[str] = mapped_column(Text)
    pack_size: Mapped[Decimal | None] = mapped_column(Numeric(18, 4))
    pack_uom: Mapped[str | None] = mapped_column(Text)
    sales_unit: Mapped[str] = mapped_column(Text, default="pack")
    units_per_case: Mapped[Decimal | None] = mapped_column(Numeric(12, 3))
    gross_weight_kg: Mapped[Decimal | None] = mapped_column(Numeric(12, 3))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    row_version: Mapped[int] = mapped_column(Integer, nullable=False)

    product: Mapped[Product] = relationship(back_populates="variants", lazy="joined")

    __mapper_args__ = _versioned(row_version)


class PriceList(Base):
    __tablename__ = "price_lists"
    __table_args__ = {"schema": "products"}  # noqa: RUF012

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(Text)
    customer_type: Mapped[str | None] = mapped_column(Text)
    currency_code: Mapped[str] = mapped_column(String(3), default="INR")
    valid_from: Mapped[date] = mapped_column(Date)
    valid_to: Mapped[date | None] = mapped_column(Date)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    row_version: Mapped[int] = mapped_column(Integer, nullable=False)

    __mapper_args__ = _versioned(row_version)


class PriceListItem(Base):
    __tablename__ = "price_list_items"
    __table_args__ = {"schema": "products"}  # noqa: RUF012

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    price_list_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("products.price_lists.id"))
    product_variant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("products.product_variants.id")
    )
    unit_price: Mapped[Decimal] = mapped_column(Numeric(18, 4))
    row_version: Mapped[int] = mapped_column(Integer, nullable=False)

    __mapper_args__ = _versioned(row_version)


# --- quotations and orders --------------------------------------------------------------
class _LineMixin:
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    line_no: Mapped[int] = mapped_column(Integer)
    product_variant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("products.product_variants.id")
    )
    description: Mapped[str | None] = mapped_column(Text)
    unit: Mapped[str | None] = mapped_column(Text)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(18, 4))
    list_price: Mapped[Decimal | None] = mapped_column(Numeric(18, 4))
    discount_percent: Mapped[Decimal] = mapped_column(Numeric(5, 2), default=Decimal(0))
    tax_rate: Mapped[Decimal | None] = mapped_column(Numeric(7, 4))
    tax_amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), default=Decimal(0))
    line_total: Mapped[Decimal] = mapped_column(Numeric(18, 2))


class QuotationItem(_LineMixin, Base):
    __tablename__ = "quotation_items"
    __table_args__ = {"schema": "sales"}  # noqa: RUF012

    quotation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sales.quotations.id"))
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 4))
    row_version: Mapped[int] = mapped_column(Integer, nullable=False)

    __mapper_args__ = _versioned(row_version)

    @property
    def qty(self) -> Decimal:
        return self.quantity


class OrderItem(_LineMixin, Base):
    __tablename__ = "order_items"
    __table_args__ = {"schema": "sales"}  # noqa: RUF012

    sales_order_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sales.sales_orders.id"))
    ordered_qty: Mapped[Decimal] = mapped_column(Numeric(18, 4))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    row_version: Mapped[int] = mapped_column(Integer, nullable=False)

    __mapper_args__ = _versioned(row_version)

    @property
    def qty(self) -> Decimal:
        return self.ordered_qty


class Quotation(Base):
    __tablename__ = "quotations"
    __table_args__ = {"schema": "sales"}  # noqa: RUF012

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    quotation_number: Mapped[str] = mapped_column(Text)
    revision: Mapped[int] = mapped_column(Integer, default=1)
    organisation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("core.organisations.id"))
    billing_address_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("core.addresses.id"))
    delivery_address_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("core.addresses.id"))
    status: Mapped[str] = mapped_column(Text, default="draft")
    currency_code: Mapped[str] = mapped_column(String(3), default="INR")
    valid_until: Mapped[date | None] = mapped_column(Date)
    payment_terms: Mapped[str | None] = mapped_column(Text)
    delivery_terms: Mapped[str | None] = mapped_column(Text)
    notes: Mapped[str | None] = mapped_column(Text)
    customer_reference: Mapped[str | None] = mapped_column(Text)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    customer_decision_note: Mapped[str | None] = mapped_column(Text)
    subtotal: Mapped[Decimal] = mapped_column(Numeric(18, 2), default=Decimal(0))
    tax_total: Mapped[Decimal] = mapped_column(Numeric(18, 2), default=Decimal(0))
    grand_total: Mapped[Decimal] = mapped_column(Numeric(18, 2), default=Decimal(0))
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("core.employees.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = _updated_at()
    row_version: Mapped[int] = mapped_column(Integer, nullable=False)

    items: Mapped[list[QuotationItem]] = relationship(
        order_by="QuotationItem.line_no", cascade="all, delete-orphan"
    )

    __mapper_args__ = _versioned(row_version)


class SalesOrder(Base):
    __tablename__ = "sales_orders"
    __table_args__ = {"schema": "sales"}  # noqa: RUF012

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    order_number: Mapped[str] = mapped_column(Text)
    organisation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("core.organisations.id"))
    quotation_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("sales.quotations.id"))
    billing_address_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("core.addresses.id"))
    delivery_address_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("core.addresses.id"))
    order_date: Mapped[date] = mapped_column(Date, server_default=func.current_date())
    requested_delivery_date: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(Text, default="draft")
    currency_code: Mapped[str] = mapped_column(String(3), default="INR")
    payment_terms: Mapped[str | None] = mapped_column(Text)
    freight_terms: Mapped[str | None] = mapped_column(Text)
    customer_po_number: Mapped[str | None] = mapped_column(Text)
    internal_notes: Mapped[str | None] = mapped_column(Text)
    subtotal: Mapped[Decimal] = mapped_column(Numeric(18, 2), default=Decimal(0))
    tax_total: Mapped[Decimal] = mapped_column(Numeric(18, 2), default=Decimal(0))
    grand_total: Mapped[Decimal] = mapped_column(Numeric(18, 2), default=Decimal(0))
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("core.employees.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = _updated_at()
    row_version: Mapped[int] = mapped_column(Integer, nullable=False)

    items: Mapped[list[OrderItem]] = relationship(
        order_by="OrderItem.line_no", cascade="all, delete-orphan"
    )

    __mapper_args__ = _versioned(row_version)


class OrderStatusChange(Base):
    __tablename__ = "order_status_history"
    __table_args__ = {"schema": "sales"}  # noqa: RUF012

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    sales_order_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sales.sales_orders.id"))
    old_status: Mapped[str | None] = mapped_column(Text)
    new_status: Mapped[str] = mapped_column(Text)
    changed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("core.employees.id"))
    changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    reason: Mapped[str | None] = mapped_column(Text)


class QuotationRevision(Base):
    __tablename__ = "quotation_revisions"
    __table_args__ = {"schema": "sales"}  # noqa: RUF012

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    quotation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sales.quotations.id"))
    revision: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(Text)
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB)
    reason: Mapped[str] = mapped_column(Text)
    revised_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("core.employees.id"))
    revised_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ApprovalRequest(Base):
    __tablename__ = "approval_requests"
    __table_args__ = {"schema": "sales"}  # noqa: RUF012

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    quotation_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("sales.quotations.id"))
    sales_order_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("sales.sales_orders.id"))
    document_revision: Mapped[int | None] = mapped_column(Integer)
    reasons: Mapped[list[str]] = mapped_column(ARRAY(Text))
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(Text, default="pending")
    requested_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("core.employees.id"))
    requested_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    decided_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("core.employees.id"))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decision_note: Mapped[str | None] = mapped_column(Text)
    updated_at: Mapped[datetime] = _updated_at()
    row_version: Mapped[int] = mapped_column(Integer, nullable=False)

    __mapper_args__ = _versioned(row_version)


class ApprovalPolicy(Base):
    __tablename__ = "approval_policy"
    __table_args__ = {"schema": "sales"}  # noqa: RUF012

    id: Mapped[bool] = mapped_column(Boolean, primary_key=True, default=True)
    discount_free_limit_percent: Mapped[Decimal] = mapped_column(Numeric(5, 2))
    require_approval_without_list_price: Mapped[bool] = mapped_column(Boolean)
    updated_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("core.employees.id"))
    updated_at: Mapped[datetime] = _updated_at()
    row_version: Mapped[int] = mapped_column(Integer, nullable=False)

    __mapper_args__ = _versioned(row_version)
