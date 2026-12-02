"""Lead capture, duplicate review, follow-up, activities and conversion (build prompt 8A)."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session, selectinload

from gbo_api.modules.audit import service as audit
from gbo_api.modules.crm import normalise, scoping
from gbo_api.modules.crm import organisations as orgs
from gbo_api.modules.crm.common import employee_refs, require_assignable_employee, require_territory
from gbo_api.modules.crm.duplicates import (
    CLOSED_LEAD_STATUSES,
    Candidate,
    MatchKeys,
    find_lead_matches,
    find_organisation_matches,
    lead_keys,
    lock_keys,
)
from gbo_api.modules.crm.models import (
    Activity,
    Contact,
    DuplicateMatch,
    Lead,
    LeadSource,
    Organisation,
)
from gbo_api.modules.crm.schemas import (
    ActivityCreate,
    ActivityOut,
    CaptureMatch,
    ContactCreate,
    DuplicateMatchOut,
    DuplicateResolve,
    EmployeeRef,
    LeadConvertRequest,
    LeadConvertResult,
    LeadCreate,
    LeadDetail,
    LeadOut,
    LeadPatch,
)
from gbo_api.modules.identity.principal import Principal
from gbo_api.shared.concurrency import check_if_match
from gbo_api.shared.errors import ApiError, conflict, forbidden, not_found
from gbo_api.shared.numbering import next_document_number
from gbo_api.shared.pagination import PageParams

READ = "crm.leads.read"
CAPTURE = "crm.leads.capture"
MANAGE = "crm.leads.manage"
ASSIGN = "crm.leads.assign"
CONVERT = "crm.leads.convert"
REVIEW = "crm.duplicates.review"

# Allowed manual status changes. `converted` is only reachable through conversion.
TRANSITIONS: dict[str, frozenset[str]] = {
    "new": frozenset({"assigned", "contacted", "qualified", "lost", "junk"}),
    "assigned": frozenset({"contacted", "qualified", "lost", "junk"}),
    "contacted": frozenset({"qualified", "lost", "junk"}),
    "qualified": frozenset({"contacted", "lost", "junk"}),
    "lost": frozenset({"contacted"}),
    "junk": frozenset({"contacted"}),
    "converted": frozenset(),
}
ACTIVITY_SUBJECTS = {
    "call": "Call",
    "whatsapp": "WhatsApp message",
    "email": "Email",
    "meeting": "Meeting",
    "visit": "Visit",
    "note": "Note",
    "task": "Task",
}
_AUDITED = (
    "contact_name",
    "phone",
    "email",
    "organisation_name",
    "organisation_type",
    "gstin",
    "source_detail",
    "campaign",
    "crop_interest",
    "status",
    "assigned_to",
    "priority",
    "territory_id",
    "notes",
    "next_follow_up_at",
    "lost_reason",
    "duplicate_status",
    "matched_organisation_id",
    "organisation_id",
    "contact_id",
)


def _snapshot(lead: Lead) -> dict[str, Any]:
    return {f: getattr(lead, f) for f in _AUDITED}


# --- output -------------------------------------------------------------------------------
def lead_out(lead: Lead, people: dict[uuid.UUID, EmployeeRef]) -> LeadOut:
    return LeadOut(
        id=lead.id,
        lead_number=lead.lead_number,
        name=lead.contact_name,
        phone=lead.phone,
        email=lead.email,
        organisation_name=lead.organisation_name,
        organisation_type=lead.organisation_type,
        gstin=lead.gstin,
        source=lead.source.code if lead.source else None,
        source_name=lead.source.name if lead.source else None,
        source_detail=lead.source_detail,
        campaign=lead.campaign,
        crop_interest=list(lead.crop_interest or []),
        territory_id=lead.territory_id,
        owner_id=lead.assigned_to,
        owner=people.get(lead.assigned_to) if lead.assigned_to else None,
        status=lead.status,  # type: ignore[arg-type]
        priority=lead.priority,
        next_follow_up_at=lead.next_follow_up_at,
        notes=lead.notes,
        lost_reason=lead.lost_reason,
        duplicate_check=lead.duplicate_status,  # type: ignore[arg-type]
        matched_organisation_id=lead.matched_organisation_id,
        organisation_id=lead.organisation_id,
        contact_id=lead.contact_id,
        converted_at=lead.converted_at,
        created_at=lead.created_at,
        updated_at=lead.updated_at,
        created_by=lead.created_by,
        version=lead.row_version,
    )


def leads_out(session: Session, leads: list[Lead]) -> list[LeadOut]:
    people = employee_refs(session, (lead.assigned_to for lead in leads))
    return [lead_out(lead, people) for lead in leads]


def detail_out(session: Session, lead: Lead) -> LeadDetail:
    matches = list(lead.matches)
    org_ids = {m.matched_organisation_id for m in matches if m.matched_organisation_id}
    lead_ids = {m.matched_lead_id for m in matches if m.matched_lead_id}
    org_names: dict[uuid.UUID, str] = (
        dict(
            session.execute(
                select(Organisation.id, Organisation.legal_name).where(Organisation.id.in_(org_ids))
            )
            .tuples()
            .all()  # a list of pairs; dict(Result) would treat the Result as a mapping
        )
        if org_ids
        else {}
    )
    lead_labels = {
        row.id: f"{row.lead_number} · {row.contact_name or row.organisation_name or ''}".strip(" ·")
        for row in (
            session.execute(
                select(Lead.id, Lead.lead_number, Lead.contact_name, Lead.organisation_name).where(
                    Lead.id.in_(lead_ids)
                )
            )
            if lead_ids
            else []
        )
    }
    people = employee_refs(session, [lead.assigned_to, *(m.resolved_by for m in matches)])
    base = lead_out(lead, people)
    return LeadDetail(
        **base.model_dump(),
        possible_matches=[
            DuplicateMatchOut(
                id=m.id,
                organisation_id=m.matched_organisation_id,
                lead_id=m.matched_lead_id,
                label=(
                    org_names.get(m.matched_organisation_id, "")
                    if m.matched_organisation_id
                    else lead_labels.get(m.matched_lead_id, "")
                ),
                match_reason=", ".join(sorted(m.match_reasons)),
                reasons=sorted(m.match_reasons),
                status=m.status,  # type: ignore[arg-type]
                resolved_by=people.get(m.resolved_by) if m.resolved_by else None,
                resolved_at=m.resolved_at,
                resolution_note=m.resolution_note,
            )
            for m in matches
        ],
    )


def activity_out(a: Activity, people: dict[uuid.UUID, EmployeeRef]) -> ActivityOut:
    creator = people.get(a.created_by) if a.created_by else None
    return ActivityOut(
        id=a.id,
        lead_id=a.lead_id,
        organisation_id=a.organisation_id,
        activity_type=a.activity_type,
        subject=a.subject,
        notes=a.notes,
        outcome=a.outcome,
        occurred_at=a.occurred_at,
        next_follow_up_at=a.next_follow_up_at,
        assigned_to=a.owner_employee_id,
        status=a.status,
        created_by=a.created_by,
        created_by_name=creator.full_name if creator else None,
        created_at=a.created_at,
    )


def activities_out(session: Session, items: list[Activity]) -> list[ActivityOut]:
    people = employee_refs(session, (a.created_by for a in items))
    return [activity_out(a, people) for a in items]


# --- loading -----------------------------------------------------------------------------
def _load(session: Session, lead_id: uuid.UUID, *, lock: bool = False) -> Lead:
    query = select(Lead).where(Lead.id == lead_id).options(selectinload(Lead.matches))
    if lock:
        query = query.with_for_update(of=Lead)
    lead = session.scalars(query).first()
    if lead is None:
        raise not_found("Lead not found.")
    return lead


def get_lead(
    session: Session, principal: Principal, lead_id: uuid.UUID, permission: str = READ
) -> Lead:
    lead = _load(session, lead_id)
    scoping.require_lead(session, principal, permission, lead)
    return lead


def _locked_in_scope(
    session: Session, principal: Principal, lead_id: uuid.UUID, permission: str
) -> Lead:
    lead = _load(session, lead_id, lock=True)
    # Must be visible to read and in scope for the action.
    scoping.require_lead(session, principal, READ, lead)
    if not scoping.lead_in_scope(session, principal, permission, lead):
        raise forbidden()
    return lead


# --- capture -----------------------------------------------------------------------------
@dataclass
class CaptureResult:
    lead: Lead
    duplicate_check: str
    matches: list[Candidate]


def _source(session: Session, code: str) -> LeadSource:
    source = session.scalars(
        select(LeadSource).where(LeadSource.code == code, LeadSource.is_active)
    ).first()
    if source is None:
        raise ApiError(
            422, "VALIDATION_ERROR", f"Unknown lead source '{code}'.", details={"field": "source"}
        )
    return source


def _record_matches(session: Session, lead: Lead, candidates: list[Candidate]) -> int:
    """Store new pending matches; skip pairs already recorded (any status). Returns new count."""
    existing = {(m.matched_organisation_id, m.matched_lead_id) for m in lead.matches}
    added = 0
    for c in candidates:
        if (c.organisation_id, c.lead_id) in existing:
            continue
        match = DuplicateMatch(
            lead_id=lead.id,
            matched_organisation_id=c.organisation_id,
            matched_lead_id=c.lead_id,
            match_reasons=sorted(c.reasons),
            status="pending",
        )
        session.add(match)
        lead.matches.append(match)
        added += 1
    if any(m.status == "pending" for m in lead.matches):
        lead.duplicate_status = "possible_duplicate"
    return added


def capture_lead(session: Session, principal: Principal, data: LeadCreate) -> CaptureResult:
    source = _source(session, data.source)
    if data.territory_id is not None:
        require_territory(session, data.territory_id)
    owner = data.owner_id
    if owner is not None and owner != principal.employee_id:
        if not principal.has_permission(ASSIGN):
            raise forbidden("You can only assign new leads to yourself.")
        require_assignable_employee(session, owner, "owner_id")

    lead = Lead(
        contact_name=data.name,
        phone=data.phone,
        phone_normalised=normalise.phone(data.phone),
        email=str(data.email) if data.email else None,
        email_normalised=normalise.email(str(data.email) if data.email else None),
        organisation_name=data.organisation_name,
        organisation_name_normalised=normalise.organisation_name(data.organisation_name),
        organisation_type=data.organisation_type,
        gstin=normalise.gstin(data.gstin),
        source_id=source.id,
        source_detail=data.source_detail,
        campaign=data.campaign,
        crop_interest=data.crop_interest,
        interested_products=[],
        territory_id=data.territory_id,
        assigned_to=owner,
        priority=data.priority,
        next_follow_up_at=data.next_follow_up_at,
        notes=data.notes,
        created_by=principal.employee_id,
        duplicate_status="new_record",
        matches=[],
    )
    # A capturer who could not otherwise see the new lead becomes its owner.
    if owner is None and not scoping.lead_in_scope(session, principal, READ, lead):
        lead.assigned_to = principal.employee_id
    lead.status = "assigned" if lead.assigned_to else "new"
    lead.source = source

    keys = lead_keys(lead)
    lock_keys(session, keys)
    candidates = find_organisation_matches(session, keys) + find_lead_matches(session, keys)
    lead.lead_number = next_document_number(session, "lead", "LD")
    session.add(lead)
    session.flush()
    _record_matches(session, lead, candidates)
    session.flush()
    audit.record(
        session,
        entity="crm.leads",
        action="insert",
        record_id=lead.id,
        actor_employee_id=principal.employee_id,
        new={
            "lead_number": lead.lead_number,
            "source": source.code,
            "contact_name": lead.contact_name,
            "phone": lead.phone,
            "email": lead.email,
            "organisation_name": lead.organisation_name,
            **_snapshot(lead),
        },
    )
    # D2 default: never auto-merge, so `matched_existing` is not produced.
    check = "possible_duplicate" if candidates else "new_record"
    return CaptureResult(lead=lead, duplicate_check=check, matches=candidates)


def capture_matches_out(candidates: list[Candidate]) -> list[CaptureMatch]:
    return [
        CaptureMatch(
            organisation_id=c.organisation_id,
            lead_id=c.lead_id,
            match_reason=", ".join(sorted(c.reasons)),
            label=c.label,
        )
        for c in candidates
    ]


# --- list --------------------------------------------------------------------------------
def list_leads(
    session: Session,
    principal: Principal,
    page: PageParams,
    *,
    q: str | None,
    status: list[str] | None,
    owner_id: uuid.UUID | None,
    unassigned: bool,
    source: str | None,
    territory_id: uuid.UUID | None,
    due_before: datetime | None,
    duplicate_check: str | None,
) -> tuple[list[Lead], int]:
    query = select(Lead).where(scoping.lead_filter(session, principal, READ))
    if q:
        like = f"%{q.strip()}%"
        conditions = [
            Lead.lead_number.ilike(like),
            Lead.contact_name.ilike(like),
            Lead.organisation_name.ilike(like),
            Lead.email_normalised == normalise.email(q),
            Lead.gstin == normalise.gstin(q),
        ]
        phone = normalise.phone(q)
        if phone:
            conditions.append(Lead.phone_normalised == phone)
        query = query.where(or_(*conditions))
    if status:
        query = query.where(Lead.status.in_(status))
    if owner_id:
        query = query.where(Lead.assigned_to == owner_id)
    if unassigned:
        query = query.where(Lead.assigned_to.is_(None))
    if source:
        query = query.where(
            Lead.source_id.in_(select(LeadSource.id).where(LeadSource.code == source))
        )
    if territory_id:
        query = query.where(Lead.territory_id == territory_id)
    if duplicate_check:
        query = query.where(Lead.duplicate_status == duplicate_check)
    if due_before:
        query = query.where(
            Lead.next_follow_up_at <= due_before, Lead.status.not_in(CLOSED_LEAD_STATUSES)
        )
        order = (Lead.next_follow_up_at.asc(), Lead.id)
    else:
        order = (Lead.created_at.desc(), Lead.id)  # type: ignore[assignment]
    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = session.scalars(query.order_by(*order).offset(page.offset).limit(page.page_size)).all()
    return list(rows), total


# --- update ------------------------------------------------------------------------------
def update_lead(
    session: Session,
    principal: Principal,
    lead_id: uuid.UUID,
    data: LeadPatch,
    if_match: str | None,
) -> Lead:
    lead = _locked_in_scope(session, principal, lead_id, MANAGE)
    check_if_match(if_match, lead.row_version)
    if lead.status == "converted":
        raise conflict("A converted lead cannot be changed.", "LEAD_CONVERTED")
    before = _snapshot(lead)
    fields = data.model_fields_set

    if "owner_id" in fields and data.owner_id != lead.assigned_to:
        claiming = data.owner_id == principal.employee_id and lead.assigned_to is None
        if not (claiming or principal.has_permission(ASSIGN)):
            raise forbidden("You cannot reassign this lead.")
        if data.owner_id is not None:
            require_assignable_employee(session, data.owner_id, "owner_id")
        lead.assigned_to = data.owner_id
        if "status" not in fields:
            if lead.status == "new" and lead.assigned_to is not None:
                lead.status = "assigned"
            elif lead.status == "assigned" and lead.assigned_to is None:
                lead.status = "new"

    if "status" in fields and data.status is not None and data.status != lead.status:
        if data.status not in TRANSITIONS[lead.status]:
            raise conflict(
                f"A lead cannot move from '{lead.status}' to '{data.status}'.",
                "INVALID_TRANSITION",
                details={"allowed": sorted(TRANSITIONS[lead.status])},
            )
        if data.status == "assigned" and lead.assigned_to is None:
            raise ApiError(422, "VALIDATION_ERROR", "Choose an owner before marking it assigned.")
        if data.status in ("lost", "junk"):
            reason = data.lost_reason if "lost_reason" in fields else lead.lost_reason
            if not reason:
                raise ApiError(
                    422,
                    "VALIDATION_ERROR",
                    "Give a reason when closing a lead.",
                    details={"field": "lost_reason"},
                )
        if lead.status in ("lost", "junk"):
            lead.lost_reason = None
        lead.status = data.status

    keys_before = lead_keys(lead)
    _apply_contact_details(lead, data, fields)
    if lead_keys(lead) != keys_before and lead.status not in CLOSED_LEAD_STATUSES:
        _rematch(session, principal, lead)

    if "territory_id" in fields:
        if data.territory_id is not None:
            require_territory(session, data.territory_id)
        lead.territory_id = data.territory_id
    if "priority" in fields and data.priority is not None:
        lead.priority = data.priority
    if "notes" in fields:
        lead.notes = data.notes
    if "next_follow_up_at" in fields:
        lead.next_follow_up_at = data.next_follow_up_at
    if "lost_reason" in fields and lead.status in ("lost", "junk"):
        lead.lost_reason = data.lost_reason

    old, new = audit.diff(before, _snapshot(lead))
    if new:
        session.flush()
        audit.record(
            session,
            entity="crm.leads",
            action="status_change" if set(new) <= {"status", "lost_reason"} else "update",
            record_id=lead.id,
            actor_employee_id=principal.employee_id,
            old=old,
            new=new,
        )
    return lead


def _apply_contact_details(lead: Lead, data: LeadPatch, fields: set[str]) -> None:
    if "name" in fields and data.name is not None:
        lead.contact_name = data.name
    if "phone" in fields:
        lead.phone = data.phone
        lead.phone_normalised = normalise.phone(data.phone)
    if "email" in fields:
        lead.email = str(data.email) if data.email else None
        lead.email_normalised = normalise.email(lead.email)
    if "organisation_name" in fields:
        lead.organisation_name = data.organisation_name
        lead.organisation_name_normalised = normalise.organisation_name(data.organisation_name)
    if "organisation_type" in fields:
        lead.organisation_type = data.organisation_type
    if "gstin" in fields:
        lead.gstin = normalise.gstin(data.gstin)
    if "source_detail" in fields:
        lead.source_detail = data.source_detail
    if "campaign" in fields:
        lead.campaign = data.campaign
    if "crop_interest" in fields and data.crop_interest is not None:
        lead.crop_interest = data.crop_interest
    if not lead.phone and not lead.email:
        raise ApiError(
            422,
            "VALIDATION_ERROR",
            "Keep a phone number or an email address so duplicates can be found.",
            details={"field": "phone"},
        )


def _rematch(session: Session, principal: Principal, lead: Lead) -> None:
    """Match keys changed: drop pending matches that no longer apply, record new ones."""
    keys = lead_keys(lead)
    lock_keys(session, keys)
    candidates = find_organisation_matches(session, keys) + find_lead_matches(
        session, keys, exclude_lead_id=lead.id
    )
    current = {(c.organisation_id, c.lead_id) for c in candidates}
    now = datetime.now(UTC)
    for match in lead.matches:
        if (
            match.status == "pending"
            and (
                match.matched_organisation_id,
                match.matched_lead_id,
            )
            not in current
        ):
            match.status = "dismissed"
            match.resolved_by = principal.employee_id
            match.resolved_at = now
            match.resolution_note = "No longer matches after the lead's details were corrected."
    _record_matches(session, lead, candidates)
    if any(m.status == "pending" for m in lead.matches):
        lead.duplicate_status = "possible_duplicate"
    elif lead.matches:
        lead.duplicate_status = "reviewed"
    else:
        lead.duplicate_status = "new_record"


# --- activities --------------------------------------------------------------------------
def list_activities(session: Session, lead: Lead) -> list[Activity]:
    return list(
        session.scalars(
            select(Activity)
            .where(Activity.lead_id == lead.id)
            .order_by(func.coalesce(Activity.occurred_at, Activity.created_at).desc())
        )
    )


def add_activity(
    session: Session, principal: Principal, lead_id: uuid.UUID, data: ActivityCreate
) -> Activity:
    lead = _locked_in_scope(session, principal, lead_id, MANAGE)
    owner = data.assigned_to or principal.employee_id
    if owner != principal.employee_id:
        if not principal.has_permission(ASSIGN):
            raise forbidden("You cannot assign activities to other people.")
        require_assignable_employee(session, owner, "assigned_to")
    now = datetime.now(UTC)
    if data.activity_type != "task" and data.occurred_at > now + timedelta(minutes=5):
        raise ApiError(
            422,
            "VALIDATION_ERROR",
            "occurred_at is in the future. Use next_follow_up_at to plan a follow-up.",
            details={"field": "occurred_at"},
        )
    done = data.activity_type != "task" or data.occurred_at <= now
    activity = Activity(
        lead_id=lead.id,
        organisation_id=lead.organisation_id,
        contact_id=lead.contact_id,
        owner_employee_id=owner,
        activity_type=data.activity_type,
        subject=data.subject or ACTIVITY_SUBJECTS[data.activity_type],
        notes=data.notes,
        outcome=data.outcome,
        occurred_at=data.occurred_at,
        due_at=None if done else data.occurred_at,
        completed_at=data.occurred_at if done else None,
        next_follow_up_at=data.next_follow_up_at,
        status="completed" if done else "open",
        created_by=principal.employee_id,
    )
    session.add(activity)
    if data.next_follow_up_at is not None and lead.status not in CLOSED_LEAD_STATUSES:
        lead.next_follow_up_at = data.next_follow_up_at
    session.flush()
    audit.record(
        session,
        entity="crm.activities",
        action="insert",
        record_id=activity.id,
        actor_employee_id=principal.employee_id,
        new={
            "lead_id": lead.id,
            "activity_type": activity.activity_type,
            "subject": activity.subject,
            "occurred_at": activity.occurred_at,
            "next_follow_up_at": activity.next_follow_up_at,
        },
    )
    return activity


# --- duplicate review --------------------------------------------------------------------
def resolve_match(
    session: Session,
    principal: Principal,
    lead_id: uuid.UUID,
    match_id: uuid.UUID,
    data: DuplicateResolve,
) -> Lead:
    lead = _locked_in_scope(session, principal, lead_id, REVIEW)
    match = next((m for m in lead.matches if m.id == match_id), None)
    if match is None:
        raise not_found("Duplicate match not found.")
    if match.status != "pending":
        raise conflict("This match has already been reviewed.", "ALREADY_REVIEWED")
    if lead.status == "converted":
        raise conflict("A converted lead cannot be reviewed.", "LEAD_CONVERTED")
    before = _snapshot(lead)
    match.status = data.decision
    match.resolved_by = principal.employee_id
    match.resolved_at = datetime.now(UTC)
    match.resolution_note = data.note

    if data.decision == "confirmed" and match.matched_organisation_id:
        lead.matched_organisation_id = match.matched_organisation_id
        # The lead belongs to one existing customer; other organisation matches are moot.
        for other in lead.matches:
            if other is not match and other.status == "pending" and other.matched_organisation_id:
                other.status = "dismissed"
                other.resolved_by = principal.employee_id
                other.resolved_at = match.resolved_at
                other.resolution_note = "Superseded by confirmed match"
    elif data.decision == "confirmed" and match.matched_lead_id:
        duplicate_of = session.get(Lead, match.matched_lead_id)
        lead.status = "junk"
        lead.lost_reason = f"Duplicate of {duplicate_of.lead_number if duplicate_of else 'lead'}"
        for other in lead.matches:
            if other is not match and other.status == "pending":
                other.status = "dismissed"
                other.resolved_by = principal.employee_id
                other.resolved_at = match.resolved_at
                other.resolution_note = "Lead closed as a duplicate"

    if not any(m.status == "pending" for m in lead.matches):
        lead.duplicate_status = "reviewed"
    session.flush()
    audit.record(
        session,
        entity="crm.lead_duplicate_matches",
        action="status_change",
        record_id=match.id,
        actor_employee_id=principal.employee_id,
        old={"status": "pending"},
        new={"status": match.status, "lead_id": lead.id, "note": data.note},
    )
    old, new = audit.diff(before, _snapshot(lead))
    if new:
        audit.record(
            session,
            entity="crm.leads",
            action="update",
            record_id=lead.id,
            actor_employee_id=principal.employee_id,
            old=old,
            new=new,
            reason="Duplicate review",
        )
    return lead


def recheck_duplicates(session: Session, principal: Principal, lead_id: uuid.UUID) -> Lead:
    """Re-run matching (for example after new customers were created since capture)."""
    lead = _locked_in_scope(session, principal, lead_id, MANAGE)
    if lead.status in CLOSED_LEAD_STATUSES:
        raise conflict("Closed leads are not re-checked.", "LEAD_CLOSED")
    keys = lead_keys(lead)
    candidates = find_organisation_matches(session, keys) + find_lead_matches(
        session, keys, exclude_lead_id=lead.id
    )
    if _record_matches(session, lead, candidates):
        session.flush()
        audit.record(
            session,
            entity="crm.leads",
            action="update",
            record_id=lead.id,
            actor_employee_id=principal.employee_id,
            new={"duplicate_status": lead.duplicate_status},
            reason="Duplicate re-check found new possible matches",
        )
    return lead


# --- conversion --------------------------------------------------------------------------
class NewDuplicatesFound(Exception):
    """Conversion found matches nobody has reviewed; they were recorded as pending."""

    def __init__(self, candidates: list[Candidate]) -> None:
        super().__init__("possible duplicates")
        self.candidates = candidates


def _contact_from_lead(lead: Lead) -> ContactCreate:
    return ContactCreate(
        name=lead.contact_name or "Contact",
        phone=lead.phone,
        email=lead.email,
        is_primary=False,
    )


def _ensure_contact(
    session: Session,
    principal: Principal,
    org: Organisation,
    data: ContactCreate,
) -> Contact:
    keys = MatchKeys.of(
        phones=[normalise.phone(data.phone), normalise.phone(data.whatsapp)],
        emails=[normalise.email(str(data.email) if data.email else None)],
    )
    existing = orgs.find_contact(session, org.id, keys)
    if existing is not None:
        return existing
    return orgs.add_contact(session, principal, org, data)


def convert_lead(
    session: Session, principal: Principal, lead_id: uuid.UUID, data: LeadConvertRequest
) -> LeadConvertResult:
    lead = _locked_in_scope(session, principal, lead_id, CONVERT)
    if lead.status == "converted":
        raise conflict("This lead has already been converted.", "LEAD_ALREADY_CONVERTED")
    if lead.status != "qualified":
        raise conflict(
            "Only qualified leads can be converted. Mark it qualified first.",
            "LEAD_NOT_QUALIFIED",
        )
    pending = [m for m in lead.matches if m.status == "pending"]
    if pending:
        raise conflict(
            "This lead has possible duplicates waiting for review.",
            "DUPLICATE_REVIEW_PENDING",
            details={"pending_matches": [str(m.id) for m in pending]},
        )
    before = _snapshot(lead)

    if data.existing_organisation_id is not None:
        org = orgs._load(session, data.existing_organisation_id, lock=True)
        confirmed = lead.matched_organisation_id == org.id
        if not confirmed and not scoping.organisation_in_scope(session, principal, orgs.READ, org):
            raise not_found("Organisation not found.")
        if org.status == "blocked":
            raise conflict("This customer account is blocked.", "ORGANISATION_BLOCKED")
        contact = _ensure_contact(
            session, principal, org, data.primary_contact or _contact_from_lead(lead)
        )
        result = "linked_existing"
    else:
        assert data.create_organisation is not None and data.primary_contact is not None
        new_org = data.create_organisation
        keys = MatchKeys.of(
            phones=[
                normalise.phone(new_org.phone),
                normalise.phone(data.primary_contact.phone),
                normalise.phone(data.primary_contact.whatsapp),
                lead.phone_normalised,
            ],
            emails=[
                normalise.email(str(new_org.email) if new_org.email else None),
                normalise.email(
                    str(data.primary_contact.email) if data.primary_contact.email else None
                ),
                lead.email_normalised,
            ],
            gstins=[normalise.gstin(new_org.gstin), lead.gstin],
            names=[normalise.organisation_name(new_org.name), lead.organisation_name_normalised],
        )
        lock_keys(session, keys)
        dismissed = {m.matched_organisation_id for m in lead.matches if m.status == "dismissed"}
        candidates = [
            c
            for c in find_organisation_matches(session, keys)
            if c.organisation_id not in dismissed
        ]
        if candidates:
            _record_matches(session, lead, candidates)
            session.flush()
            raise NewDuplicatesFound(candidates)
        if new_org.territory_id is None and lead.territory_id is not None:
            new_org = new_org.model_copy(update={"territory_id": lead.territory_id})
        org = orgs.build_organisation(
            session, principal, new_org, owner_id=lead.assigned_to or principal.employee_id
        )
        contact = orgs.add_contact(
            session,
            principal,
            org,
            data.primary_contact.model_copy(update={"is_primary": True}),
        )
        result = "created_new"

    lead.status = "converted"
    lead.converted_at = datetime.now(UTC)
    lead.organisation_id = org.id
    lead.contact_id = contact.id
    lead.next_follow_up_at = None
    # Preserve history: the lead's activities now appear on the customer timeline.
    session.execute(
        update(Activity)
        .where(Activity.lead_id == lead.id, Activity.organisation_id.is_(None))
        .values(organisation_id=org.id, row_version=Activity.row_version + 1)
        .execution_options(synchronize_session="fetch")
    )
    if org.status == "prospect":
        org.status = "active"
    session.flush()
    old, new = audit.diff(before, _snapshot(lead))
    audit.record(
        session,
        entity="crm.leads",
        action="status_change",
        record_id=lead.id,
        actor_employee_id=principal.employee_id,
        old=old,
        new={**new, "result": result},
        reason="Lead converted",
    )
    return LeadConvertResult(
        lead_id=lead.id,
        organisation_id=org.id,
        contact_id=contact.id,
        result=result,  # type: ignore[arg-type]
    )
