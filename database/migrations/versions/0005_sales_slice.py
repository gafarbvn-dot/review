"""Products and sales slice (phase 3).

Decisions D1, D6 and D7 are not yet answered by GBO; this migration applies the
documented safe defaults (docs/decisions/0006-sales-provisional-rules.md):
  D1 variant-level selling - lines reference product variants and count sales units.
  D6 approvals            - any discount, a price under list, or a missing list price
                            needs a manager's approval; limits live in one policy row.
  D7 tax                  - optional GST rate on the product master, copied to lines;
                            no tax rules are applied. Nothing is seeded.

Changes:
 1. Products: description, commercial class, GST rate; variants: sales unit.
 2. Price lists: customer type check, created_at; one price per variant per list.
 3. Quotations: revision, terms, notes, customer reference, sent/accepted/rejected
    details; lines: line number, unit, list price, discount, tax amount.
 4. Sales orders: customer PO number, internal notes; lines as for quotations.
 5. sales.quotation_revisions: frozen copies of earlier revisions.
 6. sales.approval_requests and the one-row sales.approval_policy.
 7. Sales and product permissions with draft grants.

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-03
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# The OpenAPI product_type (commercial class). The SQL product_type stays the stock nature.
PRODUCT_CLASSES = (
    "fertilizer",
    "biostimulant",
    "biofertilizer",
    "soil_conditioner",
    "input",
    "service",
    "other",
)
ORG_TYPES = (
    "farmer",
    "retailer",
    "dealer",
    "distributor",
    "super_stockist",
    "oem",
    "private_label",
    "institutional_buyer",
    "export_buyer",
    "supplier",
    "transporter",
    "other",
    "exporter",
    "importer",
    "institution",
)

PERMISSIONS: tuple[tuple[str, str], ...] = (
    ("products.read", "View the product catalogue, variants and price lists"),
    ("products.manage", "Create and update products, variants and categories"),
    ("products.pricing.manage", "Create price lists and set list prices"),
    ("sales.quotations.read", "View quotations and their revisions"),
    (
        "sales.quotations.manage",
        "Create, edit, submit and send quotations; record customer answers",
    ),
    ("sales.orders.read", "View sales orders and their status history"),
    ("sales.orders.manage", "Create, confirm, hold and cancel sales orders"),
    ("sales.orders.amend", "Reopen confirmed sales orders to change prices or quantities"),
    ("sales.approvals.decide", "Approve or reject discounts and prices awaiting approval"),
    ("sales.approval_policy.manage", "Change the sales approval policy"),
)

_ALL = tuple(code for code, _ in PERMISSIONS)
_READ = ("products.read", "sales.quotations.read", "sales.orders.read")
_SELL = (*_READ, "sales.quotations.manage", "sales.orders.manage")
# DRAFT grants, documented in docs/role-permission-matrix.md.
GRANTS: dict[str, tuple[str, ...]] = {
    "super_admin": _ALL,
    "sales_manager": (
        *_SELL,
        "sales.orders.amend",
        "sales.approvals.decide",
        "products.pricing.manage",
    ),
    "sales_executive": _SELL,
    "export_manager": _SELL,
    "executive": _READ,
    "auditor": _READ,
    "finance": _READ,
    "dispatch_logistics": ("products.read", "sales.orders.read"),
    "warehouse_operator": ("products.read",),
    "production_manager": ("products.read",),
    "agronomist": ("products.read",),
    "technical_reviewer": ("products.read",),
}

_LINE_COLUMNS = """
    ADD COLUMN line_no integer,
    ADD COLUMN unit text,
    ADD COLUMN list_price numeric(18,4) CHECK (list_price >= 0),
    ADD COLUMN discount_percent numeric(5,2) NOT NULL DEFAULT 0
        CHECK (discount_percent >= 0 AND discount_percent <= 100),
    ADD COLUMN tax_amount numeric(18,2) NOT NULL DEFAULT 0 CHECK (tax_amount >= 0),
    ADD CONSTRAINT ck_{name}_tax_rate CHECK (tax_rate IS NULL OR (tax_rate >= 0 AND tax_rate <= 100)),
    ADD CONSTRAINT ck_{name}_line_total CHECK (line_total >= 0)
