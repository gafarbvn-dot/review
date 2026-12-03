"""Product master (categories, products, variants) and price lists.

D1 default: products are sold as variants (packs). D7 default: the product's GST rate
is entered by GBO finance; nothing is seeded or guessed.
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from gbo_api.modules.audit import service as audit
from gbo_api.modules.crm.models import Organisation
from gbo_api.modules.identity.principal import Principal
from gbo_api.modules.sales import documents as docs
from gbo_api.modules.sales import pricing
from gbo_api.modules.sales.models import (
    PriceList,
    PriceListItem,
    Product,
    ProductCategory,
    ProductVariant,
)
from gbo_api.modules.sales.schemas import (
    CategoryCreate,
    CategoryOut,
    Money,
    PriceListCreate,
    PriceListDetail,
    PriceListItemOut,
    PriceListOut,
    PriceListPatch,
    ProductCreate,
    ProductOut,
    ProductPatch,
    SellableVariant,
    VariantCreate,
    VariantOut,
    VariantPatch,
)
from gbo_api.shared.concurrency import check_if_match
from gbo_api.shared.errors import conflict, not_found
from gbo_api.shared.pagination import PageParams

READ = "products.read"
MANAGE = "products.manage"
PRICING = "products.pricing.manage"

# API name -> column name. The API's product_type is the commercial class
# (docs/decisions/0006-sales-provisional-rules.md, D1).
_PRODUCT_FIELDS = {
    "name": "product_name",
    "description": "description",
    "active": "is_active",
    "category_id": "category_id",
    "product_type": "product_class",
    "stock_type": "product_type",
    "base_unit": "base_uom",
    "hsn_sac": "hsn_sac",
    "gst_rate": "gst_rate",
    "batch_tracked": "is_batch_tracked",
}
_VARIANT_FIELDS = {
    "name": "variant_name",
    "pack_size": "pack_size",
    "pack_uom": "pack_uom",
    "sales_unit": "sales_unit",
    "units_per_case": "units_per_case",
    "gross_weight_kg": "gross_weight_kg",
    "active": "is_active",
}


def _sku_taken(session: Session, sku: str) -> bool:
    return bool(
        session.scalar(select(func.count()).where(Product.sku == sku))
        or session.scalar(select(func.count()).where(ProductVariant.sku == sku))
    )


def _require_category(session: Session, category_id: uuid.UUID | None) -> None:
    if category_id is not None and session.get(ProductCategory, category_id) is None:
        raise docs.validation_error("Unknown category.", "category_id")


# --- categories --------------------------------------------------------------------------
def list_categories(session: Session) -> list[CategoryOut]:
    rows = session.scalars(select(ProductCategory).order_by(ProductCategory.name))
    return [CategoryOut(id=c.id, name=c.name, parent_id=c.parent_id) for c in rows]


def create_category(session: Session, principal: Principal, data: CategoryCreate) -> CategoryOut:
    _require_category(session, data.parent_id)
    if session.scalar(
        select(func.count()).where(func.lower(ProductCategory.name) == data.name.lower())
    ):
        raise conflict("A category with this name already exists.", "DUPLICATE_NAME")
    category = ProductCategory(name=data.name, parent_id=data.parent_id)
    session.add(category)
    session.flush()
    audit.record(
        session,
        entity="products.product_categories",
        action="insert",
        record_id=category.id,
        actor_employee_id=principal.employee_id,
        new=data.model_dump(),
    )
    return CategoryOut(id=category.id, name=category.name, parent_id=category.parent_id)


# --- products ----------------------------------------------------------------------------
def _product_snapshot(p: Product) -> dict[str, Any]:
    return {api: getattr(p, column) for api, column in _PRODUCT_FIELDS.items()}


def variant_out(v: ProductVariant) -> VariantOut:
    return VariantOut(
        id=v.id,
        product_id=v.product_id,
        sku=v.sku,
        name=v.variant_name,
        pack_size=docs.decimal_str(v.pack_size),
        pack_uom=v.pack_uom,
        sales_unit=v.sales_unit,
        units_per_case=docs.decimal_str(v.units_per_case),
        gross_weight_kg=docs.decimal_str(v.gross_weight_kg),
        active=v.is_active,
        version=v.row_version,
    )


def products_out(session: Session, rows: list[Product]) -> list[ProductOut]:
    categories: dict[uuid.UUID, str] = dict(
        session.execute(
            select(ProductCategory.id, ProductCategory.name).where(
                ProductCategory.id.in_({p.category_id for p in rows if p.category_id})
            )
        )
        .tuples()
        .all()
    )
    return [
        ProductOut(
            id=p.id,
            sku=p.sku,
            name=p.product_name,
            category_id=p.category_id,
            category_name=categories.get(p.category_id) if p.category_id else None,
            product_type=p.product_class,
            stock_type=p.product_type,
            base_unit=p.base_uom,
            description=p.description,
            hsn_sac=p.hsn_sac,
            gst_rate=docs.decimal_str(p.gst_rate),
            batch_tracked=p.is_batch_tracked,
            active=p.is_active,
            variants=[variant_out(v) for v in p.variants],
            created_at=p.created_at,
            updated_at=p.updated_at,
            version=p.row_version,
        )
        for p in rows
    ]


def _load_product(session: Session, product_id: uuid.UUID, *, lock: bool = False) -> Product:
    query = select(Product).where(Product.id == product_id).options(selectinload(Product.variants))
    if lock:
        query = query.with_for_update(of=Product)
    product = session.scalars(query).first()
    if product is None:
        raise not_found("Product not found.")
    return product


def get_product(session: Session, product_id: uuid.UUID) -> Product:
    return _load_product(session, product_id)


def list_products(
    session: Session, page: PageParams, *, q: str | None, active: bool | None
) -> tuple[list[Product], int]:
    query = select(Product)
    if q:
        like = f"%{q.strip()}%"
        query = query.where(
            or_(
                Product.product_name.ilike(like),
                Product.sku.ilike(like),
                Product.id.in_(
                    select(ProductVariant.product_id).where(ProductVariant.sku.ilike(like))
                ),
            )
        )
    if active is not None:
        query = query.where(Product.is_active.is_(active))
    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = session.scalars(
        query.options(selectinload(Product.variants))
        .order_by(Product.product_name, Product.id)
        .offset(page.offset)
        .limit(page.page_size)
    ).all()
    return list(rows), total


def create_product(session: Session, principal: Principal, data: ProductCreate) -> Product:
    if _sku_taken(session, data.sku):
        raise conflict("This SKU is already in use.", "DUPLICATE_SKU", details={"field": "sku"})
    _require_category(session, data.category_id)
    product = Product(
        sku=data.sku,
        product_name=data.name,
        description=data.description,
        category_id=data.category_id,
        product_class=data.product_type,
        product_type=data.stock_type,
        base_uom=data.base_unit,
        hsn_sac=data.hsn_sac,
        gst_rate=data.gst_rate,
        is_batch_tracked=data.batch_tracked,
        is_active=data.active,
    )
    session.add(product)
    session.flush()
    audit.record(
        session,
        entity="products.products",
        action="insert",
        record_id=product.id,
        actor_employee_id=principal.employee_id,
        new={"sku": product.sku, **_product_snapshot(product)},
    )
    return product


def update_product(
    session: Session,
    principal: Principal,
    product_id: uuid.UUID,
    data: ProductPatch,
    if_match: str | None,
) -> Product:
    product = _load_product(session, product_id, lock=True)
    check_if_match(if_match, product.row_version)
    if "category_id" in data.model_fields_set:
        _require_category(session, data.category_id)
    before = _product_snapshot(product)
    for name in data.model_fields_set:
        setattr(product, _PRODUCT_FIELDS[name], getattr(data, name))
    session.flush()
    old, new = audit.diff(before, _product_snapshot(product))
    if new:
        audit.record(
            session,
            entity="products.products",
            action="update",
            record_id=product.id,
            actor_employee_id=principal.employee_id,
            old=old,
            new=new,
            reason="GST rate changed; existing quotations and orders keep their copied rate"
            if "gst_rate" in new
            else None,
        )
    return product


def add_variant(
    session: Session, principal: Principal, product_id: uuid.UUID, data: VariantCreate
) -> ProductVariant:
    product = _load_product(session, product_id, lock=True)
    if _sku_taken(session, data.sku):
        raise conflict("This SKU is already in use.", "DUPLICATE_SKU", details={"field": "sku"})
    if any(v.variant_name.lower() == data.name.lower() for v in product.variants):
        raise conflict("This product already has a variant with that name.", "DUPLICATE_NAME")
    variant = ProductVariant(
        product_id=product.id,
        sku=data.sku,
        variant_name=data.name,
        pack_size=data.pack_size,
        pack_uom=data.pack_uom,
        sales_unit=data.sales_unit,
        units_per_case=data.units_per_case,
        gross_weight_kg=data.gross_weight_kg,
        is_active=data.active,
    )
    session.add(variant)
    session.flush()
    audit.record(
        session,
        entity="products.product_variants",
        action="insert",
        record_id=variant.id,
        actor_employee_id=principal.employee_id,
        new={"product_id": product.id, **data.model_dump()},
    )
    return variant


def update_variant(
    session: Session,
    principal: Principal,
    variant_id: uuid.UUID,
    data: VariantPatch,
    if_match: str | None,
) -> ProductVariant:
    variant = session.scalars(
        select(ProductVariant)
        .where(ProductVariant.id == variant_id)
        .with_for_update(of=ProductVariant)
    ).first()
    if variant is None:
        raise not_found("Product variant not found.")
    check_if_match(if_match, variant.row_version)
    before = {api: getattr(variant, column) for api, column in _VARIANT_FIELDS.items()}
    if data.name is not None and session.scalar(
        select(func.count()).where(
            ProductVariant.product_id == variant.product_id,
            ProductVariant.id != variant.id,
            func.lower(ProductVariant.variant_name) == data.name.lower(),
        )
    ):
        raise conflict("This product already has a variant with that name.", "DUPLICATE_NAME")
    for name in data.model_fields_set:
        setattr(variant, _VARIANT_FIELDS[name], getattr(data, name))
    session.flush()
    old, new = audit.diff(
        before, {api: getattr(variant, column) for api, column in _VARIANT_FIELDS.items()}
    )
    if new:
        audit.record(
            session,
            entity="products.product_variants",
            action="update",
            record_id=variant.id,
            actor_employee_id=principal.employee_id,
            old=old,
            new=new,
        )
    return variant


# --- price lists -------------------------------------------------------------------------
def _price_list_out(pl: PriceList, item_count: int) -> PriceListOut:
    return PriceListOut(
        id=pl.id,
        name=pl.name,
        customer_type=pl.customer_type,
        currency=pl.currency_code,
        valid_from=pl.valid_from,
        valid_to=pl.valid_to,
        active=pl.is_active,
        item_count=item_count,
        version=pl.row_version,
    )


def list_price_lists(session: Session) -> list[PriceListOut]:
    counts: dict[uuid.UUID, int] = dict(
        session.execute(
            select(PriceListItem.price_list_id, func.count()).group_by(PriceListItem.price_list_id)
        )
        .tuples()
        .all()
    )
    rows = session.scalars(
        select(PriceList).order_by(PriceList.is_active.desc(), PriceList.valid_from.desc())
    )
    return [_price_list_out(pl, counts.get(pl.id, 0)) for pl in rows]


def _load_price_list(
    session: Session, price_list_id: uuid.UUID, *, lock: bool = False
) -> PriceList:
    query = select(PriceList).where(PriceList.id == price_list_id)
    if lock:
        query = query.with_for_update()
    pl = session.scalars(query).first()
    if pl is None:
        raise not_found("Price list not found.")
    return pl


def price_list_detail(session: Session, price_list_id: uuid.UUID) -> PriceListDetail:
    pl = _load_price_list(session, price_list_id)
    rows = session.execute(
        select(PriceListItem, ProductVariant)
        .join(ProductVariant, ProductVariant.id == PriceListItem.product_variant_id)
        .join(Product, Product.id == ProductVariant.product_id)
        .where(PriceListItem.price_list_id == pl.id)
        .order_by(Product.product_name, ProductVariant.variant_name)
    ).all()
    items = [
        PriceListItemOut(
            variant_id=variant.id,
            product_id=variant.product_id,
            product_name=variant.product.product_name,
            variant_name=variant.variant_name,
            sku=variant.sku,
            sales_unit=variant.sales_unit,
            unit_price=Money(amount=f"{item.unit_price:f}", currency=pl.currency_code),
            version=item.row_version,
        )
        for item, variant in rows
    ]
    return PriceListDetail(**_price_list_out(pl, len(items)).model_dump(), items=items)


def create_price_list(session: Session, principal: Principal, data: PriceListCreate) -> PriceList:
    pl = PriceList(
        name=data.name,
        customer_type=data.customer_type,
        currency_code=data.currency,
        valid_from=data.valid_from,
        valid_to=data.valid_to,
        is_active=data.active,
    )
    session.add(pl)
    session.flush()
    audit.record(
        session,
        entity="products.price_lists",
        action="insert",
        record_id=pl.id,
        actor_employee_id=principal.employee_id,
        new=data.model_dump(),
    )
    return pl


def update_price_list(
    session: Session,
    principal: Principal,
    price_list_id: uuid.UUID,
    data: PriceListPatch,
    if_match: str | None,
) -> PriceList:
    pl = _load_price_list(session, price_list_id, lock=True)
    check_if_match(if_match, pl.row_version)
    columns = {
        "name": "name",
        "valid_from": "valid_from",
        "valid_to": "valid_to",
        "active": "is_active",
    }
    before = {api: getattr(pl, column) for api, column in columns.items()}
    for name in data.model_fields_set:
        setattr(pl, columns[name], getattr(data, name))
    if pl.valid_to is not None and pl.valid_to < pl.valid_from:
        raise docs.validation_error("valid_to cannot be before valid_from.", "valid_to")
    session.flush()
    old, new = audit.diff(before, {api: getattr(pl, column) for api, column in columns.items()})
    if new:
        audit.record(
            session,
            entity="products.price_lists",
            action="update",
            record_id=pl.id,
            actor_employee_id=principal.employee_id,
            old=old,
            new=new,
        )
    return pl


def set_price(
    session: Session,
    principal: Principal,
    price_list_id: uuid.UUID,
    variant_id: uuid.UUID,
    unit_price: Any,
) -> None:
    pl = _load_price_list(session, price_list_id, lock=True)
    variant = session.get(ProductVariant, variant_id)
    if variant is None:
        raise not_found("Product variant not found.")
    item = session.scalars(
        select(PriceListItem).where(
            PriceListItem.price_list_id == pl.id, PriceListItem.product_variant_id == variant.id
        )
    ).first()
    old = item.unit_price if item else None
    if item is None:
        session.add(
            PriceListItem(price_list_id=pl.id, product_variant_id=variant.id, unit_price=unit_price)
        )
    else:
        item.unit_price = unit_price
    session.flush()
    if old != unit_price:
        audit.record(
            session,
            entity="products.price_list_items",
            action="insert" if old is None else "update",
            record_id=pl.id,
            actor_employee_id=principal.employee_id,
            old={"variant_id": variant.id, "unit_price": old} if old is not None else None,
            new={"variant_id": variant.id, "unit_price": unit_price},
        )


def remove_price(
    session: Session, principal: Principal, price_list_id: uuid.UUID, variant_id: uuid.UUID
) -> None:
    pl = _load_price_list(session, price_list_id, lock=True)
    item = session.scalars(
        select(PriceListItem).where(
            PriceListItem.price_list_id == pl.id, PriceListItem.product_variant_id == variant_id
        )
    ).first()
    if item is None:
        raise not_found("This variant has no price on the list.")
    session.delete(item)
    session.flush()
    audit.record(
        session,
        entity="products.price_list_items",
        action="delete",
        record_id=pl.id,
        actor_employee_id=principal.employee_id,
        old={"variant_id": variant_id, "unit_price": item.unit_price},
    )


# --- sellable variants for a customer ----------------------------------------------------
def sellable_variants(
    session: Session, org: Organisation | None, currency: str, q: str | None
) -> list[SellableVariant]:
    query = (
        select(ProductVariant)
        .join(Product, Product.id == ProductVariant.product_id)
        .where(ProductVariant.is_active.is_(True), Product.is_active.is_(True))
    )
    if q:
        like = f"%{q.strip()}%"
        query = query.where(
            or_(
                Product.product_name.ilike(like),
                ProductVariant.variant_name.ilike(like),
                ProductVariant.sku.ilike(like),
            )
        )
    variants = list(
        session.scalars(
            query.order_by(Product.product_name, ProductVariant.variant_name).limit(200)
        )
    )
    prices = pricing.list_prices(
        session,
        {v.id for v in variants},
        customer_type=org.organisation_type if org else None,
        currency=currency,
        on=docs.today(),
    )
    return [
        SellableVariant(
            variant_id=v.id,
            product_id=v.product_id,
            product_name=v.product.product_name,
            variant_name=v.variant_name,
            sku=v.sku,
            sales_unit=v.sales_unit,
            hsn_sac=v.product.hsn_sac,
            gst_rate=docs.decimal_str(v.product.gst_rate),
            list_price=Money(amount=f"{prices[v.id]:f}", currency=currency)
            if v.id in prices
            else None,
        )
        for v in variants
    ]
