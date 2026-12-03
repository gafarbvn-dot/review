"""Products, pricing, quotations, sales orders and approvals endpoints.

Spec-defined paths follow OpenAPI v1.0; additions are proposals documented in
docs/api/openapi-changes.md.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from gbo_api.modules.crm import scoping as crm_scoping
from gbo_api.modules.identity.dependencies import CurrentPrincipal, require_permission
from gbo_api.modules.identity.principal import Principal
from gbo_api.modules.sales import approvals as approval_svc
from gbo_api.modules.sales import documents as docs
from gbo_api.modules.sales import orders as order_svc
from gbo_api.modules.sales import products as product_svc
from gbo_api.modules.sales import quotations as quote_svc
from gbo_api.modules.sales.schemas import (
    AcceptRecord,
    ApprovalDecision,
    ApprovalOut,
    ApprovalPage,
    ApprovalStatus,
    CategoryCreate,
    CategoryList,
    CategoryOut,
    OrderStatus,
    PolicyOut,
    PolicyPatch,
    PriceListCreate,
    PriceListDetail,
    PriceListList,
    PriceListPatch,
    PriceSet,
    ProductCreate,
    ProductOut,
    ProductPage,
    ProductPatch,
    QuotationCreate,
    QuotationOut,
    QuotationPage,
    QuotationPatch,
    QuotationStatus,
    ReasonIn,
    RevisionList,
    SalesOrderCreate,
    SalesOrderOut,
    SalesOrderPage,
    SalesOrderPatch,
    SellableVariantList,
    SendRecord,
    StatusHistory,
    VariantCreate,
    VariantOut,
    VariantPatch,
)
from gbo_api.shared.concurrency import IfMatchHeader, etag
from gbo_api.shared.database import DbSession
from gbo_api.shared.errors import forbidden
from gbo_api.shared.idempotency import (
    IdempotencyKeyHeader,
    OptionalIdempotencyKeyHeader,
    maybe_idempotent,
    run_idempotent,
)
from gbo_api.shared.pagination import Pagination

router = APIRouter()

ReadProducts = Annotated[Principal, Depends(require_permission(product_svc.READ))]
ManageProducts = Annotated[Principal, Depends(require_permission(product_svc.MANAGE))]
ManagePricing = Annotated[Principal, Depends(require_permission(product_svc.PRICING))]
ReadQuotes = Annotated[Principal, Depends(require_permission(quote_svc.READ))]
ManageQuotes = Annotated[Principal, Depends(require_permission(quote_svc.MANAGE))]
ReadOrders = Annotated[Principal, Depends(require_permission(order_svc.READ))]
ManageOrders = Annotated[Principal, Depends(require_permission(order_svc.MANAGE))]
AmendOrders = Annotated[Principal, Depends(require_permission(order_svc.AMEND))]
DecideApprovals = Annotated[Principal, Depends(require_permission(approval_svc.DECIDE))]
ManagePolicy = Annotated[
    Principal, Depends(require_permission(approval_svc.POLICY, company_wide=True))
]

_CONFLICT: dict[int | str, dict[str, Any]] = {
    409: {"description": "Conflict: wrong status, duplicate, or Idempotency-Key reuse."}
}
_PRECONDITION: dict[int | str, dict[str, Any]] = {
    412: {"description": "Record changed since it was read (If-Match mismatch)."}
}
_ACTION = {**_CONFLICT, **_PRECONDITION}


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


# --- product master ------------------------------------------------------------------------
@router.get(
    "/product-categories",
    tags=["Products"],
    response_model_exclude_none=True,
    response_model=CategoryList,
    summary="List product categories",
)
def list_categories(session: DbSession, _: ReadProducts) -> CategoryList:
    return CategoryList(items=product_svc.list_categories(session))


@router.post(
    "/product-categories",
    tags=["Products"],
    status_code=201,
    response_model_exclude_none=True,
    response_model=CategoryOut,
    responses=_CONFLICT,
    summary="Create a product category",
)
def create_category(
    request: Request,
    body: CategoryCreate,
    session: DbSession,
    principal: ManageProducts,
    idempotency_key: OptionalIdempotencyKeyHeader = None,
) -> JSONResponse:
    def operation() -> tuple[int, Any, dict[str, str]]:
        return 201, _out(product_svc.create_category(session, principal, body)), {}

    return _idem(request, session, principal, idempotency_key, body, operation, required=False)


@router.get(
    "/products",
    tags=["Products"],
    response_model_exclude_none=True,
    response_model=ProductPage,
    summary="Search product catalogue",
)
def list_products(
    session: DbSession,
    page: Pagination,
    _: ReadProducts,
    q: Annotated[str | None, Query(max_length=200)] = None,
    active: bool | None = None,
) -> ProductPage:
    rows, total = product_svc.list_products(session, page, q=q, active=active)
    return ProductPage(items=product_svc.products_out(session, rows), meta=page.meta(total))


@router.post(
    "/products",
    tags=["Products"],
    status_code=201,
    response_model_exclude_none=True,
    response_model=ProductOut,
    responses=_CONFLICT,
    summary="Create product master",
)
def create_product(
    request: Request,
    body: ProductCreate,
    session: DbSession,
    principal: ManageProducts,
    idempotency_key: OptionalIdempotencyKeyHeader = None,
) -> JSONResponse:
    def operation() -> tuple[int, Any, dict[str, str]]:
        product = product_svc.create_product(session, principal, body)
        session.refresh(product, ["variants"])
        return (
            201,
            _out(product_svc.products_out(session, [product])[0]),
            {"ETag": etag(product.row_version), "Location": f"/api/v1/products/{product.id}"},
        )

    return _idem(request, session, principal, idempotency_key, body, operation, required=False)


@router.get(
    "/products/{product_id}",
    tags=["Products"],
    response_model_exclude_none=True,
    response_model=ProductOut,
    summary="Get product details",
)
def get_product(
    product_id: uuid.UUID, session: DbSession, response: Response, _: ReadProducts
) -> ProductOut:
    product = product_svc.get_product(session, product_id)
    response.headers["ETag"] = etag(product.row_version)
    return product_svc.products_out(session, [product])[0]


@router.patch(
    "/products/{product_id}",
    tags=["Products"],
    response_model_exclude_none=True,
    response_model=ProductOut,
    responses=_PRECONDITION,
    summary="Update product master",
)
def update_product(
    product_id: uuid.UUID,
    body: ProductPatch,
    session: DbSession,
    response: Response,
    principal: ManageProducts,
    if_match: IfMatchHeader = None,
) -> ProductOut:
    product = product_svc.update_product(session, principal, product_id, body, if_match)
    session.commit()
    response.headers["ETag"] = etag(product.row_version)
    return product_svc.products_out(session, [product_svc.get_product(session, product_id)])[0]


@router.post(
    "/products/{product_id}/variants",
    tags=["Products"],
    status_code=201,
    response_model_exclude_none=True,
    response_model=VariantOut,
    responses=_CONFLICT,
    summary="Add a pack/variant to a product",
)
def add_variant(
    request: Request,
    product_id: uuid.UUID,
    body: VariantCreate,
    session: DbSession,
    principal: ManageProducts,
    idempotency_key: OptionalIdempotencyKeyHeader = None,
) -> JSONResponse:
    def operation() -> tuple[int, Any, dict[str, str]]:
        variant = product_svc.add_variant(session, principal, product_id, body)
        return 201, _out(product_svc.variant_out(variant)), {"ETag": etag(variant.row_version)}

    return _idem(request, session, principal, idempotency_key, body, operation, required=False)


@router.patch(
    "/product-variants/{variant_id}",
    tags=["Products"],
    response_model_exclude_none=True,
    response_model=VariantOut,
    responses=_ACTION,
    summary="Update a product variant",
)
def update_variant(
    variant_id: uuid.UUID,
    body: VariantPatch,
    session: DbSession,
    response: Response,
    principal: ManageProducts,
    if_match: IfMatchHeader = None,
) -> VariantOut:
    variant = product_svc.update_variant(session, principal, variant_id, body, if_match)
    session.commit()
    response.headers["ETag"] = etag(variant.row_version)
    return product_svc.variant_out(variant)


# --- price lists ---------------------------------------------------------------------------
@router.get(
    "/price-lists",
    tags=["Products"],
    response_model_exclude_none=True,
    response_model=PriceListList,
    summary="List price lists",
)
def list_price_lists(session: DbSession, _: ReadProducts) -> PriceListList:
    return PriceListList(items=product_svc.list_price_lists(session))


@router.post(
    "/price-lists",
    tags=["Products"],
    status_code=201,
    response_model_exclude_none=True,
    response_model=PriceListDetail,
    summary="Create a price list",
)
def create_price_list(
    request: Request,
    body: PriceListCreate,
    session: DbSession,
    principal: ManagePricing,
    idempotency_key: OptionalIdempotencyKeyHeader = None,
) -> JSONResponse:
    def operation() -> tuple[int, Any, dict[str, str]]:
        pl = product_svc.create_price_list(session, principal, body)
        return (
            201,
            _out(product_svc.price_list_detail(session, pl.id)),
            {"ETag": etag(pl.row_version)},
        )

    return _idem(request, session, principal, idempotency_key, body, operation, required=False)


@router.get(
    "/price-lists/{price_list_id}",
    tags=["Products"],
    response_model_exclude_none=True,
    response_model=PriceListDetail,
    summary="Get a price list with its prices",
)
def get_price_list(
    price_list_id: uuid.UUID, session: DbSession, response: Response, _: ReadProducts
) -> PriceListDetail:
    detail = product_svc.price_list_detail(session, price_list_id)
    response.headers["ETag"] = etag(detail.version)
    return detail


@router.patch(
    "/price-lists/{price_list_id}",
    tags=["Products"],
    response_model_exclude_none=True,
    response_model=PriceListDetail,
    responses=_PRECONDITION,
    summary="Rename, re-date or deactivate a price list",
)
def update_price_list(
    price_list_id: uuid.UUID,
    body: PriceListPatch,
    session: DbSession,
    principal: ManagePricing,
    if_match: IfMatchHeader = None,
) -> PriceListDetail:
    product_svc.update_price_list(session, principal, price_list_id, body, if_match)
    session.commit()
    return product_svc.price_list_detail(session, price_list_id)


@router.put(
    "/price-lists/{price_list_id}/items/{variant_id}",
    tags=["Products"],
    response_model_exclude_none=True,
    response_model=PriceListDetail,
    summary="Set a variant's list price",
)
def set_price(
    price_list_id: uuid.UUID,
    variant_id: uuid.UUID,
    body: PriceSet,
    session: DbSession,
    principal: ManagePricing,
) -> PriceListDetail:
    product_svc.set_price(session, principal, price_list_id, variant_id, body.unit_price)
    session.commit()
    return product_svc.price_list_detail(session, price_list_id)


@router.delete(
    "/price-lists/{price_list_id}/items/{variant_id}",
    tags=["Products"],
    response_model_exclude_none=True,
    response_model=PriceListDetail,
    summary="Remove a variant from a price list",
)
def remove_price(
    price_list_id: uuid.UUID, variant_id: uuid.UUID, session: DbSession, principal: ManagePricing
) -> PriceListDetail:
    product_svc.remove_price(session, principal, price_list_id, variant_id)
    session.commit()
    return product_svc.price_list_detail(session, price_list_id)


def _seller(request: Request, principal: CurrentPrincipal) -> Principal:
    if not (
        principal.has_permission(quote_svc.MANAGE) or principal.has_permission(order_svc.MANAGE)
    ):
        raise forbidden()
    return principal


@router.get(
    "/sellable-variants",
    tags=["Products"],
    response_model_exclude_none=True,
    response_model=SellableVariantList,
    summary="Active variants with the customer's list price",
)
def sellable_variants(
    session: DbSession,
    principal: Annotated[Principal, Depends(_seller)],
    organisation_id: uuid.UUID | None = None,
    currency: Annotated[str, Query(pattern=r"^[A-Z]{3}$")] = "INR",
    q: Annotated[str | None, Query(max_length=200)] = None,
) -> SellableVariantList:
    org = None
    if organisation_id is not None:
        org = docs.load_organisation(session, organisation_id)
        if not any(
            crm_scoping.organisation_in_scope(session, principal, perm, org)
            for perm in (quote_svc.MANAGE, order_svc.MANAGE)
        ):
            raise docs.validation_error("Unknown customer account.", "organisation_id")
    return SellableVariantList(
        currency=currency, items=product_svc.sellable_variants(session, org, currency, q)
    )


# --- quotations ----------------------------------------------------------------------------
@router.get(
    "/quotations",
    tags=["Sales"],
    response_model_exclude_none=True,
    response_model=QuotationPage,
    summary="Search quotations",
)
def list_quotations(
    session: DbSession,
    page: Pagination,
    principal: ReadQuotes,
    organisation_id: uuid.UUID | None = None,
    status: Annotated[list[QuotationStatus] | None, Query()] = None,
    q: Annotated[str | None, Query(max_length=200)] = None,
) -> QuotationPage:
    rows, total = quote_svc.list_quotations(
        session,
        principal,
        page,
        organisation_id=organisation_id,
        status=list(status) if status else None,
        q=q,
    )
    return QuotationPage(items=quote_svc.quotations_out(session, rows), meta=page.meta(total))


@router.post(
    "/quotations",
    tags=["Sales"],
    status_code=201,
    response_model_exclude_none=True,
    response_model=QuotationOut,
    responses={**_CONFLICT, 422: {"description": "Validation error."}},
    summary="Create quotation",
)
def create_quotation(
    request: Request,
    body: QuotationCreate,
    session: DbSession,
    principal: ManageQuotes,
    idempotency_key: IdempotencyKeyHeader,
) -> JSONResponse:
    def operation() -> tuple[int, Any, dict[str, str]]:
        quotation = quote_svc.create_quotation(session, principal, body)
        return (
            201,
            _out(quote_svc.one_out(session, quotation)),
            {
                "ETag": etag(quotation.row_version),
                "Location": f"/api/v1/quotations/{quotation.id}",
            },
        )

    return _idem(request, session, principal, idempotency_key, body, operation, required=True)


def _quotation_response(session: DbSession, response: Response, quotation: Any) -> QuotationOut:
    session.commit()
    response.headers["ETag"] = etag(quotation.row_version)
    return quote_svc.one_out(session, quotation)


@router.get(
    "/quotations/{quotation_id}",
    tags=["Sales"],
    response_model_exclude_none=True,
    response_model=QuotationOut,
    summary="Get a quotation",
)
def get_quotation(
    quotation_id: uuid.UUID, session: DbSession, response: Response, principal: ReadQuotes
) -> QuotationOut:
    quotation = quote_svc.get_quotation(session, principal, quotation_id)
    response.headers["ETag"] = etag(quotation.row_version)
    return quote_svc.one_out(session, quotation)


@router.patch(
    "/quotations/{quotation_id}",
    tags=["Sales"],
    response_model_exclude_none=True,
    response_model=QuotationOut,
    responses=_ACTION,
    summary="Edit a draft quotation",
)
def update_quotation(
    quotation_id: uuid.UUID,
    body: QuotationPatch,
    session: DbSession,
    response: Response,
    principal: ManageQuotes,
    if_match: IfMatchHeader = None,
) -> QuotationOut:
    quotation = quote_svc.update_quotation(session, principal, quotation_id, body, if_match)
    return _quotation_response(session, response, quotation)


@router.post(
    "/quotations/{quotation_id}/submit",
    tags=["Sales"],
    response_model_exclude_none=True,
    response_model=QuotationOut,
    responses=_ACTION,
    summary="Submit quotation for approval or customer issue",
)
def submit_quotation(
    quotation_id: uuid.UUID,
    session: DbSession,
    response: Response,
    principal: ManageQuotes,
    if_match: IfMatchHeader = None,
) -> QuotationOut:
    quotation = quote_svc.submit_quotation(session, principal, quotation_id, if_match)
    return _quotation_response(session, response, quotation)


@router.post(
    "/quotations/{quotation_id}/send",
    tags=["Sales"],
    response_model_exclude_none=True,
    response_model=QuotationOut,
    responses=_ACTION,
    summary="Record that an approved quotation was sent to the customer",
)
def send_quotation(
    quotation_id: uuid.UUID,
    body: SendRecord,
    session: DbSession,
    response: Response,
    principal: ManageQuotes,
    if_match: IfMatchHeader = None,
) -> QuotationOut:
    quotation = quote_svc.send_quotation(session, principal, quotation_id, body, if_match)
    return _quotation_response(session, response, quotation)


@router.post(
    "/quotations/{quotation_id}/accept",
    tags=["Sales"],
    response_model_exclude_none=True,
    response_model=QuotationOut,
    responses=_ACTION,
    summary="Record the customer's acceptance",
)
def accept_quotation(
    quotation_id: uuid.UUID,
    body: AcceptRecord,
    session: DbSession,
    response: Response,
    principal: ManageQuotes,
    if_match: IfMatchHeader = None,
) -> QuotationOut:
    quotation = quote_svc.accept_quotation(session, principal, quotation_id, body, if_match)
    return _quotation_response(session, response, quotation)


@router.post(
    "/quotations/{quotation_id}/reject",
    tags=["Sales"],
    response_model_exclude_none=True,
    response_model=QuotationOut,
    responses=_ACTION,
    summary="Record that the customer declined the quotation",
)
def reject_quotation(
    quotation_id: uuid.UUID,
    body: ReasonIn,
    session: DbSession,
    response: Response,
    principal: ManageQuotes,
    if_match: IfMatchHeader = None,
) -> QuotationOut:
    quotation = quote_svc.reject_quotation(session, principal, quotation_id, body.reason, if_match)
    return _quotation_response(session, response, quotation)


@router.post(
    "/quotations/{quotation_id}/revise",
    tags=["Sales"],
    response_model_exclude_none=True,
    response_model=QuotationOut,
    responses=_ACTION,
    summary="Start a new revision (freezes the current one)",
)
def revise_quotation(
    quotation_id: uuid.UUID,
    body: ReasonIn,
    session: DbSession,
    response: Response,
    principal: ManageQuotes,
    if_match: IfMatchHeader = None,
) -> QuotationOut:
    quotation = quote_svc.revise_quotation(session, principal, quotation_id, body.reason, if_match)
    return _quotation_response(session, response, quotation)


@router.get(
    "/quotations/{quotation_id}/revisions",
    tags=["Sales"],
    response_model_exclude_none=True,
    response_model=RevisionList,
    summary="Earlier revisions of a quotation",
)
def list_revisions(
    quotation_id: uuid.UUID, session: DbSession, principal: ReadQuotes
) -> RevisionList:
    quotation = quote_svc.get_quotation(session, principal, quotation_id)
    return RevisionList(
        items=quote_svc.revisions_out(session, quote_svc.list_revisions(session, quotation))
    )


@router.post(
    "/quotations/{quotation_id}/convert-to-order",
    tags=["Sales"],
    status_code=201,
    response_model_exclude_none=True,
    response_model=SalesOrderOut,
    responses=_CONFLICT,
    summary="Convert accepted quotation to sales order",
)
def convert_quotation(
    request: Request,
    quotation_id: uuid.UUID,
    session: DbSession,
    principal: ManageOrders,
    idempotency_key: IdempotencyKeyHeader,
) -> JSONResponse:
    def operation() -> tuple[int, Any, dict[str, str]]:
        order = quote_svc.convert_to_order(session, principal, quotation_id)
        return (
            201,
            _out(order_svc.one_out(session, order)),
            {"ETag": etag(order.row_version), "Location": f"/api/v1/sales-orders/{order.id}"},
        )

    return _idem(request, session, principal, idempotency_key, {}, operation, required=True)


# --- sales orders --------------------------------------------------------------------------
@router.get(
    "/sales-orders",
    tags=["Sales"],
    response_model_exclude_none=True,
    response_model=SalesOrderPage,
    summary="Search sales orders",
)
def list_orders(
    session: DbSession,
    page: Pagination,
    principal: ReadOrders,
    organisation_id: uuid.UUID | None = None,
    status: Annotated[list[OrderStatus] | None, Query()] = None,
    from_date: date | None = None,
    to_date: date | None = None,
    q: Annotated[str | None, Query(max_length=200)] = None,
) -> SalesOrderPage:
    rows, total = order_svc.list_orders(
        session,
        principal,
        page,
        organisation_id=organisation_id,
        status=list(status) if status else None,
        q=q,
        from_date=from_date,
        to_date=to_date,
    )
    return SalesOrderPage(items=order_svc.orders_out(session, rows), meta=page.meta(total))


@router.post(
    "/sales-orders",
    tags=["Sales"],
    status_code=201,
    response_model_exclude_none=True,
    response_model=SalesOrderOut,
    responses={**_CONFLICT, 422: {"description": "Validation error."}},
    summary="Create sales order",
)
def create_order(
    request: Request,
    body: SalesOrderCreate,
    session: DbSession,
    principal: ManageOrders,
    idempotency_key: IdempotencyKeyHeader,
) -> JSONResponse:
    def operation() -> tuple[int, Any, dict[str, str]]:
        order = order_svc.create_order(session, principal, body)
        return (
            201,
            _out(order_svc.one_out(session, order)),
            {"ETag": etag(order.row_version), "Location": f"/api/v1/sales-orders/{order.id}"},
        )

    return _idem(request, session, principal, idempotency_key, body, operation, required=True)


def _order_response(session: DbSession, response: Response, order: Any) -> SalesOrderOut:
    session.commit()
    response.headers["ETag"] = etag(order.row_version)
    return order_svc.one_out(session, order)


@router.get(
    "/sales-orders/{order_id}",
    tags=["Sales"],
    response_model_exclude_none=True,
    response_model=SalesOrderOut,
    summary="Get sales order and fulfilment summary",
)
def get_order(
    order_id: uuid.UUID, session: DbSession, response: Response, principal: ReadOrders
) -> SalesOrderOut:
    order = order_svc.get_order(session, principal, order_id)
    response.headers["ETag"] = etag(order.row_version)
    return order_svc.one_out(session, order)


@router.patch(
    "/sales-orders/{order_id}",
    tags=["Sales"],
    response_model_exclude_none=True,
    response_model=SalesOrderOut,
    responses=_ACTION,
    summary="Update permitted order fields",
)
def update_order(
    order_id: uuid.UUID,
    body: SalesOrderPatch,
    session: DbSession,
    response: Response,
    principal: ManageOrders,
    if_match: IfMatchHeader = None,
) -> SalesOrderOut:
    order = order_svc.update_order(session, principal, order_id, body, if_match)
    return _order_response(session, response, order)


@router.post(
    "/sales-orders/{order_id}/confirm",
    tags=["Sales"],
    response_model_exclude_none=True,
    response_model=SalesOrderOut,
    responses=_ACTION,
    summary="Confirm sales order",
)
def confirm_order(
    order_id: uuid.UUID,
    session: DbSession,
    response: Response,
    principal: ManageOrders,
    if_match: IfMatchHeader = None,
) -> SalesOrderOut:
    order = order_svc.confirm_order(session, principal, order_id, if_match)
    return _order_response(session, response, order)


@router.post(
    "/sales-orders/{order_id}/hold",
    tags=["Sales"],
    response_model_exclude_none=True,
    response_model=SalesOrderOut,
    responses=_ACTION,
    summary="Put a confirmed order on hold",
)
def hold_order(
    order_id: uuid.UUID,
    body: ReasonIn,
    session: DbSession,
    response: Response,
    principal: ManageOrders,
    if_match: IfMatchHeader = None,
) -> SalesOrderOut:
    order = order_svc.hold_order(session, principal, order_id, body.reason, if_match)
    return _order_response(session, response, order)


@router.post(
    "/sales-orders/{order_id}/release",
    tags=["Sales"],
    response_model_exclude_none=True,
    response_model=SalesOrderOut,
    responses=_ACTION,
    summary="Release an order from hold",
)
def release_order(
    order_id: uuid.UUID,
    session: DbSession,
    response: Response,
    principal: ManageOrders,
    if_match: IfMatchHeader = None,
) -> SalesOrderOut:
    order = order_svc.release_order(session, principal, order_id, if_match)
    return _order_response(session, response, order)


@router.post(
    "/sales-orders/{order_id}/cancel",
    tags=["Sales"],
    response_model_exclude_none=True,
    response_model=SalesOrderOut,
    responses=_ACTION,
    summary="Cancel an order",
)
def cancel_order(
    order_id: uuid.UUID,
    body: ReasonIn,
    session: DbSession,
    response: Response,
    principal: ManageOrders,
    if_match: IfMatchHeader = None,
) -> SalesOrderOut:
    order = order_svc.cancel_order(session, principal, order_id, body.reason, if_match)
    return _order_response(session, response, order)


@router.post(
    "/sales-orders/{order_id}/amend",
    tags=["Sales"],
    response_model_exclude_none=True,
    response_model=SalesOrderOut,
    responses=_ACTION,
    summary="Reopen a confirmed order to change prices or quantities",
)
def amend_order(
    order_id: uuid.UUID,
    body: ReasonIn,
    session: DbSession,
    response: Response,
    principal: AmendOrders,
    if_match: IfMatchHeader = None,
) -> SalesOrderOut:
    order = order_svc.amend_order(session, principal, order_id, body.reason, if_match)
    return _order_response(session, response, order)


@router.get(
    "/sales-orders/{order_id}/status-history",
    tags=["Sales"],
    response_model_exclude_none=True,
    response_model=StatusHistory,
    summary="Order status history",
)
def order_history(order_id: uuid.UUID, session: DbSession, principal: ReadOrders) -> StatusHistory:
    order = order_svc.get_order(session, principal, order_id)
    return StatusHistory(items=order_svc.status_history(session, order))


# --- approvals -----------------------------------------------------------------------------
@router.get(
    "/approval-requests",
    tags=["Sales"],
    response_model_exclude_none=True,
    response_model=ApprovalPage,
    summary="Approval queue",
)
def list_approvals(
    session: DbSession,
    page: Pagination,
    principal: DecideApprovals,
    status: Annotated[list[ApprovalStatus] | None, Query()] = None,
    document_type: Annotated[str | None, Query(pattern="^(quotation|sales_order)$")] = None,
) -> ApprovalPage:
    rows, total = approval_svc.list_requests(
        session,
        principal,
        page,
        status=list(status) if status else None,
        document_type=document_type,
    )
    return ApprovalPage(items=approval_svc.requests_out(session, rows), meta=page.meta(total))


@router.get(
    "/approval-requests/{request_id}",
    tags=["Sales"],
    response_model_exclude_none=True,
    response_model=ApprovalOut,
    summary="Get an approval request",
)
def get_approval(
    request_id: uuid.UUID, session: DbSession, response: Response, principal: DecideApprovals
) -> ApprovalOut:
    request = approval_svc.get_request(session, principal, request_id)
    response.headers["ETag"] = etag(request.row_version)
    return approval_svc.requests_out(session, [request])[0]


@router.post(
    "/approval-requests/{request_id}/decide",
    tags=["Sales"],
    response_model_exclude_none=True,
    response_model=ApprovalOut,
    responses=_ACTION,
    summary="Approve or reject",
)
def decide_approval(
    request_id: uuid.UUID,
    body: ApprovalDecision,
    session: DbSession,
    principal: DecideApprovals,
    if_match: IfMatchHeader = None,
) -> ApprovalOut:
    request = approval_svc.decide(session, principal, request_id, body, if_match)
    session.commit()
    return approval_svc.requests_out(session, [request])[0]


@router.get(
    "/approval-policy",
    tags=["Sales"],
    response_model_exclude_none=True,
    response_model=PolicyOut,
    summary="Current approval policy",
)
def get_policy(session: DbSession, response: Response, principal: CurrentPrincipal) -> PolicyOut:
    if not any(
        principal.has_permission(p)
        for p in (quote_svc.READ, order_svc.READ, approval_svc.DECIDE, approval_svc.POLICY)
    ):
        raise forbidden()
    policy = approval_svc.get_policy(session)
    response.headers["ETag"] = etag(policy.row_version)
    return approval_svc.policy_out(session, policy)


@router.patch(
    "/approval-policy",
    tags=["Sales"],
    response_model_exclude_none=True,
    response_model=PolicyOut,
    responses=_PRECONDITION,
    summary="Change the approval policy",
)
def update_policy(
    body: PolicyPatch,
    session: DbSession,
    response: Response,
    principal: ManagePolicy,
    if_match: IfMatchHeader = None,
) -> PolicyOut:
    policy = approval_svc.update_policy(session, principal, body, if_match)
    session.commit()
    response.headers["ETag"] = etag(policy.row_version)
    return approval_svc.policy_out(session, policy)
