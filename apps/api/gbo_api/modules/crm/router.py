"""CRM endpoints. Spec-defined paths follow OpenAPI v1.0; additions are proposals
documented in docs/api/openapi-changes.md."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy import select

from gbo_api.modules.audit import service as audit
from gbo_api.modules.crm import leads as lead_svc
from gbo_api.modules.crm import organisations as org_svc
from gbo_api.modules.crm.common import assignable_employees
from gbo_api.modules.crm.models import LeadSource, Territory
from gbo_api.modules.crm.schemas import (
    ActivityCreate,
    ActivityList,
    ActivityOut,
    AddressCreate,
    AddressList,
    AddressOut,
    ContactCreate,
    ContactList,
    ContactOut,
    ContactPatch,
    Customer360,
    DuplicateResolve,
    EmployeeRef,
    EmployeeRefList,
    LeadCaptureResult,
    LeadConvertRequest,
    LeadConvertResult,
    LeadCreate,
    LeadDetail,
    LeadPage,
    LeadPatch,
    LeadSourceList,
    LeadSourceOut,
    LeadStatus,
    OrganisationCreate,
    OrganisationOut,
    OrganisationPage,
    OrganisationPatch,
    TerritoryCreate,
    TerritoryList,
    TerritoryOut,
)
from gbo_api.modules.identity.dependencies import CurrentPrincipal, require_permission
from gbo_api.modules.identity.models import Employee
from gbo_api.modules.identity.principal import Principal
from gbo_api.shared.concurrency import IfMatchHeader, etag
from gbo_api.shared.database import DbSession
from gbo_api.shared.errors import error_body, forbidden
from gbo_api.shared.idempotency import (
    IdempotencyKeyHeader,
    OptionalIdempotencyKeyHeader,
    maybe_idempotent,
    run_idempotent,
)
from gbo_api.shared.pagination import Pagination

router = APIRouter(tags=["CRM"])


ReadOrgs = Annotated[Principal, Depends(require_permission(org_svc.READ))]
ManageOrgs = Annotated[Principal, Depends(require_permission(org_svc.MANAGE))]
ReadLeads = Annotated[Principal, Depends(require_permission(lead_svc.READ))]
CaptureLeads = Annotated[Principal, Depends(require_permission(lead_svc.CAPTURE))]
ManageLeads = Annotated[Principal, Depends(require_permission(lead_svc.MANAGE))]
AssignLeads = Annotated[Principal, Depends(require_permission(lead_svc.ASSIGN))]
ConvertLeads = Annotated[Principal, Depends(require_permission(lead_svc.CONVERT))]
ReviewDuplicates = Annotated[Principal, Depends(require_permission(lead_svc.REVIEW))]
ManageTerritories = Annotated[
    Principal, Depends(require_permission("crm.territories.manage", company_wide=True))
]

_CONFLICT: dict[int | str, dict[str, Any]] = {
    409: {"description": "Conflict, possible duplicate, or Idempotency-Key reuse."}
}
_PRECONDITION: dict[int | str, dict[str, Any]] = {
    412: {"description": "Record changed since it was read (If-Match mismatch)."}
}


def _crm_reader(request: Request, principal: CurrentPrincipal) -> Principal:
    if not (principal.has_permission(lead_svc.READ) or principal.has_permission(org_svc.READ)):
        raise forbidden()
    return principal


CrmReader = Annotated[Principal, Depends(_crm_reader)]


def _out(model: BaseModel) -> dict[str, Any]:
    """Omit nulls: the supplied OpenAPI schemas do not declare nullable fields."""
    return model.model_dump(mode="json", exclude_none=True)


def _idem(
    request: Request,
    session: DbSession,
    principal: Principal,
    key: str | None,
    body: Any,
    operation: Callable[[], tuple[int, Any, dict[str, str]]],
    *,
    required: bool,
) -> JSONResponse:
    runner = run_idempotent if required else maybe_idempotent
    return runner(
        session,
        principal_key=principal.principal_key,
        key=key,  # type: ignore[arg-type]
        method=request.method,
        path=request.url.path,
        body=body,
        ttl_hours=request.app.state.settings.idempotency_ttl_hours,
        operation=operation,
    )


# --- reference data --------------------------------------------------------------------
@router.get(
    "/lead-sources",
    response_model_exclude_none=True,
    response_model=LeadSourceList,
    summary="List lead sources",
)
def list_lead_sources(session: DbSession, _: CrmReader) -> LeadSourceList:
    rows = session.scalars(select(LeadSource).order_by(LeadSource.name))
    return LeadSourceList(
        items=[
            LeadSourceOut(id=s.id, code=s.code, name=s.name, is_active=s.is_active) for s in rows
        ]
    )


def _territory_out(t: Territory) -> TerritoryOut:
    return TerritoryOut(
        id=t.id,
        name=t.name,
        territory_type=t.territory_type,
        parent_id=t.parent_id,
        country_code=t.country_code,
        is_active=t.is_active,
    )


@router.get(
    "/territories",
    response_model_exclude_none=True,
    response_model=TerritoryList,
    summary="List territories",
)
def list_territories(session: DbSession, _: CrmReader) -> TerritoryList:
    rows = session.scalars(select(Territory).order_by(Territory.territory_type, Territory.name))
    return TerritoryList(items=[_territory_out(t) for t in rows])


@router.post(
    "/territories",
    status_code=201,
    response_model_exclude_none=True,
    response_model=TerritoryOut,
    responses=_CONFLICT,
    summary="Create a territory",
)
def create_territory(
    request: Request,
    body: TerritoryCreate,
    session: DbSession,
    principal: ManageTerritories,
    idempotency_key: IdempotencyKeyHeader,
) -> JSONResponse:
    def operation() -> tuple[int, Any, dict[str, str]]:
        from gbo_api.modules.crm.common import require_territory

        if body.parent_id is not None:
            require_territory(session, body.parent_id, "parent_id")
        territory = Territory(**body.model_dump(), is_active=True)
        session.add(territory)
        session.flush()
        audit.record(
            session,
            entity="core.territories",
            action="insert",
            record_id=territory.id,
            actor_employee_id=principal.employee_id,
            new=body.model_dump(),
        )
        return 201, _out(_territory_out(territory)), {}

    return _idem(request, session, principal, idempotency_key, body, operation, required=True)


@router.get(
    "/lead-assignees",
    response_model_exclude_none=True,
    response_model=EmployeeRefList,
    summary="Active employees who can be assigned leads",
)
def list_assignees(session: DbSession, _: AssignLeads) -> EmployeeRefList:
    rows = session.scalars(assignable_employees().order_by(Employee.full_name))
    return EmployeeRefList(
        items=[
            EmployeeRef(id=e.id, full_name=e.full_name, employee_code=e.employee_code) for e in rows
        ]
    )


# --- organisations ----------------------------------------------------------------------
@router.get(
    "/organisations",
    response_model_exclude_none=True,
    response_model=OrganisationPage,
    summary="Search organisations",
)
def list_organisations(
    session: DbSession,
    page: Pagination,
    principal: ReadOrgs,
    q: Annotated[str | None, Query(max_length=200)] = None,
    organisation_type: Annotated[str | None, Query(max_length=40)] = None,
    status: Annotated[str | None, Query(max_length=20)] = None,
) -> OrganisationPage:
    rows, total = org_svc.list_organisations(
        session, principal, page, q=q, organisation_type=organisation_type, status=status
    )
    return OrganisationPage(items=org_svc.orgs_out(session, rows), meta=page.meta(total))


@router.post(
    "/organisations",
    status_code=201,
    response_model_exclude_none=True,
    response_model=OrganisationOut,
    responses=_CONFLICT,
    summary="Create an organisation/customer account",
)
def create_organisation(
    request: Request,
    body: OrganisationCreate,
    session: DbSession,
    principal: ManageOrgs,
    idempotency_key: IdempotencyKeyHeader,
    acknowledge_duplicates: Annotated[
        bool,
        Query(description="Create even though possible duplicates were found (audited)."),
    ] = False,
) -> JSONResponse:
    def operation() -> tuple[int, Any, dict[str, str]]:
        org = org_svc.create_organisation(
            session, principal, body, acknowledge_duplicates=acknowledge_duplicates
        )
        return (
            201,
            _out(org_svc.one_out(session, org)),
            {"ETag": etag(org.row_version), "Location": f"/api/v1/organisations/{org.id}"},
        )

    return _idem(request, session, principal, idempotency_key, body, operation, required=True)


@router.get(
    "/organisations/{organisation_id}",
    response_model_exclude_none=True,
    response_model=OrganisationOut,
    summary="Get organisation details",
)
def get_organisation(
    organisation_id: uuid.UUID, session: DbSession, response: Response, principal: ReadOrgs
) -> OrganisationOut:
    org = org_svc.get_organisation(session, principal, organisation_id)
    response.headers["ETag"] = etag(org.row_version)
    return org_svc.one_out(session, org)


@router.patch(
    "/organisations/{organisation_id}",
    response_model_exclude_none=True,
    response_model=OrganisationOut,
    responses={**_PRECONDITION, **_CONFLICT},
    summary="Update organisation",
)
def update_organisation(
    organisation_id: uuid.UUID,
    body: OrganisationPatch,
    session: DbSession,
    response: Response,
    principal: ManageOrgs,
    if_match: IfMatchHeader = None,
) -> OrganisationOut:
    org = org_svc.update_organisation(session, principal, organisation_id, body, if_match)
    session.commit()
    response.headers["ETag"] = etag(org.row_version)
    return org_svc.one_out(session, org)


@router.get(
    "/organisations/{organisation_id}/360",
    response_model_exclude_none=True,
    response_model=Customer360,
    summary="Customer 360: account, contacts, addresses, leads and activity history",
)
def customer_360(
    organisation_id: uuid.UUID, session: DbSession, principal: ReadOrgs
) -> Customer360:
    org = org_svc.get_organisation(session, principal, organisation_id)
    leads = org_svc.leads_for(session, org.id)
    activities = org_svc.activities_for(session, org.id)
    return Customer360(
        organisation=org_svc.one_out(session, org),
        contacts=[org_svc.contact_out(c) for c in org_svc.list_contacts(session, org.id)],
        addresses=[org_svc.address_out(a) for a in org_svc.list_addresses(session, org.id)],
        leads=lead_svc.leads_out(session, leads) if principal.has_permission(lead_svc.READ) else [],
        activities=lead_svc.activities_out(session, activities)
        if principal.has_permission(lead_svc.READ)
        else [],
        not_yet_available=org_svc.NOT_YET_AVAILABLE,
    )


@router.get(
    "/organisations/{organisation_id}/contacts",
    response_model_exclude_none=True,
    response_model=ContactList,
    summary="List organisation contacts",
)
def list_contacts(
    organisation_id: uuid.UUID, session: DbSession, principal: ReadOrgs
) -> ContactList:
    org = org_svc.get_organisation(session, principal, organisation_id)
    return ContactList(
        items=[org_svc.contact_out(c) for c in org_svc.list_contacts(session, org.id)]
    )


@router.post(
    "/organisations/{organisation_id}/contacts",
    status_code=201,
    response_model_exclude_none=True,
    response_model=ContactOut,
    summary="Add a contact to an organisation",
)
def add_contact(
    request: Request,
    organisation_id: uuid.UUID,
    body: ContactCreate,
    session: DbSession,
    principal: ManageOrgs,
    idempotency_key: OptionalIdempotencyKeyHeader = None,
) -> JSONResponse:
    def operation() -> tuple[int, Any, dict[str, str]]:
        org = org_svc.get_organisation(session, principal, organisation_id, org_svc.MANAGE)
        contact = org_svc.add_contact(session, principal, org, body)
        return 201, _out(org_svc.contact_out(contact)), {"ETag": etag(contact.row_version)}

    return _idem(request, session, principal, idempotency_key, body, operation, required=False)


@router.patch(
    "/contacts/{contact_id}",
    response_model_exclude_none=True,
    response_model=ContactOut,
    responses=_PRECONDITION,
    summary="Update a contact",
)
def update_contact(
    contact_id: uuid.UUID,
    body: ContactPatch,
    session: DbSession,
    response: Response,
    principal: ManageOrgs,
    if_match: IfMatchHeader = None,
) -> ContactOut:
    contact = org_svc.update_contact(session, principal, contact_id, body, if_match)
    session.commit()
    response.headers["ETag"] = etag(contact.row_version)
    return org_svc.contact_out(contact)


@router.get(
    "/organisations/{organisation_id}/addresses",
    response_model_exclude_none=True,
    response_model=AddressList,
    summary="List organisation addresses",
)
def list_addresses(
    organisation_id: uuid.UUID, session: DbSession, principal: ReadOrgs
) -> AddressList:
    org = org_svc.get_organisation(session, principal, organisation_id)
    return AddressList(
        items=[org_svc.address_out(a) for a in org_svc.list_addresses(session, org.id)]
    )


@router.post(
    "/organisations/{organisation_id}/addresses",
    status_code=201,
    response_model_exclude_none=True,
    response_model=AddressOut,
    summary="Add an address to an organisation",
)
def add_address(
    request: Request,
    organisation_id: uuid.UUID,
    body: AddressCreate,
    session: DbSession,
    principal: ManageOrgs,
    idempotency_key: OptionalIdempotencyKeyHeader = None,
) -> JSONResponse:
    def operation() -> tuple[int, Any, dict[str, str]]:
        org = org_svc.get_organisation(session, principal, organisation_id, org_svc.MANAGE)
        address = org_svc.add_address(session, principal, org, body)
        return 201, _out(org_svc.address_out(address)), {"ETag": etag(address.row_version)}

    return _idem(request, session, principal, idempotency_key, body, operation, required=False)


# --- leads -----------------------------------------------------------------------------
@router.get(
    "/leads",
    response_model_exclude_none=True,
    response_model=LeadPage,
    summary="Search and filter leads",
)
def list_leads(
    session: DbSession,
    page: Pagination,
    principal: ReadLeads,
    q: Annotated[str | None, Query(max_length=200)] = None,
    status: Annotated[list[LeadStatus] | None, Query()] = None,
    owner_id: uuid.UUID | None = None,
    unassigned: bool = False,
    source: Annotated[str | None, Query(max_length=40)] = None,
    territory_id: uuid.UUID | None = None,
    due_before: Annotated[
        datetime | None, Query(description="Follow-up queue: open leads due by this time.")
    ] = None,
    duplicate_check: Annotated[
        str | None, Query(pattern="^(new_record|possible_duplicate|reviewed)$")
    ] = None,
) -> LeadPage:
    rows, total = lead_svc.list_leads(
        session,
        principal,
        page,
        q=q,
        status=list(status) if status else None,
        owner_id=owner_id,
        unassigned=unassigned,
        source=source,
        territory_id=territory_id,
        due_before=due_before,
        duplicate_check=duplicate_check,
    )
    return LeadPage(items=lead_svc.leads_out(session, rows), meta=page.meta(total))


@router.post(
    "/leads",
    status_code=201,
    response_model_exclude_none=True,
    response_model=LeadCaptureResult,
    responses={**_CONFLICT, 422: {"description": "Validation error."}},
    summary="Capture a lead",
)
def capture_lead(
    request: Request,
    body: LeadCreate,
    session: DbSession,
    principal: CaptureLeads,
    idempotency_key: IdempotencyKeyHeader,
) -> JSONResponse:
    def operation() -> tuple[int, Any, dict[str, str]]:
        result = lead_svc.capture_lead(session, principal, body)
        payload = LeadCaptureResult(
            lead=lead_svc.leads_out(session, [result.lead])[0],
            duplicate_check=result.duplicate_check,  # type: ignore[arg-type]
            possible_matches=lead_svc.capture_matches_out(result.matches),
        )
        return (
            201,
            _out(payload),
            {
                "ETag": etag(result.lead.row_version),
                "Location": f"/api/v1/leads/{result.lead.id}",
            },
        )

    return _idem(request, session, principal, idempotency_key, body, operation, required=True)


@router.get(
    "/leads/{lead_id}",
    response_model_exclude_none=True,
    response_model=LeadDetail,
    summary="Get lead record",
)
def get_lead(
    lead_id: uuid.UUID, session: DbSession, response: Response, principal: ReadLeads
) -> LeadDetail:
    lead = lead_svc.get_lead(session, principal, lead_id)
    response.headers["ETag"] = etag(lead.row_version)
    return lead_svc.detail_out(session, lead)


@router.patch(
    "/leads/{lead_id}",
    response_model_exclude_none=True,
    response_model=LeadDetail,
    responses={**_PRECONDITION, **_CONFLICT},
    summary="Update lead status, owner or details",
)
def update_lead(
    lead_id: uuid.UUID,
    body: LeadPatch,
    session: DbSession,
    response: Response,
    principal: ManageLeads,
    if_match: IfMatchHeader = None,
) -> LeadDetail:
    lead = lead_svc.update_lead(session, principal, lead_id, body, if_match)
    session.commit()
    response.headers["ETag"] = etag(lead.row_version)
    return lead_svc.detail_out(session, lead)


@router.get(
    "/leads/{lead_id}/activities",
    response_model_exclude_none=True,
    response_model=ActivityList,
    summary="List lead activities",
)
def list_activities(lead_id: uuid.UUID, session: DbSession, principal: ReadLeads) -> ActivityList:
    lead = lead_svc.get_lead(session, principal, lead_id)
    return ActivityList(
        items=lead_svc.activities_out(session, lead_svc.list_activities(session, lead))
    )


@router.post(
    "/leads/{lead_id}/activities",
    status_code=201,
    response_model_exclude_none=True,
    response_model=ActivityOut,
    summary="Record a call, meeting, message or follow-up",
)
def add_activity(
    request: Request,
    lead_id: uuid.UUID,
    body: ActivityCreate,
    session: DbSession,
    principal: ManageLeads,
    idempotency_key: OptionalIdempotencyKeyHeader = None,
) -> JSONResponse:
    def operation() -> tuple[int, Any, dict[str, str]]:
        activity = lead_svc.add_activity(session, principal, lead_id, body)
        return 201, _out(lead_svc.activities_out(session, [activity])[0]), {}

    return _idem(request, session, principal, idempotency_key, body, operation, required=False)


@router.post(
    "/leads/{lead_id}/duplicate-matches/{match_id}/resolve",
    response_model_exclude_none=True,
    response_model=LeadDetail,
    responses=_CONFLICT,
    summary="Confirm or dismiss a possible duplicate",
)
def resolve_duplicate(
    lead_id: uuid.UUID,
    match_id: uuid.UUID,
    body: DuplicateResolve,
    session: DbSession,
    principal: ReviewDuplicates,
) -> LeadDetail:
    lead = lead_svc.resolve_match(session, principal, lead_id, match_id, body)
    session.commit()
    return lead_svc.detail_out(session, lead)


@router.post(
    "/leads/{lead_id}/duplicate-check",
    response_model_exclude_none=True,
    response_model=LeadDetail,
    responses=_CONFLICT,
    summary="Re-run duplicate matching for an open lead",
)
def recheck_duplicates(
    lead_id: uuid.UUID, session: DbSession, principal: ManageLeads
) -> LeadDetail:
    lead = lead_svc.recheck_duplicates(session, principal, lead_id)
    session.commit()
    return lead_svc.detail_out(session, lead)


@router.post(
    "/leads/{lead_id}/convert",
    response_model_exclude_none=True,
    response_model=LeadConvertResult,
    responses=_CONFLICT,
    summary="Convert qualified lead into an organisation/customer",
)
def convert_lead(
    request: Request,
    lead_id: uuid.UUID,
    body: LeadConvertRequest,
    session: DbSession,
    principal: ConvertLeads,
    idempotency_key: IdempotencyKeyHeader,
) -> JSONResponse:
    def operation() -> tuple[int, Any, dict[str, str]]:
        try:
            return 200, _out(lead_svc.convert_lead(session, principal, lead_id, body)), {}
        except lead_svc.NewDuplicatesFound as found:
            # The new matches are committed as pending review; the conversion is not.
            error = org_svc.possible_duplicate_error(
                found.candidates,
                "Possible existing customers were found. They have been added to this lead's "
                "duplicate review; resolve them, or link the lead to the existing account.",
            )
            return 409, error_body(error.code, error.message, error.details), {}

    return _idem(request, session, principal, idempotency_key, body, operation, required=True)