"""


def _in_list(values: Sequence[str]) -> str:
    return ", ".join(f"'{v}'" for v in values)


def upgrade() -> None:
    bind = op.get_bind()

    # 1. Products ------------------------------------------------------------------
    op.execute(
        f"""
        ALTER TABLE products.products
            ADD COLUMN description text,
            ADD COLUMN product_class text NOT NULL DEFAULT 'other'
                CHECK (product_class IN ({_in_list(PRODUCT_CLASSES)})),
            ADD COLUMN gst_rate numeric(5,2) CHECK (gst_rate >= 0 AND gst_rate <= 100);
        ALTER TABLE products.product_variants
            ADD COLUMN sales_unit text NOT NULL DEFAULT 'pack',
            ADD COLUMN created_at timestamptz NOT NULL DEFAULT now(),
            ADD CONSTRAINT ck_variants_pack_size CHECK (pack_size IS NULL OR pack_size > 0);
        CREATE INDEX ix_products_name ON products.products(lower(product_name));
        """
    )

    # 2. Price lists -----------------------------------------------------------------
    op.execute(
        f"""
        ALTER TABLE products.price_lists
            ADD COLUMN created_at timestamptz NOT NULL DEFAULT now(),
            ADD CONSTRAINT ck_price_lists_customer_type
                CHECK (customer_type IS NULL OR customer_type IN ({_in_list(ORG_TYPES)}));
        CREATE INDEX ix_price_lists_lookup
            ON products.price_lists(currency_code, valid_from) WHERE is_active;
        """
    )

    # 3. Quotations ------------------------------------------------------------------
    op.execute(
        f"""
        ALTER TABLE sales.quotations
            ADD COLUMN revision integer NOT NULL DEFAULT 1 CHECK (revision > 0),
            ADD COLUMN payment_terms text,
            ADD COLUMN delivery_terms text,
            ADD COLUMN notes text,
            ADD COLUMN customer_reference text,
            ADD COLUMN sent_at timestamptz,
            ADD COLUMN decided_at timestamptz,
            ADD COLUMN customer_decision_note text,
            ADD CONSTRAINT ck_quotations_totals
                CHECK (grand_total = subtotal + tax_total AND subtotal >= 0 AND tax_total >= 0);
        ALTER TABLE sales.quotation_items {_LINE_COLUMNS.format(name="quotation_items")};
        UPDATE sales.quotation_items SET line_no = 1 WHERE line_no IS NULL;
        ALTER TABLE sales.quotation_items ALTER COLUMN line_no SET NOT NULL,
            ADD CONSTRAINT uq_quotation_items_line UNIQUE (quotation_id, line_no);
        CREATE INDEX ix_quotations_customer ON sales.quotations(organisation_id, created_at DESC);
        CREATE INDEX ix_quotations_status ON sales.quotations(status);
        """
    )

    # 4. Sales orders ----------------------------------------------------------------
    op.execute(
        f"""
        ALTER TABLE sales.sales_orders
            ADD COLUMN customer_po_number text,
            ADD COLUMN internal_notes text,
            ADD CONSTRAINT ck_sales_orders_totals
                CHECK (grand_total = subtotal + tax_total AND subtotal >= 0 AND tax_total >= 0);
        ALTER TABLE sales.order_items {_LINE_COLUMNS.format(name="order_items")};
        UPDATE sales.order_items SET line_no = 1 WHERE line_no IS NULL;
        ALTER TABLE sales.order_items ALTER COLUMN line_no SET NOT NULL,
            ADD CONSTRAINT uq_order_items_line UNIQUE (sales_order_id, line_no);
        CREATE UNIQUE INDEX uq_sales_orders_quotation
            ON sales.sales_orders(quotation_id) WHERE status <> 'cancelled';
        CREATE INDEX ix_sales_orders_status ON sales.sales_orders(status);
        CREATE INDEX ix_order_status_history_order_time
            ON sales.order_status_history(sales_order_id, changed_at);
        """
    )

    # 5. Quotation revisions ---------------------------------------------------------
    op.execute(
        """
        CREATE TABLE sales.quotation_revisions (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            quotation_id uuid NOT NULL REFERENCES sales.quotations(id) ON DELETE CASCADE,
            revision integer NOT NULL CHECK (revision > 0),
            status text NOT NULL,
            snapshot jsonb NOT NULL,
            reason text NOT NULL,
            revised_by uuid REFERENCES core.employees(id),
            revised_at timestamptz NOT NULL DEFAULT now(),
            UNIQUE (quotation_id, revision)
        );
        CREATE INDEX ix_quotation_revisions_revised_by ON sales.quotation_revisions(revised_by);
        """
    )

    # 6. Approvals -------------------------------------------------------------------
    op.execute(
        """
        CREATE TABLE sales.approval_requests (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            quotation_id uuid REFERENCES sales.quotations(id),
            sales_order_id uuid REFERENCES sales.sales_orders(id),
            document_revision integer,
            reasons text[] NOT NULL CHECK (cardinality(reasons) > 0),
            snapshot jsonb NOT NULL,
            status text NOT NULL DEFAULT 'pending'
                CHECK (status IN ('pending','approved','rejected','cancelled')),
            requested_by uuid NOT NULL REFERENCES core.employees(id),
            requested_at timestamptz NOT NULL DEFAULT now(),
            decided_by uuid REFERENCES core.employees(id),
            decided_at timestamptz,
            decision_note text,
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now(),
            row_version integer NOT NULL DEFAULT 1,
            CONSTRAINT ck_approval_target
                CHECK ((quotation_id IS NULL) <> (sales_order_id IS NULL)),
            CONSTRAINT ck_approval_decision
                CHECK ((status = 'pending') = (decided_at IS NULL)),
            CONSTRAINT ck_approval_not_self
                CHECK (status <> 'approved' AND status <> 'rejected'
                       OR decided_by IS DISTINCT FROM requested_by)
        );
        CREATE UNIQUE INDEX uq_approval_pending_quotation
            ON sales.approval_requests(quotation_id) WHERE status = 'pending';
        CREATE UNIQUE INDEX uq_approval_pending_order
            ON sales.approval_requests(sales_order_id) WHERE status = 'pending';
        CREATE INDEX ix_approval_requests_quotation ON sales.approval_requests(quotation_id);
        CREATE INDEX ix_approval_requests_order ON sales.approval_requests(sales_order_id);
        CREATE INDEX ix_approval_requests_requested_by ON sales.approval_requests(requested_by);
        CREATE INDEX ix_approval_requests_decided_by ON sales.approval_requests(decided_by);
        CREATE INDEX ix_approval_requests_queue
            ON sales.approval_requests(requested_at) WHERE status = 'pending';
        CREATE TRIGGER trg_approval_requests_touch BEFORE UPDATE
            ON sales.approval_requests FOR EACH ROW EXECUTE FUNCTION core.touch_updated_at();

        CREATE TABLE sales.approval_policy (
            id boolean PRIMARY KEY DEFAULT true CHECK (id),
            discount_free_limit_percent numeric(5,2) NOT NULL DEFAULT 0
                CHECK (discount_free_limit_percent >= 0 AND discount_free_limit_percent <= 100),
            require_approval_without_list_price boolean NOT NULL DEFAULT true,
            updated_by uuid REFERENCES core.employees(id),
            updated_at timestamptz NOT NULL DEFAULT now(),
            row_version integer NOT NULL DEFAULT 1
        );
        CREATE INDEX ix_approval_policy_updated_by ON sales.approval_policy(updated_by);
        CREATE TRIGGER trg_approval_policy_touch BEFORE UPDATE
            ON sales.approval_policy FOR EACH ROW EXECUTE FUNCTION core.touch_updated_at();
        -- D6 default: any discount needs approval; so does a price with no list price.
        INSERT INTO sales.approval_policy (id) VALUES (true);
        """
    )

    # 7. Permissions -----------------------------------------------------------------
    for code, description in PERMISSIONS:
        bind.execute(
            sa.text(
                "INSERT INTO security.permissions (code, description) "
                "VALUES (:code, :description) ON CONFLICT (code) DO NOTHING"
            ),
            {"code": code, "description": description},
        )
    for role, permissions in GRANTS.items():
        for permission in permissions:
            bind.execute(
                sa.text(
                    "INSERT INTO security.role_permissions (role_id, permission_id) "
                    "SELECT r.id, p.id FROM security.roles r, security.permissions p "
                    "WHERE r.code = :role AND p.code = :permission ON CONFLICT DO NOTHING"
                ),
                {"role": role, "permission": permission},
            )


def downgrade() -> None:
    bind = op.get_bind()
    bind.execute(
        sa.text("DELETE FROM security.permissions WHERE code = ANY(:codes)"),
        {"codes": list(_ALL)},
    )
    op.execute("DROP TABLE sales.approval_policy")
    op.execute("DROP TABLE sales.approval_requests")
    op.execute("DROP TABLE sales.quotation_revisions")
    line_drop = """
        DROP CONSTRAINT ck_{name}_tax_rate, DROP CONSTRAINT ck_{name}_line_total,
        DROP COLUMN line_no, DROP COLUMN unit, DROP COLUMN list_price,
        DROP COLUMN discount_percent, DROP COLUMN tax_amount
    """
    op.execute(
        f"""
        DROP INDEX sales.ix_order_status_history_order_time;
        DROP INDEX sales.ix_sales_orders_status;
        DROP INDEX sales.uq_sales_orders_quotation;
        ALTER TABLE sales.order_items {line_drop.format(name="order_items")};
        ALTER TABLE sales.sales_orders
            DROP CONSTRAINT ck_sales_orders_totals,
            DROP COLUMN customer_po_number, DROP COLUMN internal_notes;
        DROP INDEX sales.ix_quotations_status;
        DROP INDEX sales.ix_quotations_customer;
        ALTER TABLE sales.quotation_items {line_drop.format(name="quotation_items")};
        ALTER TABLE sales.quotations
            DROP CONSTRAINT ck_quotations_totals,
            DROP COLUMN revision, DROP COLUMN payment_terms, DROP COLUMN delivery_terms,
            DROP COLUMN notes, DROP COLUMN customer_reference, DROP COLUMN sent_at,
            DROP COLUMN decided_at, DROP COLUMN customer_decision_note;
        DROP INDEX products.ix_price_lists_lookup;
        ALTER TABLE products.price_lists
            DROP CONSTRAINT ck_price_lists_customer_type, DROP COLUMN created_at;
        DROP INDEX products.ix_products_name;
        ALTER TABLE products.product_variants
            DROP CONSTRAINT ck_variants_pack_size,
            DROP COLUMN sales_unit, DROP COLUMN created_at;
        ALTER TABLE products.products
            DROP COLUMN description, DROP COLUMN product_class, DROP COLUMN gst_rate;
        """
    )
