"""Line arithmetic, list-price lookup and the approval test.

D6 and D7 defaults (docs/decisions/0006-sales-provisional-rules.md):
- a line needs approval for a discount above the free limit, a net price under the
  list price, or (if the policy says so) a missing list price;
- tax is the product master's GST rate copied onto the line; no tax rules are applied.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from gbo_api.modules.sales.models import ApprovalPolicy, PriceList, PriceListItem

CENT = Decimal("0.01")
HUNDRED = Decimal(100)

# Approval reasons, in the order they are reported.
REASON_DISCOUNT = "discount"
REASON_BELOW_LIST = "below_list_price"
REASON_NO_LIST_PRICE = "no_list_price"
REASON_LABELS = {
    REASON_DISCOUNT: "discount above the free limit",
    REASON_BELOW_LIST: "price below the list price",
    REASON_NO_LIST_PRICE: "no list price for this customer",
}


def money(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class LineAmounts:
    net_unit_price: Decimal
    line_total: Decimal
    tax_amount: Decimal


def line_amounts(
    quantity: Decimal, unit_price: Decimal, discount_percent: Decimal, tax_rate: Decimal | None
) -> LineAmounts:
    """Net amount rounded half-up to paise; tax on the rounded net amount."""
    factor = (HUNDRED - discount_percent) / HUNDRED
    net_unit = unit_price * factor
    total = money(quantity * net_unit)
    tax = money(total * tax_rate / HUNDRED) if tax_rate is not None else Decimal("0.00")
    return LineAmounts(net_unit_price=net_unit, line_total=total, tax_amount=tax)


@dataclass(frozen=True)
class Policy:
    discount_free_limit_percent: Decimal
    require_approval_without_list_price: bool


def load_policy(session: Session) -> Policy:
    row = session.get(ApprovalPolicy, True)
    if row is None:  # the migration inserts it; fail safe if someone removed it
        return Policy(Decimal(0), True)
    return Policy(row.discount_free_limit_percent, row.require_approval_without_list_price)


def line_reasons(
    policy: Policy,
    *,
    unit_price: Decimal,
    discount_percent: Decimal,
    list_price: Decimal | None,
) -> list[str]:
    """Why a line needs approval. A discount within the free limit may take the net
    price under list; a unit price entered under list always needs approval."""
    reasons: list[str] = []
    if discount_percent > policy.discount_free_limit_percent:
        reasons.append(REASON_DISCOUNT)
    if list_price is None:
        if policy.require_approval_without_list_price:
            reasons.append(REASON_NO_LIST_PRICE)
    elif unit_price < list_price:
        reasons.append(REASON_BELOW_LIST)
    return reasons


def list_prices(
    session: Session,
    variant_ids: set[uuid.UUID],
    *,
    customer_type: str | None,
    currency: str,
    on: date,
) -> dict[uuid.UUID, Decimal]:
    """List price per variant from the best active price list valid on `on`.

    A list for the customer's type beats a general list; among equals the most
    recently started list wins.
    """
    if not variant_ids:
        return {}
    rows = session.execute(
        select(
            PriceListItem.product_variant_id,
            PriceListItem.unit_price,
            PriceList.customer_type,
            PriceList.valid_from,
        )
        .join(PriceList, PriceList.id == PriceListItem.price_list_id)
        .where(
            PriceListItem.product_variant_id.in_(variant_ids),
            PriceList.is_active.is_(True),
            PriceList.currency_code == currency,
            PriceList.valid_from <= on,
            or_(PriceList.valid_to.is_(None), PriceList.valid_to >= on),
            or_(PriceList.customer_type.is_(None), PriceList.customer_type == customer_type),
        )
    ).all()
    best: dict[uuid.UUID, tuple[tuple[int, date], Decimal]] = {}
    for variant_id, price, list_type, valid_from in rows:
        rank = (1 if list_type is not None else 0, valid_from)
        current = best.get(variant_id)
        if current is None or rank > current[0]:
            best[variant_id] = (rank, price)
    return {variant_id: price for variant_id, (_, price) in best.items()}
