"""Approval requests for quotations and sales orders, and the approval policy.

D6 default (docs/decisions/0006-sales-provisional-rules.md): holders of
`sales.approvals.decide` approve or reject; nobody decides their own request.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from gbo_api.modules.audit import service as audit
from gbo_api.modules.crm.models import Organisation
from gbo_api.modules.identity.principal import Principal
from gbo_api.modules.sales import documents as docs
from gbo_api.modules.sales import orders as order_svc
from gbo_api.modules.sales import quotations as quote_svc
from gbo_api.modules.sales import scoping
from gbo_api.modules.sales.models import ApprovalPolicy, ApprovalRequest, Quotation, SalesOrder
from gbo_api.modules.sales.schemas import ApprovalDecision, ApprovalOut, PolicyOut, PolicyPatch
from gbo_api.shared.concurrency import check_if_match
from gbo_api.shared.errors import conflict, forbidden, not_found
from gbo_api.shared.numbering import BUSINESS_TZ
from gbo_api.shared.pagination import PageParams

DECIDE = "sales.approvals.decide"
POLICY = "sales.approval_policy.manage"


def _organisation_id(session: Session, request: ApprovalRequest) -> uuid.UUID:
    if request.quotation_id is not None:
        return session.get_one(Quotation, request.quotation_id).organisation_id
    assert request.sales_order_id is not None
    return session.get_one(SalesOrder, request.sales_order_id).organisation_id


def _scope_filter(session: Session, principal: Principal):  # type: ignore[no-untyped-def]
    quotations = select(Quotation.id).where(
        scoping.document_filter(session, principal, DECIDE, Quotation.organisation_id)
    )
    orders = select(SalesOrder.id).where(
        scoping.document_filter(session, principal, DECIDE, SalesOrder.organisation_id)
    )
    return ApprovalRequest.quotation_id.in_(quotations) | ApprovalRequest.sales_order_id.in_(orders)


def list_requests(
    session: Session,
    principal: Principal,
    page: PageParams,
    *,
    status: list[str] | None,
    document_type: str | None,
) -> tuple[list[ApprovalRequest], int]:
    query = select(ApprovalRequest).where(_scope_filter(session, principal))
    if status:
        query = query.where(ApprovalRequest.status.in_(status))
    if document_type == "quotation":
        query = query.where(ApprovalRequest.quotation_id.is_not(None))
    elif document_type == "sales_order":
        query = query.where(ApprovalRequest.sales_order_id.is_not(None))
    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = session.scalars(
        query.order_by(ApprovalRequest.requested_at.desc(), ApprovalRequest.id)
        .offset(page.offset)
        .limit(page.page_size)
    ).all()
    return list(rows), total


def get_request(
    session: Session, principal: Principal, request_id: uuid.UUID, *, lock: bool = False
) -> ApprovalRequest:
    query = select(ApprovalRequest).where(ApprovalRequest.id == request_id)
    if lock:
        query = query.with_for_update()
    request = session.scalars(query).first()
    if request is None:
        raise not_found("Approval request not found.")
    org = docs.load_organisation(session, _organisation_id(session, request))
    scoping.require_document(session, principal, DECIDE, org, None, "Approval request")
    return request


def decide(
    session: Session,
    principal: Principal,
    request_id: uuid.UUID,
    data: ApprovalDecision,
    if_match: str | None,
) -> ApprovalRequest:
    request = get_request(session, principal, request_id, lock=True)
    check_if_match(if_match, request.row_version)
    if request.status != "pending":
        raise conflict(
            f"This request is already {request.status}.",
            "INVALID_STATUS",
            details={"status": request.status},
        )
    if request.requested_by == principal.employee_id:
        raise forbidden("You cannot decide your own approval request.", "SELF_APPROVAL")
    approve = data.decision == "approve"
    request.status = "approved" if approve else "rejected"
    request.decided_by = principal.employee_id
    request.decided_at = datetime.now(BUSINESS_TZ)
    request.decision_note = data.note
    session.flush()
    audit.record(
        session,
        entity="sales.approval_requests",
        action="status_change",
        record_id=request.id,
        actor_employee_id=principal.employee_id,
        old={"status": "pending"},
        new={"status": request.status, "reasons": list(request.reasons)},
        reason=data.note,
    )
    if request.quotation_id is not None:
        q = quote_svc.get_quotation(session, principal, request.quotation_id, DECIDE, lock=True)
        if q.status != "pending_approval" or q.revision != request.document_revision:
            raise conflict("The quotation has changed since approval was requested.", "STALE")
        quote_svc.status_change(
            session,
            principal,
            q,
            "approved" if approve else "draft",
            reason=data.note or "Approved",
            extra={"approval_request_id": str(request.id)},
        )
    else:
        assert request.sales_order_id is not None
        o = order_svc.get_order(session, principal, request.sales_order_id, DECIDE, lock=True)
        if o.status != "pending_approval":
            raise conflict("The order has changed since approval was requested.", "STALE")
        order_svc.set_status(
            session,
            principal,
            o,
            "confirmed" if approve else "draft",
            reason=("Prices approved" if approve else "Prices rejected")
            + (f": {data.note}" if data.note else ""),
            extra={"approval_request_id": str(request.id)},
        )
    return request


def requests_out(session: Session, rows: list[ApprovalRequest]) -> list[ApprovalOut]:
    if not rows:
        return []
    quotations = {
        q.id: q
        for q in session.scalars(
            select(Quotation).where(
                Quotation.id.in_({r.quotation_id for r in rows if r.quotation_id})
            )
        )
    }
    orders = {
        o.id: o
        for o in session.scalars(
            select(SalesOrder).where(
                SalesOrder.id.in_({r.sales_order_id for r in rows if r.sales_order_id})
            )
        )
    }
    org_ids = {q.organisation_id for q in quotations.values()} | {
        o.organisation_id for o in orders.values()
    }
    org_names: dict[uuid.UUID, str] = dict(
        session.execute(
            select(Organisation.id, Organisation.legal_name).where(Organisation.id.in_(org_ids))
        )
        .tuples()
        .all()
    )
    people = docs.people_for(
        session, *(r.requested_by for r in rows), *(r.decided_by for r in rows)
    )
    out: list[ApprovalOut] = []
    for r in rows:
        if r.quotation_id is not None:
            q = quotations[r.quotation_id]
            kind, doc_id, number, org_id = "quotation", q.id, q.quotation_number, q.organisation_id
        else:
            assert r.sales_order_id is not None
            o = orders[r.sales_order_id]
            kind, doc_id, number, org_id = "sales_order", o.id, o.order_number, o.organisation_id
        out.append(
            ApprovalOut(
                id=r.id,
                status=r.status,  # type: ignore[arg-type]
                reasons=list(r.reasons),
                requested_by=people.get(r.requested_by),
                requested_at=r.requested_at,
                decided_by=people.get(r.decided_by) if r.decided_by else None,
                decided_at=r.decided_at,
                decision_note=r.decision_note,
                document_type=kind,  # type: ignore[arg-type]
                document_id=doc_id,
                document_number=number,
                document_revision=r.document_revision,
                organisation_id=org_id,
                organisation_name=org_names.get(org_id, ""),
                snapshot=r.snapshot,
                version=r.row_version,
            )
        )
    return out


# --- policy ----------------------------------------------------------------------------
def get_policy(session: Session) -> ApprovalPolicy:
    policy = session.get(ApprovalPolicy, True)
    if policy is None:
        raise not_found("The approval policy is missing; re-run migrations.")
    return policy


def policy_out(session: Session, policy: ApprovalPolicy) -> PolicyOut:
    people = docs.people_for(session, policy.updated_by)
    return PolicyOut(
        discount_free_limit_percent=f"{policy.discount_free_limit_percent:f}",
        require_approval_without_list_price=policy.require_approval_without_list_price,
        updated_by=people.get(policy.updated_by) if policy.updated_by else None,
        updated_at=policy.updated_at,
        version=policy.row_version,
    )


def update_policy(
    session: Session, principal: Principal, data: PolicyPatch, if_match: str | None
) -> ApprovalPolicy:
    policy = session.scalars(
        select(ApprovalPolicy).where(ApprovalPolicy.id.is_(True)).with_for_update()
    ).first()
    if policy is None:
        raise not_found("The approval policy is missing; re-run migrations.")
    check_if_match(if_match, policy.row_version)
    before = {
        "discount_free_limit_percent": policy.discount_free_limit_percent,
        "require_approval_without_list_price": policy.require_approval_without_list_price,
    }
    for name in data.model_fields_set:
        setattr(policy, name, getattr(data, name))
    policy.updated_by = principal.employee_id
    session.flush()
    old, new = audit.diff(
        before,
        {
            "discount_free_limit_percent": policy.discount_free_limit_percent,
            "require_approval_without_list_price": policy.require_approval_without_list_price,
        },
    )
    if new:
        audit.record(
            session,
            entity="sales.approval_policy",
            action="update",
            record_id=None,
            actor_employee_id=principal.employee_id,
            old=old,
            new=new,
        )
    return policy
