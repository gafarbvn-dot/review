"""What quotations and sales orders share: customer checks, line building, totals,
approval tests, snapshots and response shaping."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Protocol

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from gbo_api.modules.crm import scoping as crm_scoping
from gbo_api.modules.crm.common import employee_refs
from gbo_api.modules.crm.models import Address, Organisation
from gbo_api.modules.crm.schemas import EmployeeRef
from gbo_api.modules.identity.principal import Principal
from gbo_api.modules.sales import pricing
from gbo_api.modules.sales.models import (
    ApprovalRequest,
    OrderItem,
    ProductVariant,
    QuotationItem,
)
from gbo_api.modules.sales.schemas import ApprovalSummary, LineIn, LineOut, Money, Quantity
from gbo_api.shared.errors import ApiError, conflict, not_found
from gbo_api.shared.numbering import BUSINESS_TZ

BLOCKED_ACCOUNT_STATUSES = frozenset({"blocked", "inactive"})


def today() -> date:
    return datetime.now(BUSINESS_TZ).date()


def money_out(value: Decimal, currency: str) -> Money:
    return Money(amount=f"{pricing.money(value):f}", currency=currency)


def decimal_str(value: Decimal | None) -> str | None:
    if value is None:
        return None
    text = f"{value.normalize():f}"
    return text


def validation_error(message: str, field: str) -> ApiError:
    return ApiError(422, "VALIDATION_ERROR", message, details={"field": field})


# --- customer ----------------------------------------------------------------------------
def customer_for_document(
    session: Session, principal: Principal, organisation_id: uuid.UUID, permission: str
) -> Organisation:
    """The customer account, if the principal may sell to it and it is not blocked."""
    org = session.scalars(
        select(Organisation)
        .where(Organisation.id == organisation_id)
        .options(selectinload(Organisation.territories))
    ).first()
    if org is None or not crm_scoping.organisation_in_scope(session, principal, permission, org):
        raise validation_error("Unknown customer account.", "organisation_id")
    if org.status in BLOCKED_ACCOUNT_STATUSES:
        raise conflict(
            f"This customer account is {org.status}; quotations and orders cannot be raised.",
            "ACCOUNT_NOT_ACTIVE",
        )
    return org


def load_organisation(session: Session, organisation_id: uuid.UUID) -> Organisation:
    org = session.scalars(
        select(Organisation)
        .where(Organisation.id == organisation_id)
        .options(selectinload(Organisation.territories))
    ).first()
    if org is None:  # foreign key guarantees it; defensive
        raise not_found("Customer account not found.")
    return org


def check_address(
    session: Session, org: Organisation, address_id: uuid.UUID | None, field: str
) -> None:
    if address_id is None:
        return
    address = session.get(Address, address_id)
    if address is None or address.organisation_id != org.id or not address.is_active:
        raise validation_error("Choose an active address of this customer.", field)


# --- lines -------------------------------------------------------------------------------
@dataclass(frozen=True)
class LineValues:
    line_no: int
    product_variant_id: uuid.UUID
    description: str
    unit: str
    quantity: Decimal
    unit_price: Decimal
    list_price: Decimal | None
    discount_percent: Decimal
    tax_rate: Decimal | None
    tax_amount: Decimal
    line_total: Decimal


def build_lines(
    session: Session, org: Organisation, currency: str, inputs: list[LineIn]
) -> list[LineValues]:
    variant_ids = {line.variant_id for line in inputs}
    variants = {
        v.id: v
        for v in session.scalars(select(ProductVariant).where(ProductVariant.id.in_(variant_ids)))
    }
    prices = pricing.list_prices(
        session,
        variant_ids,
        customer_type=org.organisation_type,
        currency=currency,
        on=today(),
    )
    lines: list[LineValues] = []
    for index, line in enumerate(inputs):
        field = f"items.{index}"
        variant = variants.get(line.variant_id)
        if variant is None or not variant.is_active or not variant.product.is_active:
            raise validation_error("Unknown or inactive product variant.", f"{field}.variant_id")
        if line.quantity.unit is not None and line.quantity.unit != variant.sales_unit:
            raise validation_error(
                f"{variant.sku} is sold by the {variant.sales_unit}.", f"{field}.quantity.unit"
            )
        list_price = prices.get(variant.id)
        if line.unit_price is not None:
            if line.unit_price.currency not in (None, currency):
                raise validation_error(
                    f"Prices on this document are in {currency}.", f"{field}.unit_price.currency"
                )
            unit_price = line.unit_price.amount
        elif list_price is not None:
            unit_price = list_price
        else:
            raise validation_error(
                f"{variant.sku} has no list price for this customer; enter a unit price.",
                f"{field}.unit_price",
            )
        tax_rate = variant.product.gst_rate
        amounts = pricing.line_amounts(
            line.quantity.value, unit_price, line.discount_percent, tax_rate
        )
        lines.append(
            LineValues(
                line_no=index + 1,
                product_variant_id=variant.id,
                description=line.description
                or f"{variant.product.product_name} — {variant.variant_name}",
                unit=variant.sales_unit,
                quantity=line.quantity.value,
                unit_price=unit_price,
                list_price=list_price,
                discount_percent=line.discount_percent,
                tax_rate=tax_rate,
                tax_amount=amounts.tax_amount,
                line_total=amounts.line_total,
            )
        )
    return lines


class _Document(Protocol):
    subtotal: Decimal
    tax_total: Decimal
    grand_total: Decimal


def set_totals(document: _Document, lines: list[LineValues]) -> None:
    document.subtotal = sum((line.line_total for line in lines), Decimal("0.00"))
    document.tax_total = sum((line.tax_amount for line in lines), Decimal("0.00"))
    document.grand_total = document.subtotal + document.tax_total


def line_fields(line: LineValues) -> dict[str, Any]:
    return {
        "line_no": line.line_no,
        "product_variant_id": line.product_variant_id,
        "description": line.description,
        "unit": line.unit,
        "unit_price": line.unit_price,
        "list_price": line.list_price,
        "discount_percent": line.discount_percent,
        "tax_rate": line.tax_rate,
        "tax_amount": line.tax_amount,
        "line_total": line.line_total,
    }


AnyLine = QuotationItem | OrderItem


def line_reasons(policy: pricing.Policy, line: AnyLine) -> list[str]:
    return pricing.line_reasons(
        policy,
        unit_price=line.unit_price,
        discount_percent=line.discount_percent,
        list_price=line.list_price,
    )


def document_reasons(
    policy: pricing.Policy, lines: list[QuotationItem] | list[OrderItem]
) -> list[str]:
    found = {reason for line in lines for reason in line_reasons(policy, line)}
    return [r for r in pricing.REASON_LABELS if r in found]


def lines_snapshot(
    lines: list[QuotationItem] | list[OrderItem], currency: str
) -> list[dict[str, Any]]:
    variants = _variants(lines)
    return [
        {
            "line_no": line.line_no,
            "sku": variants[line.product_variant_id].sku,
            "description": line.description,
            "quantity": decimal_str(line.qty),
            "unit": line.unit,
            "unit_price": decimal_str(line.unit_price),
            "list_price": decimal_str(line.list_price),
            "discount_percent": decimal_str(line.discount_percent),
            "tax_rate": decimal_str(line.tax_rate),
            "tax_amount": f"{line.tax_amount:f}",
            "line_total": f"{line.line_total:f}",
            "currency": currency,
        }
        for line in lines
    ]


def totals_snapshot(document: _Document, currency: str) -> dict[str, str]:
    return {
        "currency": currency,
        "subtotal": f"{document.subtotal:f}",
        "tax_total": f"{document.tax_total:f}",
        "total": f"{document.grand_total:f}",
    }


def _variants(lines: list[QuotationItem] | list[OrderItem]) -> dict[uuid.UUID, ProductVariant]:
    if not lines:
        return {}
    session = Session.object_session(lines[0])
    assert session is not None
    ids = {line.product_variant_id for line in lines}
    return {
        v.id: v for v in session.scalars(select(ProductVariant).where(ProductVariant.id.in_(ids)))
    }


def lines_out(
    policy: pricing.Policy, lines: list[QuotationItem] | list[OrderItem], currency: str
) -> list[LineOut]:
    variants = _variants(lines)
    out: list[LineOut] = []
    for line in lines:
        variant = variants[line.product_variant_id]
        out.append(
            LineOut(
                id=line.id,
                line_no=line.line_no,
                product_id=variant.product_id,
                variant_id=variant.id,
                sku=variant.sku,
                description=line.description,
                quantity=Quantity(
                    value=decimal_str(line.qty) or "0", unit=line.unit or variant.sales_unit
                ),
                unit_price=Money(amount=f"{line.unit_price:f}", currency=currency),
                list_price=Money(amount=f"{line.list_price:f}", currency=currency)
                if line.list_price is not None
                else None,
                discount_percent=float(line.discount_percent),
                tax_rate=decimal_str(line.tax_rate),
                tax_amount=money_out(line.tax_amount, currency),
                line_total=money_out(line.line_total, currency),
                approval_reasons=line_reasons(policy, line),
            )
        )
    return out


# --- approvals -----------------------------------------------------------------------------
def open_approval(
    session: Session,
    principal: Principal,
    *,
    reasons: list[str],
    snapshot: dict[str, Any],
    quotation_id: uuid.UUID | None = None,
    sales_order_id: uuid.UUID | None = None,
    revision: int | None = None,
) -> ApprovalRequest:
    request = ApprovalRequest(
        quotation_id=quotation_id,
        sales_order_id=sales_order_id,
        document_revision=revision,
        reasons=reasons,
        snapshot=snapshot,
        status="pending",
        requested_by=principal.employee_id,
    )
    session.add(request)
    session.flush()
    return request


def cancel_pending(session: Session, request: ApprovalRequest | None, note: str) -> None:
    if request is not None and request.status == "pending":
        request.status = "cancelled"
        request.decided_at = datetime.now(BUSINESS_TZ)
        request.decision_note = note
        session.flush()


def approval_summary(
    request: ApprovalRequest | None, people: dict[uuid.UUID, EmployeeRef]
) -> ApprovalSummary | None:
    if request is None:
        return None
    return ApprovalSummary(
        id=request.id,
        status=request.status,  # type: ignore[arg-type]
        reasons=list(request.reasons),
        requested_by=people.get(request.requested_by),
        requested_at=request.requested_at,
        decided_by=people.get(request.decided_by) if request.decided_by else None,
        decided_at=request.decided_at,
        decision_note=request.decision_note,
    )


def people_for(session: Session, *ids: uuid.UUID | None) -> dict[uuid.UUID, EmployeeRef]:
    return employee_refs(session, ids)
