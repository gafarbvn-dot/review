"""P0 platform corrections from docs/spec-review.md section 8.

1. Employee <-> identity-provider subject mapping.
2. Optimistic-concurrency `row_version` + maintained `updated_at` on mutable tables.
3. Idempotency-key store.
4. Transactional outbox.
5. Facility scope for role grants; nullable scope_id instead of the zero-UUID sentinel.
6. Insert-only audit log (and stock ledger), audit event UUID for the API contract.
7. Indexes on every foreign key column of the baseline.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-02
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ZERO_UUID = "00000000-0000-0000-0000-000000000000"

# Mutable master/transaction tables that get `row_version` (ETag / If-Match) and a
# trigger-maintained `updated_at`. Append-only tables are deliberately excluded.
MUTABLE_TABLES: tuple[str, ...] = (
    "core.departments",
    "core.employees",
    "core.organisations",
    "core.contacts",
    "core.addresses",
    "core.territories",
    "security.roles",
    "crm.leads",
    "crm.activities",
    "crm.opportunities",
    "products.product_categories",
    "products.products",
    "products.product_variants",
    "products.price_lists",
    "products.price_list_items",
    "sales.quotations",
    "sales.quotation_items",
    "sales.sales_orders",
    "sales.order_items",
    "inventory.facilities",
    "inventory.bins",
    "inventory.batches",
    "inventory.stock_reservations",
    "manufacturing.boms",
    "manufacturing.production_orders",
    "logistics.transporters",
    "logistics.vehicles",
    "logistics.dispatches",
    "logistics.shipments",
    "logistics.logistics_issues",
    "logistics.freight_records",
    "logistics.pod_documents",
    "logistics.delivery_claims",
    "logistics.notification_events",
    "integration.tally_companies",
    "integration.tally_ledger_maps",
    "agronomy.farms",
    "agronomy.farmer_cases",
    "intelligence.ai_insights",
)

# Tables in MUTABLE_TABLES that already had updated_at in the baseline.
HAD_UPDATED_AT = frozenset(
    {
        "core.employees",
        "core.organisations",
        "core.contacts",
        "crm.leads",
        "crm.opportunities",
        "products.products",
        "sales.sales_orders",
        "logistics.shipments",
    }
)

# Append-only tables: UPDATE/DELETE/TRUNCATE are rejected by trigger.
APPEND_ONLY_TABLES: tuple[str, ...] = ("security.audit_log", "inventory.stock_movements")

# Every single-column foreign key in the baseline without a supporting index
# (101, found by catalog query against the applied baseline; see spec-review section 7).
FK_COLUMNS: tuple[tuple[str, str], ...] = (
    ("core.employees", "department_id"),
    ("core.employees", "reports_to_id"),
    ("core.organisations", "created_by"),
    ("core.organisations", "updated_by"),
    ("core.organisation_territories", "territory_id"),
    ("security.role_permissions", "permission_id"),
    ("security.employee_roles", "role_id"),
    ("security.audit_log", "actor_employee_id"),
    ("crm.leads", "assigned_to"),
    ("crm.leads", "contact_id"),
    ("crm.leads", "created_by"),
    ("crm.leads", "organisation_id"),
    ("crm.leads", "source_id"),
    ("crm.leads", "territory_id"),
    ("crm.activities", "contact_id"),
    ("crm.activities", "lead_id"),
    ("crm.activities", "organisation_id"),
    ("crm.opportunities", "lead_id"),
    ("crm.opportunities", "organisation_id"),
    ("crm.opportunities", "owner_employee_id"),
    ("products.product_categories", "parent_id"),
    ("products.products", "category_id"),
    ("products.price_list_items", "product_variant_id"),
    ("sales.quotations", "billing_address_id"),
    ("sales.quotations", "created_by"),
    ("sales.quotations", "delivery_address_id"),
    ("sales.quotations", "opportunity_id"),
    ("sales.quotations", "organisation_id"),
    ("sales.quotation_items", "product_variant_id"),
    ("sales.quotation_items", "quotation_id"),
    ("sales.sales_orders", "billing_address_id"),
    ("sales.sales_orders", "created_by"),
    ("sales.sales_orders", "delivery_address_id"),
    ("sales.sales_orders", "quotation_id"),
    ("sales.order_items", "product_variant_id"),
    ("sales.order_status_history", "changed_by"),
    ("sales.order_status_history", "sales_order_id"),
    ("inventory.facilities", "address_id"),
    ("inventory.batches", "manufacturing_facility_id"),
    ("inventory.stock_movements", "batch_id"),
    ("inventory.stock_movements", "bin_id"),
    ("inventory.stock_movements", "created_by"),
    ("inventory.stock_movements", "facility_id"),
    ("inventory.stock_reservations", "batch_id"),
    ("inventory.stock_reservations", "facility_id"),
    ("inventory.stock_reservations", "order_item_id"),
    ("manufacturing.bom_items", "bom_id"),
    ("manufacturing.bom_items", "input_product_id"),
    ("manufacturing.production_orders", "bom_id"),
    ("manufacturing.production_orders", "facility_id"),
    ("manufacturing.production_orders", "output_product_id"),
    ("logistics.transporters", "organisation_id"),
    ("logistics.vehicles", "transporter_id"),
    ("logistics.dispatches", "created_by"),
    ("logistics.dispatches", "facility_id"),
    ("logistics.dispatch_items", "batch_id"),
    ("logistics.dispatch_items", "dispatch_id"),
    ("logistics.dispatch_items", "order_item_id"),
    ("logistics.dispatch_items", "product_variant_id"),
    ("logistics.shipments", "destination_address_id"),
    ("logistics.shipments", "dispatch_id"),
    ("logistics.shipments", "transporter_id"),
    ("logistics.shipments", "vehicle_id"),
    ("logistics.shipment_items", "batch_id"),
    ("logistics.shipment_items", "dispatch_item_id"),
    ("logistics.shipment_items", "product_variant_id"),
    ("logistics.shipment_items", "shipment_id"),
    ("logistics.tracking_events", "reported_by"),
    ("logistics.logistics_issues", "owner_employee_id"),
    ("logistics.logistics_issues", "shipment_id"),
    ("logistics.freight_records", "shipment_id"),
    ("logistics.freight_records", "transporter_id"),
    ("logistics.delivery_confirmations", "customer_contact_id"),
    ("logistics.delivery_confirmations", "shipment_id"),
    ("logistics.delivery_confirmation_items", "confirmation_id"),
    ("logistics.delivery_confirmation_items", "shipment_item_id"),
    ("logistics.pod_documents", "shipment_id"),
    ("logistics.pod_documents", "uploaded_by"),
    ("logistics.pod_documents", "verified_by"),
    ("logistics.delivery_claims", "owner_employee_id"),
    ("logistics.delivery_claims", "shipment_id"),
    ("logistics.customer_confirmation_tokens", "contact_id"),
    ("logistics.customer_confirmation_tokens", "shipment_id"),
    ("logistics.notification_events", "contact_id"),
    ("logistics.notification_events", "shipment_id"),
    ("integration.tally_companies", "external_system_id"),
    ("integration.tally_sync_runs", "tally_company_id"),
    ("integration.tally_ledger_maps", "organisation_id"),
    ("finance.invoice_snapshots", "organisation_id"),
    ("finance.invoice_snapshots", "voucher_map_id"),
    ("finance.receipt_snapshots", "organisation_id"),
    ("integration.tally_sync_errors", "sync_run_id"),
    ("agronomy.farms", "address_id"),
    ("agronomy.farms", "organisation_id"),
    ("agronomy.farmer_cases", "assigned_employee_id"),
    ("agronomy.farmer_cases", "farm_id"),
    ("agronomy.farmer_cases", "organisation_id"),
    ("agronomy.case_recommendations", "farmer_case_id"),
    ("agronomy.case_recommendations", "recommended_by"),
    ("intelligence.ai_insights", "reviewed_by"),
    ("core.file_objects", "uploaded_by"),
)


def _fk_index_name(table: str, column: str) -> str:
    name = f"ix_{table.split('.')[1]}_{column}"
    assert len(name) <= 63, name
    return name


def upgrade() -> None:
    # 1. Identity-provider mapping ------------------------------------------------
    op.execute(
        """
        ALTER TABLE core.employees
            ADD COLUMN idp_issuer text,
            ADD COLUMN idp_subject text,
            ADD CONSTRAINT ck_employees_idp_pair
                CHECK ((idp_issuer IS NULL) = (idp_subject IS NULL)),
            ADD CONSTRAINT uq_employees_idp UNIQUE (idp_issuer, idp_subject);
        """
    )

    # 2. row_version + updated_at ---------------------------------------------------
    op.execute(
        """
        CREATE FUNCTION core.touch_updated_at() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            NEW.updated_at := now();
            RETURN NEW;
        END;
        $$;
        """
    )
    for table in MUTABLE_TABLES:
        op.execute(f"ALTER TABLE {table} ADD COLUMN row_version integer NOT NULL DEFAULT 1")
        if table not in HAD_UPDATED_AT:
            op.execute(
                f"ALTER TABLE {table} ADD COLUMN updated_at timestamptz NOT NULL DEFAULT now()"
            )
        trigger = f"trg_{table.split('.')[1]}_touch_updated_at"
        op.execute(
            f"CREATE TRIGGER {trigger} BEFORE UPDATE ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION core.touch_updated_at()"
        )

    # 3. Idempotency keys -------------------------------------------------------
    op.execute(
        """
        CREATE TABLE core.idempotency_keys (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            principal_key text NOT NULL,
            idempotency_key text NOT NULL CHECK (length(idempotency_key) BETWEEN 16 AND 128),
            http_method text NOT NULL,
            request_path text NOT NULL,
            request_hash text NOT NULL,
            response_status integer NOT NULL,
            response_body jsonb,
            created_at timestamptz NOT NULL DEFAULT now(),
            expires_at timestamptz NOT NULL,
            CONSTRAINT uq_idempotency_principal_key UNIQUE (principal_key, idempotency_key)
        );
        CREATE INDEX ix_idempotency_keys_expires_at ON core.idempotency_keys(expires_at);
        """
    )

    # 4. Transactional outbox ---------------------------------------------------
    op.execute(
        """
        CREATE TABLE core.outbox_messages (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            topic text NOT NULL,
            aggregate_type text,
            aggregate_id uuid,
            payload jsonb NOT NULL DEFAULT '{}'::jsonb,
            dedupe_key text UNIQUE,
            status text NOT NULL DEFAULT 'pending'
                CHECK (status IN ('pending','processing','sent','failed','dead')),
            attempts integer NOT NULL DEFAULT 0 CHECK (attempts >= 0),
            max_attempts integer NOT NULL DEFAULT 10 CHECK (max_attempts > 0),
            available_at timestamptz NOT NULL DEFAULT now(),
            locked_at timestamptz,
            last_error text,
            correlation_id uuid,
            created_at timestamptz NOT NULL DEFAULT now(),
            processed_at timestamptz
        );
        CREATE INDEX ix_outbox_messages_due ON core.outbox_messages(available_at)
            WHERE status IN ('pending','failed','processing');
        """
    )

    # 5. Role-grant scopes ------------------------------------------------------
    op.execute(
        f"""
        ALTER TABLE security.employee_roles DROP CONSTRAINT employee_roles_pkey;
        ALTER TABLE security.employee_roles
            ADD COLUMN id uuid NOT NULL DEFAULT gen_random_uuid(),
            ADD COLUMN granted_at timestamptz NOT NULL DEFAULT now(),
            ADD COLUMN granted_by uuid REFERENCES core.employees(id);
        ALTER TABLE security.employee_roles ADD PRIMARY KEY (id);
        ALTER TABLE security.employee_roles ALTER COLUMN scope_id DROP DEFAULT;
        ALTER TABLE security.employee_roles ALTER COLUMN scope_id DROP NOT NULL;
        UPDATE security.employee_roles SET scope_id = NULL WHERE scope_id = '{ZERO_UUID}';
        ALTER TABLE security.employee_roles DROP CONSTRAINT employee_roles_scope_type_check;
        ALTER TABLE security.employee_roles ADD CONSTRAINT employee_roles_scope_type_check
            CHECK (scope_type IN ('company','department','territory','facility','assigned_records'));
        ALTER TABLE security.employee_roles ADD CONSTRAINT ck_employee_roles_scope_id
            CHECK ((scope_type IN ('company','assigned_records')) = (scope_id IS NULL));
        CREATE UNIQUE INDEX ux_employee_roles_grant ON security.employee_roles
            (employee_id, role_id, scope_type, COALESCE(scope_id, '{ZERO_UUID}'::uuid));
        CREATE INDEX ix_employee_roles_granted_by ON security.employee_roles(granted_by);
        """
    )

    # 6. Append-only audit / ledger + API-facing audit event id ---------------
    op.execute(
        """
        ALTER TABLE security.audit_log
            ADD COLUMN event_id uuid NOT NULL DEFAULT gen_random_uuid(),
            ADD CONSTRAINT uq_audit_log_event_id UNIQUE (event_id);
        ALTER TABLE security.audit_log DROP CONSTRAINT audit_log_action_check;
        ALTER TABLE security.audit_log ADD CONSTRAINT audit_log_action_check
            CHECK (action IN ('insert','update','delete','status_change','access','deny'));
        CREATE INDEX ix_audit_log_correlation_id ON security.audit_log(correlation_id);

        CREATE FUNCTION core.forbid_mutation() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION '% on %.% is not allowed: table is append-only',
                TG_OP, TG_TABLE_SCHEMA, TG_TABLE_NAME
                USING ERRCODE = 'insufficient_privilege';
        END;
        $$;
        """
    )
    for table in APPEND_ONLY_TABLES:
        short = table.split(".")[1]
        op.execute(
            f"CREATE TRIGGER trg_{short}_append_only BEFORE UPDATE OR DELETE ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION core.forbid_mutation()"
        )
        op.execute(
            f"CREATE TRIGGER trg_{short}_no_truncate BEFORE TRUNCATE ON {table} "
            "FOR EACH STATEMENT EXECUTE FUNCTION core.forbid_mutation()"
        )

    # 7. Foreign-key indexes ----------------------------------------------------
    for table, column in FK_COLUMNS:
        op.execute(f'CREATE INDEX {_fk_index_name(table, column)} ON {table} ("{column}")')


def downgrade() -> None:
    for table, column in reversed(FK_COLUMNS):
        schema = table.split(".")[0]
        op.execute(f"DROP INDEX IF EXISTS {schema}.{_fk_index_name(table, column)}")

    for table in APPEND_ONLY_TABLES:
        short = table.split(".")[1]
        op.execute(f"DROP TRIGGER IF EXISTS trg_{short}_append_only ON {table}")
        op.execute(f"DROP TRIGGER IF EXISTS trg_{short}_no_truncate ON {table}")
    op.execute("DROP FUNCTION IF EXISTS core.forbid_mutation()")
    op.execute(
        """
        DROP INDEX IF EXISTS security.ix_audit_log_correlation_id;
        ALTER TABLE security.audit_log DROP CONSTRAINT audit_log_action_check;
        ALTER TABLE security.audit_log ADD CONSTRAINT audit_log_action_check
            CHECK (action IN ('insert','update','delete','status_change','access'));
        ALTER TABLE security.audit_log DROP COLUMN event_id;
        """
    )

    op.execute(
        f"""
        DROP INDEX IF EXISTS security.ix_employee_roles_granted_by;
        DROP INDEX IF EXISTS security.ux_employee_roles_grant;
        ALTER TABLE security.employee_roles DROP CONSTRAINT ck_employee_roles_scope_id;
        ALTER TABLE security.employee_roles DROP CONSTRAINT employee_roles_scope_type_check;
        DELETE FROM security.employee_roles WHERE scope_type = 'facility';
        ALTER TABLE security.employee_roles ADD CONSTRAINT employee_roles_scope_type_check
            CHECK (scope_type IN ('company','department','territory','assigned_records'));
        UPDATE security.employee_roles SET scope_id = '{ZERO_UUID}' WHERE scope_id IS NULL;
        ALTER TABLE security.employee_roles ALTER COLUMN scope_id SET NOT NULL;
        ALTER TABLE security.employee_roles ALTER COLUMN scope_id SET DEFAULT '{ZERO_UUID}';
        ALTER TABLE security.employee_roles DROP CONSTRAINT employee_roles_pkey;
        ALTER TABLE security.employee_roles
            DROP COLUMN id, DROP COLUMN granted_at, DROP COLUMN granted_by;
        ALTER TABLE security.employee_roles
            ADD PRIMARY KEY (employee_id, role_id, scope_type, scope_id);
        """
    )

    op.execute("DROP TABLE IF EXISTS core.outbox_messages")
    op.execute("DROP TABLE IF EXISTS core.idempotency_keys")

    for table in reversed(MUTABLE_TABLES):
        op.execute(f"DROP TRIGGER IF EXISTS trg_{table.split('.')[1]}_touch_updated_at ON {table}")
        if table not in HAD_UPDATED_AT:
            op.execute(f"ALTER TABLE {table} DROP COLUMN updated_at")
        op.execute(f"ALTER TABLE {table} DROP COLUMN row_version")
    op.execute("DROP FUNCTION IF EXISTS core.touch_updated_at()")

    op.execute(
        """
        ALTER TABLE core.employees
            DROP CONSTRAINT uq_employees_idp,
            DROP CONSTRAINT ck_employees_idp_pair,
            DROP COLUMN idp_subject,
            DROP COLUMN idp_issuer;
        """
    )
