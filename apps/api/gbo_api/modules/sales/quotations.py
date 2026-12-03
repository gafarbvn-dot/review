"""Quotations: draft, approval, issue, customer answer, revisions and conversion.

Flow (docs/decisions/0006-sales-provisional-rules.md):
draft -> submit -> pending_approval (if needed) -> approved -> sent -> accepted -> converted.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from gbo_api.modules.audit import service as audit
from gbo_api.modules.crm.models import Organisation
from gbo_api.modules.identity.principal import Principal
from gbo_api.modules.sales import documents as docs
from gbo_api.modules.sales import pricing, scoping
from gbo_api.modules.sales.models import (
    ApprovalRequest,
    OrderItem,
    OrderStatusChange,
    Quotation,
    QuotationItem,
    QuotationRevision,
    SalesOrder,
)
from gbo_api.modules.sales.schemas import (
    AcceptRecord,
    QuotationCreate,
    QuotationOut,
    QuotationPatch,
    RevisionOut,
    SendRecord,
)
from gbo_api.shared.concurrency import check_if_match
from gbo_api.shared.errors import conflict, not_found
from gbo_api.shared.numbering import BUSINESS_TZ, next_document_number
from gbo_api.shared.pagination import PageParams

READ = "sales.quotations.read"
MANAGE = "sales.quotations.manage"
ORDERS_MANAGE = "sales.orders.manage"

REVISABLE = frozenset({"pending_approval", "approved", "sent", "rejected"})
_AUDITED = (
    "status",
    "revision",
    "valid_until",
    "payment_terms",
    "delivery_terms",
    "notes",
    "billing_address_id",
    "delivery_address_id",
    "customer_reference",
    "customer_decision_note",
    "subtotal",
    "tax_total",
    "grand_total",
)


def _now() -> datetime:
    return datetime.now(BUSINESS_TZ)


def _snapshot(q: Quotation) -> dict[str, Any]:
    return {f: getattr(q, f) for f in _AUDITED}


def _load(session: Session, quotation_id: uuid.UUID, *, lock: bool = False) -> Quotation:
    query = (
        select(Quotation).where(Quotation.id == quotation_id).options(selectinload(Quotation.items))
    )
    if lock:
        query = query.with_for_update(of=Quotation)
    quotation = session.scalars(query).first()
    if quotation is None:
        raise not_found("Quotation not found.")
    return quotation


def get_quotation(
    session: Session,
    principal: Principal,
    quotation_id: uuid.UUID,
    permission: str = READ,
    *,
    lock: bool = False,
) -> Quotation:
    quotation = _load(session, quotation_id, lock=lock)
    org = docs.load_organisation(session, quotation.organisation_id)
    scoping.require_document(session, principal, permission, org, quotation.created_by, "Quotation")
    return quotation


def is_expired(q: Quotation) -> bool:
    return (
        q.valid_until is not None
        and q.valid_until < docs.today()
        and q.status in ("draft", "pending_approval", "approved", "sent")
    )


def list_quotations(
    session: Session,
    principal: Principal,
    page: PageParams,
    *,
    organisation_id: uuid.UUID | None,
    status: list[str] | None,
    q: str | None,
) -> tuple[list[Quotation], int]:
    query = select(Quotation).where(
        scoping.document_filter(
            session, principal, READ, Quotation.organisation_id, Quotation.created_by
        )
    )
    if organisation_id is not None:
        query = query.where(Quotation.organisation_id == organisation_id)
    if status:
        query = query.where(Quotation.status.in_(status))
    if q:
        like = f"%{q.strip()}%"
        query = query.where(
            or_(
                Quotation.quotation_number.ilike(like),
                Quotation.organisation_id.in_(
                    select(Organisation.id).where(Organisation.legal_name.ilike(like))
                ),
            )
        )
    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = session.scalars(
        query.options(selectinload(Quotation.items))
        .order_by(Quotation.created_at.desc(), Quotation.id)
        .offset(page.offset)
        .limit(page.page_size)
    ).all()
    return list(rows), total


def _require_status(q: Quotation, allowed: tuple[str, ...], action: str) -> None:
    if q.status not in allowed:
        raise conflict(
            f"A {q.status.replace('_', ' ')} quotation cannot be {action}.",
            "INVALID_STATUS",
            details={"status": q.status},
        )


def _require_valid(q: Quotation, action: str) -> None:
    if is_expired(q):
        raise conflict(
            f"This quotation expired on {q.valid_until:%d %b %Y} and cannot be {action}. "
            "Revise it with a new validity date.",
            "QUOTATION_EXPIRED",
        )


def _set_lines(session: Session, q: Quotation, lines: list[docs.LineValues]) -> None:
    if q.items:
        q.items.clear()
        session.flush()  # delete old lines before inserting new line numbers
    for line in lines:
        q.items.append(QuotationItem(quantity=line.quantity, **docs.line_fields(line)))
    docs.set_totals(q, lines)


def create_quotation(session: Session, principal: Principal, data: QuotationCreate) -> Quotation:
    if data.valid_until is not None and data.valid_until < docs.today():
        raise docs.validation_error("Valid-until cannot be in the past.", "valid_until")
    org = docs.customer_for_document(session, principal, data.organisation_id, MANAGE)
    docs.check_address(session, org, data.billing_address_id, "billing_address_id")
    docs.check_address(session, org, data.delivery_address_id, "delivery_address_id")
    lines = docs.build_lines(session, org, data.currency, data.items)
    quotation = Quotation(
        quotation_number=next_document_number(session, "quotation", "QT"),
        organisation_id=org.id,
        currency_code=data.currency,
        valid_until=data.valid_until,
        payment_terms=data.payment_terms,
        delivery_terms=data.delivery_terms,
        notes=data.notes,
        billing_address_id=data.billing_address_id,
        delivery_address_id=data.delivery_address_id,
        status="draft",
        revision=1,
        created_by=principal.employee_id,
    )
    session.add(quotation)
    _set_lines(session, quotation, lines)
    session.flush()
    audit.record(
        session,
        entity="sales.quotations",
        action="insert",
        record_id=quotation.id,
        actor_employee_id=principal.employee_id,
        new={
            **_snapshot(quotation),
            "quotation_number": quotation.quotation_number,
            "organisation_id": org.id,
            "lines": docs.lines_snapshot(quotation.items, quotation.currency_code),
        },
    )
    return quotation


def update_quotation(
    session: Session,
    principal: Principal,
    quotation_id: uuid.UUID,
    data: QuotationPatch,
    if_match: str | None,
) -> Quotation:
    q = get_quotation(session, principal, quotation_id, MANAGE, lock=True)
    check_if_match(if_match, q.row_version)
    _require_status(q, ("draft",), "edited; revise it first")
    before = _snapshot(q)
    before_lines = docs.lines_snapshot(q.items, q.currency_code)
    fields = data.model_fields_set
    org = docs.load_organisation(session, q.organisation_id)
    if "valid_until" in fields:
        if data.valid_until is not None and data.valid_until < docs.today():
            raise docs.validation_error("Valid-until cannot be in the past.", "valid_until")
        q.valid_until = data.valid_until
    for name in ("payment_terms", "delivery_terms", "notes"):
        if name in fields:
            setattr(q, name, getattr(data, name))
    for name in ("billing_address_id", "delivery_address_id"):
        if name in fields:
            docs.check_address(session, org, getattr(data, name), name)
            setattr(q, name, getattr(data, name))
    if data.items is not None:
        docs.customer_for_document(session, principal, org.id, MANAGE)
        _set_lines(session, q, docs.build_lines(session, org, q.currency_code, data.items))
    session.flush()
    old, new = audit.diff(before, _snapshot(q))
    after_lines = docs.lines_snapshot(q.items, q.currency_code)
    if after_lines != before_lines:
        old["lines"], new["lines"] = before_lines, after_lines
    if new:
        audit.record(
            session,
            entity="sales.quotations",
            action="update",
            record_id=q.id,
            actor_employee_id=principal.employee_id,
            old=old,
            new=new,
        )
    return q


def status_change(
    session: Session,
    principal: Principal,
    q: Quotation,
    new_status: str,
    *,
    reason: str | None = None,
    extra: dict[str, Any] | None = None,
) -> None:
    old = q.status
    q.status = new_status
    session.flush()
    audit.record(
        session,
        entity="sales.quotations",
        action="status_change",
        record_id=q.id,
        actor_employee_id=principal.employee_id,
        old={"status": old},
        new={"status": new_status, **(extra or {})},
        reason=reason,
    )


def pending_request(session: Session, q: Quotation) -> ApprovalRequest | None:
    return session.scalars(
        select(ApprovalRequest).where(
            ApprovalRequest.quotation_id == q.id, ApprovalRequest.status == "pending"
        )
    ).first()


def latest_request(session: Session, q: Quotation) -> ApprovalRequest | None:
    return session.scalars(
        select(ApprovalRequest)
        .where(
            ApprovalRequest.quotation_id == q.id,
            ApprovalRequest.document_revision == q.revision,
        )
        .order_by(ApprovalRequest.requested_at.desc())
    ).first()


def document_snapshot(q: Quotation) -> dict[str, Any]:
    return {
        "quotation_number": q.quotation_number,
        "revision": q.revision,
        "valid_until": q.valid_until.isoformat() if q.valid_until else None,
        "payment_terms": q.payment_terms,
        "delivery_terms": q.delivery_terms,
        "lines": docs.lines_snapshot(q.items, q.currency_code),
        **docs.totals_snapshot(q, q.currency_code),
    }


def submit_quotation(
    session: Session, principal: Principal, quotation_id: uuid.UUID, if_match: str | None
) -> Quotation:
    q = get_quotation(session, principal, quotation_id, MANAGE, lock=True)
    check_if_match(if_match, q.row_version)
    _require_status(q, ("draft",), "submitted")
    _require_valid(q, "submitted")
    reasons = docs.document_reasons(pricing.load_policy(session), q.items)
    if reasons:
        docs.open_approval(
            session,
            principal,
            reasons=reasons,
            snapshot=document_snapshot(q),
            quotation_id=q.id,
            revision=q.revision,
        )
        status_change(session, principal, q, "pending_approval", extra={"reasons": reasons})
    else:
        status_change(session, principal, q, "approved", reason="No approval needed")
    return q


def send_quotation(
    session: Session,
    principal: Principal,
    quotation_id: uuid.UUID,
    data: SendRecord,
    if_match: str | None,
) -> Quotation:
    q = get_quotation(session, principal, quotation_id, MANAGE, lock=True)
    check_if_match(if_match, q.row_version)
    _require_status(q, ("approved", "sent"), "sent")
    _require_valid(q, "sent")
    q.sent_at = _now()
    status_change(session, principal, q, "sent", reason=data.note)
    return q


def accept_quotation(
    session: Session,
    principal: Principal,
    quotation_id: uuid.UUID,
    data: AcceptRecord,
    if_match: str | None,
) -> Quotation:
    q = get_quotation(session, principal, quotation_id, MANAGE, lock=True)
    check_if_match(if_match, q.row_version)
    _require_status(q, ("approved", "sent"), "accepted")
    _require_valid(q, "accepted")
    q.decided_at = _now()
    q.customer_reference = data.customer_reference
    q.customer_decision_note = data.note
    status_change(
        session,
        principal,
        q,
        "accepted",
        reason=data.note,
        extra={"customer_reference": data.customer_reference},
    )
    return q


def reject_quotation(
    session: Session,
    principal: Principal,
    quotation_id: uuid.UUID,
    reason: str,
    if_match: str | None,
) -> Quotation:
    """The customer declined the quotation."""
    q = get_quotation(session, principal, quotation_id, MANAGE, lock=True)
    check_if_match(if_match, q.row_version)
    _require_status(q, ("approved", "sent"), "marked as declined")
    q.decided_at = _now()
    q.customer_decision_note = reason
    status_change(session, principal, q, "rejected", reason=reason)
    return q


def revise_quotation(
    session: Session,
    principal: Principal,
    quotation_id: uuid.UUID,
    reason: str,
    if_match: str | None,
) -> Quotation:
    q = get_quotation(session, principal, quotation_id, MANAGE, lock=True)
    check_if_match(if_match, q.row_version)
    _require_status(q, tuple(sorted(REVISABLE)), "revised")
    approval = latest_request(session, q)
    snapshot = document_snapshot(q)
    if approval is not None:
        snapshot["approval"] = {
            "status": approval.status,
            "reasons": list(approval.reasons),
            "decided_by": str(approval.decided_by) if approval.decided_by else None,
            "decision_note": approval.decision_note,
        }
    session.add(
        QuotationRevision(
            quotation_id=q.id,
            revision=q.revision,
            status=q.status,
            snapshot=snapshot,
            reason=reason,
            revised_by=principal.employee_id,
        )
    )
    docs.cancel_pending(session, pending_request(session, q), "Quotation revised")
    q.revision += 1
    q.sent_at = None
    q.decided_at = None
    q.customer_reference = None
    q.customer_decision_note = None
    if q.valid_until is not None and q.valid_until < docs.today():
        q.valid_until = None
    status_change(session, principal, q, "draft", reason=reason, extra={"revision": q.revision})
    return q


def list_revisions(session: Session, q: Quotation) -> list[QuotationRevision]:
    return list(
        session.scalars(
            select(QuotationRevision)
            .where(QuotationRevision.quotation_id == q.id)
            .order_by(QuotationRevision.revision.desc())
        )
    )


def revisions_out(session: Session, rows: list[QuotationRevision]) -> list[RevisionOut]:
    people = docs.people_for(session, *(r.revised_by for r in rows))
    return [
        RevisionOut(
            revision=r.revision,
            status=r.status,
            reason=r.reason,
            revised_by=people.get(r.revised_by) if r.revised_by else None,
            revised_at=r.revised_at,
            snapshot=r.snapshot,
        )
        for r in rows
    ]


def convert_to_order(session: Session, principal: Principal, quotation_id: uuid.UUID) -> SalesOrder:
    q = get_quotation(session, principal, quotation_id, ORDERS_MANAGE, lock=True)
    _require_status(q, ("accepted",), "converted; record the customer's acceptance first")
    org = docs.customer_for_document(session, principal, q.organisation_id, ORDERS_MANAGE)
    order = SalesOrder(
        order_number=next_document_number(session, "sales_order", "SO"),
        organisation_id=org.id,
        quotation_id=q.id,
        billing_address_id=q.billing_address_id,
        delivery_address_id=q.delivery_address_id,
        status="draft",
        currency_code=q.currency_code,
        payment_terms=q.payment_terms,
        freight_terms=q.delivery_terms,
        customer_po_number=q.customer_reference,
        subtotal=q.subtotal,
        tax_total=q.tax_total,
        grand_total=q.grand_total,
        created_by=principal.employee_id,
    )
    order.items = [
        OrderItem(
            line_no=line.line_no,
            product_variant_id=line.product_variant_id,
            description=line.description,
            unit=line.unit,
            ordered_qty=line.quantity,
            unit_price=line.unit_price,
            list_price=line.list_price,
            discount_percent=line.discount_percent,
            tax_rate=line.tax_rate,
            tax_amount=line.tax_amount,
            line_total=line.line_total,
        )
        for line in q.items
    ]
    session.add(order)
    session.flush()
    session.add(
        OrderStatusChange(
            sales_order_id=order.id,
            old_status=None,
            new_status="draft",
            changed_by=principal.employee_id,
            reason=f"Created from quotation {q.quotation_number} (revision {q.revision})",
        )
    )
    audit.record(
        session,
        entity="sales.sales_orders",
        action="insert",
        record_id=order.id,
        actor_employee_id=principal.employee_id,
        new={
            "order_number": order.order_number,
            "quotation_id": q.id,
            "organisation_id": org.id,
            "status": "draft",
            **docs.totals_snapshot(order, order.currency_code),
        },
    )
    status_change(session, principal, q, "converted", extra={"sales_order_id": str(order.id)})
    return order


def order_for(session: Session, q: Quotation) -> SalesOrder | None:
    return session.scalars(
        select(SalesOrder)
        .where(SalesOrder.quotation_id == q.id, SalesOrder.status != "cancelled")
        .order_by(SalesOrder.created_at.desc())
    ).first()


def quotations_out(session: Session, rows: list[Quotation]) -> list[QuotationOut]:
    if not rows:
        return []
    policy = pricing.load_policy(session)
    orgs = {
        o.id: o
        for o in session.scalars(
            select(Organisation).where(Organisation.id.in_({r.organisation_id for r in rows}))
        )
    }
    ids = [r.id for r in rows]
    requests: dict[uuid.UUID, ApprovalRequest] = {}
    for request in session.scalars(
        select(ApprovalRequest)
        .where(ApprovalRequest.quotation_id.in_(ids))
        .order_by(ApprovalRequest.requested_at)
    ):
        q = next(r for r in rows if r.id == request.quotation_id)
        if request.document_revision == q.revision:
            requests[q.id] = request
    orders = {
        o.quotation_id: o
        for o in session.scalars(
            select(SalesOrder).where(
                SalesOrder.quotation_id.in_(ids), SalesOrder.status != "cancelled"
            )
        )
    }
    people = docs.people_for(
        session,
        *(r.created_by for r in rows),
        *(a.requested_by for a in requests.values()),
        *(a.decided_by for a in requests.values()),
    )
    out: list[QuotationOut] = []
    for q in rows:
        reasons = docs.document_reasons(policy, q.items)
        order = orders.get(q.id)
        out.append(
            QuotationOut(
                id=q.id,
                quotation_number=q.quotation_number,
                revision=q.revision,
                status=q.status,  # type: ignore[arg-type]
                organisation_id=q.organisation_id,
                organisation_name=orgs[q.organisation_id].legal_name,
                currency=q.currency_code,
                valid_until=q.valid_until,
                expired=is_expired(q),
                payment_terms=q.payment_terms,
                delivery_terms=q.delivery_terms,
                notes=q.notes,
                billing_address_id=q.billing_address_id,
                delivery_address_id=q.delivery_address_id,
                items=docs.lines_out(policy, q.items, q.currency_code),
                subtotal=docs.money_out(q.subtotal, q.currency_code),
                tax_total=docs.money_out(q.tax_total, q.currency_code),
                total=docs.money_out(q.grand_total, q.currency_code),
                lines_without_tax_rate=sum(1 for line in q.items if line.tax_rate is None),
                needs_approval=bool(reasons),
                approval_reasons=reasons,
                approval=docs.approval_summary(requests.get(q.id), people),
                customer_reference=q.customer_reference,
                sent_at=q.sent_at,
                decided_at=q.decided_at,
                customer_decision_note=q.customer_decision_note,
                sales_order_id=order.id if order else None,
                sales_order_number=order.order_number if order else None,
                created_by=people.get(q.created_by) if q.created_by else None,
                created_at=q.created_at,
                updated_at=q.updated_at,
                version=q.row_version,
            )
        )
    return out


def one_out(session: Session, q: Quotation) -> QuotationOut:
    return quotations_out(session, [q])[0]
