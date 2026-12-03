"""Request/response models for products, pricing, quotations, orders and approvals.

Field names follow the supplied OpenAPI where it defines them (Product, Quotation,
SalesOrder, Money, Quantity); additions are listed in docs/api/openapi-changes.md.
Money and quantities travel as decimal strings; `discount_percent` is a JSON number
as the spec defines it (at most two decimals).
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from gbo_api.modules.crm.schemas import EmployeeRef, OrganisationType
from gbo_api.shared.pagination import PageMeta

ProductClass = Literal[
    "fertilizer",
    "biostimulant",
    "biofertilizer",
    "soil_conditioner",
    "input",
    "service",
    "other",
]
StockType = Literal["finished_good", "raw_material", "packing_material", "service"]
QuotationStatus = Literal[
    "draft", "pending_approval", "approved", "sent", "accepted", "rejected", "expired", "converted"
]
OrderStatus = Literal[
    "draft",
    "pending_approval",
    "confirmed",
    "partially_fulfilled",
    "fulfilled",
    "cancelled",
    "on_hold",
]
ApprovalStatus = Literal["pending", "approved", "rejected", "cancelled"]
DocumentType = Literal["quotation", "sales_order"]

Currency = Annotated[str, StringConstraints(pattern=r"^[A-Z]{3}$")]
Code = Annotated[str, StringConstraints(min_length=1, max_length=60, strip_whitespace=True)]
Name = Annotated[str, StringConstraints(min_length=1, max_length=200, strip_whitespace=True)]
Unit = Annotated[str, StringConstraints(min_length=1, max_length=30, strip_whitespace=True)]
Note = Annotated[str, StringConstraints(max_length=4000, strip_whitespace=True)]
Reason = Annotated[str, StringConstraints(min_length=1, max_length=1000, strip_whitespace=True)]
Percent = Annotated[Decimal, Field(ge=0, le=100, max_digits=5, decimal_places=2)]
Amount = Annotated[Decimal, Field(ge=0, max_digits=18, decimal_places=4)]
PositiveQty = Annotated[Decimal, Field(gt=0, max_digits=18, decimal_places=4)]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


def _require_fields(model: BaseModel, not_null: tuple[str, ...] = ()) -> None:
    if not model.model_fields_set:
        raise ValueError("Provide at least one field to update.")
    for name in not_null:
        if name in model.model_fields_set and getattr(model, name) is None:
            raise ValueError(f"{name} cannot be null.")


class Money(BaseModel):
    amount: str
    currency: str


class MoneyIn(_Strict):
    amount: Amount
    currency: Currency | None = None


class Quantity(BaseModel):
    value: str
    unit: str


class QuantityIn(_Strict):
    value: PositiveQty
    unit: Unit | None = None


# --- products ----------------------------------------------------------------------------
class CategoryCreate(_Strict):
    name: Name
    parent_id: uuid.UUID | None = None


class CategoryOut(BaseModel):
    id: uuid.UUID
    name: str
    parent_id: uuid.UUID | None = None


class CategoryList(BaseModel):
    items: list[CategoryOut]


class VariantCreate(_Strict):
    sku: Code
    name: Name
    pack_size: Annotated[Decimal, Field(gt=0, max_digits=18, decimal_places=4)] | None = None
    pack_uom: Unit | None = None
    sales_unit: Unit = "pack"
    units_per_case: Annotated[Decimal, Field(gt=0, max_digits=12, decimal_places=3)] | None = None
    gross_weight_kg: Annotated[Decimal, Field(gt=0, max_digits=12, decimal_places=3)] | None = None
    active: bool = True


class VariantPatch(_Strict):
    name: Name | None = None
    pack_size: Annotated[Decimal, Field(gt=0, max_digits=18, decimal_places=4)] | None = None
    pack_uom: Unit | None = None
    sales_unit: Unit | None = None
    units_per_case: Annotated[Decimal, Field(gt=0, max_digits=12, decimal_places=3)] | None = None
    gross_weight_kg: Annotated[Decimal, Field(gt=0, max_digits=12, decimal_places=3)] | None = None
    active: bool | None = None

    @model_validator(mode="after")
    def _validate(self) -> VariantPatch:
        _require_fields(self, ("name", "sales_unit", "active"))
        return self


class VariantOut(BaseModel):
    id: uuid.UUID
    product_id: uuid.UUID
    sku: str
    name: str
    pack_size: str | None = None
    pack_uom: str | None = None
    sales_unit: str
    units_per_case: str | None = None
    gross_weight_kg: str | None = None
    active: bool
    version: int


class ProductCreate(_Strict):
    sku: Code
    name: Name
    category_id: uuid.UUID | None = None
    product_type: ProductClass = "other"
    stock_type: StockType = "finished_good"
    base_unit: Unit
    description: Note | None = None
    hsn_sac: Annotated[str, StringConstraints(pattern=r"^[0-9]{4,8}$")] | None = None
    gst_rate: Percent | None = None
    batch_tracked: bool = True
    active: bool = True


class ProductPatch(_Strict):
    name: Name | None = None
    description: Note | None = None
    active: bool | None = None
    category_id: uuid.UUID | None = None
    product_type: ProductClass | None = None
    stock_type: StockType | None = None
    base_unit: Unit | None = None
    hsn_sac: Annotated[str, StringConstraints(pattern=r"^[0-9]{4,8}$")] | None = None
    gst_rate: Percent | None = None
    batch_tracked: bool | None = None

    @model_validator(mode="after")
    def _validate(self) -> ProductPatch:
        _require_fields(
            self, ("name", "active", "product_type", "stock_type", "base_unit", "batch_tracked")
        )
        return self


class ProductOut(BaseModel):
    id: uuid.UUID
    sku: str
    name: str
    category_id: uuid.UUID | None = None
    category_name: str | None = None
    product_type: str
    stock_type: str
    base_unit: str
    description: str | None = None
    hsn_sac: str | None = None
    gst_rate: str | None = None
    batch_tracked: bool
    active: bool
    variants: list[VariantOut]
    created_at: datetime
    updated_at: datetime
    version: int


class ProductPage(BaseModel):
    items: list[ProductOut]
    meta: PageMeta


# --- price lists ---------------------------------------------------------------------------
class PriceListCreate(_Strict):
    name: Name
    customer_type: OrganisationType | None = None
    currency: Currency = "INR"
    valid_from: date
    valid_to: date | None = None
    active: bool = True

    @model_validator(mode="after")
    def _validate(self) -> PriceListCreate:
        if self.valid_to is not None and self.valid_to < self.valid_from:
            raise ValueError("valid_to cannot be before valid_from.")
        return self


class PriceListPatch(_Strict):
    name: Name | None = None
    valid_from: date | None = None
    valid_to: date | None = None
    active: bool | None = None

    @model_validator(mode="after")
    def _validate(self) -> PriceListPatch:
        _require_fields(self, ("name", "valid_from", "active"))
        return self


class PriceListItemOut(BaseModel):
    variant_id: uuid.UUID
    product_id: uuid.UUID
    product_name: str
    variant_name: str
    sku: str
    sales_unit: str
    unit_price: Money
    version: int


class PriceListOut(BaseModel):
    id: uuid.UUID
    name: str
    customer_type: str | None = None
    currency: str
    valid_from: date
    valid_to: date | None = None
    active: bool
    item_count: int
    version: int


class PriceListDetail(PriceListOut):
    items: list[PriceListItemOut]


class PriceListList(BaseModel):
    items: list[PriceListOut]


class PriceSet(_Strict):
    unit_price: Amount


class SellableVariant(BaseModel):
    variant_id: uuid.UUID
    product_id: uuid.UUID
    product_name: str
    variant_name: str
    sku: str
    sales_unit: str
    hsn_sac: str | None = None
    gst_rate: str | None = None
    list_price: Money | None = None


class SellableVariantList(BaseModel):
    currency: str
    items: list[SellableVariant]


# --- lines ---------------------------------------------------------------------------------
class LineIn(_Strict):
    variant_id: uuid.UUID
    quantity: QuantityIn
    unit_price: MoneyIn | None = Field(
        default=None, description="Defaults to the customer's list price."
    )
    discount_percent: Percent = Decimal(0)
    description: Annotated[str, StringConstraints(max_length=500)] | None = None


class LineOut(BaseModel):
    id: uuid.UUID
    line_no: int
    product_id: uuid.UUID
    variant_id: uuid.UUID
    sku: str
    description: str | None = None
    quantity: Quantity
    unit_price: Money
    list_price: Money | None = None
    discount_percent: float
    tax_rate: str | None = None
    tax_amount: Money
    line_total: Money
    approval_reasons: list[str]


class ApprovalSummary(BaseModel):
    id: uuid.UUID
    status: ApprovalStatus
    reasons: list[str]
    requested_by: EmployeeRef | None = None
    requested_at: datetime
    decided_by: EmployeeRef | None = None
    decided_at: datetime | None = None
    decision_note: str | None = None


class _DocumentOut(BaseModel):
    id: uuid.UUID
    organisation_id: uuid.UUID
    organisation_name: str
    currency: str
    billing_address_id: uuid.UUID | None = None
    delivery_address_id: uuid.UUID | None = None
    payment_terms: str | None = None
    items: list[LineOut]
    subtotal: Money
    tax_total: Money
    total: Money
    lines_without_tax_rate: int
    needs_approval: bool
    approval_reasons: list[str]
    approval: ApprovalSummary | None = None
    created_by: EmployeeRef | None = None
    created_at: datetime
    updated_at: datetime
    version: int


# --- quotations ----------------------------------------------------------------------------
class QuotationCreate(_Strict):
    organisation_id: uuid.UUID
    currency: Currency = "INR"
    valid_until: date | None = None
    payment_terms: Note | None = None
    delivery_terms: Note | None = None
    notes: Note | None = None
    billing_address_id: uuid.UUID | None = None
    delivery_address_id: uuid.UUID | None = None
    items: list[LineIn] = Field(min_length=1, max_length=200)


class QuotationPatch(_Strict):
    valid_until: date | None = None
    payment_terms: Note | None = None
    delivery_terms: Note | None = None
    notes: Note | None = None
    billing_address_id: uuid.UUID | None = None
    delivery_address_id: uuid.UUID | None = None
    items: list[LineIn] | None = Field(default=None, min_length=1, max_length=200)

    @model_validator(mode="after")
    def _validate(self) -> QuotationPatch:
        _require_fields(self, ("items",))
        return self


class QuotationOut(_DocumentOut):
    quotation_number: str
    revision: int
    status: QuotationStatus
    valid_until: date | None = None
    expired: bool
    delivery_terms: str | None = None
    notes: str | None = None
    customer_reference: str | None = None
    sent_at: datetime | None = None
    decided_at: datetime | None = None
    customer_decision_note: str | None = None
    sales_order_id: uuid.UUID | None = None
    sales_order_number: str | None = None


class QuotationPage(BaseModel):
    items: list[QuotationOut]
    meta: PageMeta


class SendRecord(_Strict):
    note: Note | None = None


class AcceptRecord(_Strict):
    customer_reference: Annotated[str, StringConstraints(max_length=200)] | None = None
    note: Note | None = None


class ReasonIn(_Strict):
    reason: Reason


class RevisionOut(BaseModel):
    revision: int
    status: str
    reason: str
    revised_by: EmployeeRef | None = None
    revised_at: datetime
    snapshot: dict[str, object]


class RevisionList(BaseModel):
    items: list[RevisionOut]


# --- sales orders --------------------------------------------------------------------------
class SalesOrderCreate(_Strict):
    organisation_id: uuid.UUID
    currency: Currency = "INR"
    requested_delivery_date: date | None = None
    billing_address_id: uuid.UUID | None = None
    delivery_address_id: uuid.UUID | None = None
    payment_terms: Note | None = None
    freight_terms: Note | None = None
    customer_po_number: Annotated[str, StringConstraints(max_length=100)] | None = None
    internal_notes: Note | None = None
    items: list[LineIn] = Field(min_length=1, max_length=200)


# Fields that stay editable after confirmation (OpenAPI SalesOrderPatch).
ORDER_FIELDS_AFTER_CONFIRMATION = frozenset(
    {"requested_delivery_date", "delivery_address_id", "internal_notes"}
)


class SalesOrderPatch(_Strict):
    requested_delivery_date: date | None = None
    delivery_address_id: uuid.UUID | None = None
    internal_notes: Note | None = None
    billing_address_id: uuid.UUID | None = None
    payment_terms: Note | None = None
    freight_terms: Note | None = None
    customer_po_number: Annotated[str, StringConstraints(max_length=100)] | None = None
    items: list[LineIn] | None = Field(default=None, min_length=1, max_length=200)

    @model_validator(mode="after")
    def _validate(self) -> SalesOrderPatch:
        _require_fields(self, ("items",))
        return self


class SalesOrderOut(_DocumentOut):
    order_number: str
    status: OrderStatus
    quotation_id: uuid.UUID | None = None
    quotation_number: str | None = None
    order_date: date
    requested_delivery_date: date | None = None
    freight_terms: str | None = None
    customer_po_number: str | None = None
    internal_notes: str | None = None


class SalesOrderPage(BaseModel):
    items: list[SalesOrderOut]
    meta: PageMeta


class StatusChangeOut(BaseModel):
    old_status: str | None = None
    new_status: str
    changed_by: EmployeeRef | None = None
    changed_at: datetime
    reason: str | None = None


class StatusHistory(BaseModel):
    items: list[StatusChangeOut]


# --- approvals -----------------------------------------------------------------------------
class ApprovalOut(ApprovalSummary):
    document_type: DocumentType
    document_id: uuid.UUID
    document_number: str
    document_revision: int | None = None
    organisation_id: uuid.UUID
    organisation_name: str
    snapshot: dict[str, object]
    version: int


class ApprovalPage(BaseModel):
    items: list[ApprovalOut]
    meta: PageMeta


class ApprovalDecision(_Strict):
    decision: Literal["approve", "reject"]
    note: Note | None = None

    @model_validator(mode="after")
    def _validate(self) -> ApprovalDecision:
        if self.decision == "reject" and not self.note:
            raise ValueError("Give a reason when rejecting.")
        return self


class PolicyOut(BaseModel):
    discount_free_limit_percent: str
    require_approval_without_list_price: bool
    updated_by: EmployeeRef | None = None
    updated_at: datetime
    version: int


class PolicyPatch(_Strict):
    discount_free_limit_percent: Percent | None = None
    require_approval_without_list_price: bool | None = None

    @model_validator(mode="after")
    def _validate(self) -> PolicyPatch:
        _require_fields(
            self, ("discount_free_limit_percent", "require_approval_without_list_price")
        )
        return self
