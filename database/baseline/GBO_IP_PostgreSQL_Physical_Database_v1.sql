-- GBO-IP PostgreSQL Physical Database Baseline
-- Version: 1.0
-- Status: Proposed implementation baseline; review and test before production.
-- Target: PostgreSQL 15+
-- Design decisions:
--   * One active warehouse and one active manufacturing facility initially;
--     schema supports multiple locations/facilities.
--   * One TallyPrime desktop installation, connected by a local Windows connector.
--   * Shipment tracking is manually entered initially; source field allows later APIs.
--   * Customer delivery confirmation supports secure links and WhatsApp.
--   * TallyPrime remains the accounting system of record.
--
-- IMPORTANT:
--   1. Run first in a development database, not directly in production.
--   2. Configure real users, secrets, retention, backups and access policies separately.
--   3. Do not store payment card data, passwords, API secrets or raw Tally credentials here.
--   4. Financial/accounting records are synchronised references/snapshots, not replacement
--      statutory books.
--
-- PostgreSQL 15+ provides gen_random_uuid() natively.

BEGIN;

CREATE SCHEMA IF NOT EXISTS core;
CREATE SCHEMA IF NOT EXISTS security;
CREATE SCHEMA IF NOT EXISTS crm;
CREATE SCHEMA IF NOT EXISTS sales;
CREATE SCHEMA IF NOT EXISTS products;
CREATE SCHEMA IF NOT EXISTS inventory;
CREATE SCHEMA IF NOT EXISTS manufacturing;
CREATE SCHEMA IF NOT EXISTS logistics;
CREATE SCHEMA IF NOT EXISTS finance;
CREATE SCHEMA IF NOT EXISTS integration;
CREATE SCHEMA IF NOT EXISTS agronomy;
CREATE SCHEMA IF NOT EXISTS intelligence;

-- ---------------------------------------------------------------------------
-- CORE: company, people, locations and shared masters
-- ---------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS core.departments (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    code text NOT NULL UNIQUE,
    name text NOT NULL,
    is_active boolean NOT NULL DEFAULT true,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS core.employees (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    employee_code text UNIQUE,
    full_name text NOT NULL,
    work_email text UNIQUE,
    phone text,
    department_id uuid REFERENCES core.departments(id),
    reports_to_id uuid REFERENCES core.employees(id),
    employment_status text NOT NULL DEFAULT 'active'
        CHECK (employment_status IN ('active','inactive','on_leave','exited')),
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS core.organisations (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organisation_code text UNIQUE,
    legal_name text NOT NULL,
    display_name text,
    organisation_type text NOT NULL
        CHECK (organisation_type IN
        ('farmer','retailer','dealer','distributor','super_stockist','oem',
         'private_label','institutional_buyer','export_buyer','supplier',
         'transporter','other')),
    gstin text,
    pan_reference text,
    country_code char(2) NOT NULL DEFAULT 'IN',
    status text NOT NULL DEFAULT 'active'
        CHECK (status IN ('prospect','active','on_hold','inactive','blocked')),
    source_system text NOT NULL DEFAULT 'gbo_ip',
    created_at timestamptz NOT NULL DEFAULT now(),
    created_by uuid REFERENCES core.employees(id),
    updated_at timestamptz NOT NULL DEFAULT now(),
    updated_by uuid REFERENCES core.employees(id)
);

CREATE TABLE IF NOT EXISTS core.organisation_roles (
    organisation_id uuid NOT NULL REFERENCES core.organisations(id) ON DELETE CASCADE,
    role_code text NOT NULL
        CHECK (role_code IN ('customer','farmer','dealer','distributor','supplier',
                             'transporter','export_buyer','oem','institutional_buyer')),
    PRIMARY KEY (organisation_id, role_code)
);

CREATE TABLE IF NOT EXISTS core.contacts (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organisation_id uuid NOT NULL REFERENCES core.organisations(id),
    full_name text NOT NULL,
    designation text,
    phone text,
    whatsapp_phone text,
    email text,
    is_primary boolean NOT NULL DEFAULT false,
    is_active boolean NOT NULL DEFAULT true,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_contacts_org ON core.contacts(organisation_id);
CREATE INDEX IF NOT EXISTS ix_contacts_phone ON core.contacts(phone);

CREATE TABLE IF NOT EXISTS core.addresses (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organisation_id uuid NOT NULL REFERENCES core.organisations(id),
    address_type text NOT NULL CHECK (address_type IN ('billing','delivery','registered','other')),
    label text,
    line1 text NOT NULL,
    line2 text,
    village_city text,
    district text,
    state_region text,
    postal_code text,
    country_code char(2) NOT NULL DEFAULT 'IN',
    gst_state_code text,
    latitude numeric(10,7),
    longitude numeric(10,7),
    is_default boolean NOT NULL DEFAULT false,
    is_active boolean NOT NULL DEFAULT true,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_addresses_org ON core.addresses(organisation_id);

CREATE TABLE IF NOT EXISTS core.territories (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    parent_id uuid REFERENCES core.territories(id),
    name text NOT NULL,
    territory_type text NOT NULL
        CHECK (territory_type IN ('country','state','district','taluka','city','sales_zone','custom')),
    country_code char(2),
    is_active boolean NOT NULL DEFAULT true,
    UNIQUE(parent_id, name, territory_type)
);

CREATE TABLE IF NOT EXISTS core.organisation_territories (
    organisation_id uuid NOT NULL REFERENCES core.organisations(id) ON DELETE CASCADE,
    territory_id uuid NOT NULL REFERENCES core.territories(id),
    assignment_type text NOT NULL DEFAULT 'sales',
    PRIMARY KEY (organisation_id, territory_id, assignment_type)
);

-- ---------------------------------------------------------------------------
-- SECURITY AND AUDIT
-- ---------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS security.roles (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    code text NOT NULL UNIQUE,
    name text NOT NULL,
    description text,
    is_active boolean NOT NULL DEFAULT true
);

CREATE TABLE IF NOT EXISTS security.permissions (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    code text NOT NULL UNIQUE,
    description text NOT NULL
);

CREATE TABLE IF NOT EXISTS security.role_permissions (
    role_id uuid NOT NULL REFERENCES security.roles(id) ON DELETE CASCADE,
    permission_id uuid NOT NULL REFERENCES security.permissions(id) ON DELETE CASCADE,
    PRIMARY KEY(role_id, permission_id)
);

CREATE TABLE IF NOT EXISTS security.employee_roles (
    employee_id uuid NOT NULL REFERENCES core.employees(id) ON DELETE CASCADE,
    role_id uuid NOT NULL REFERENCES security.roles(id) ON DELETE CASCADE,
    scope_type text NOT NULL DEFAULT 'company'
        CHECK (scope_type IN ('company','department','territory','assigned_records')),
    scope_id uuid NOT NULL DEFAULT '00000000-0000-0000-0000-000000000000',
    PRIMARY KEY(employee_id, role_id, scope_type, scope_id)
);

CREATE TABLE IF NOT EXISTS security.audit_log (
    id bigserial PRIMARY KEY,
    schema_name text NOT NULL,
    table_name text NOT NULL,
    record_id uuid,
    action text NOT NULL CHECK (action IN ('insert','update','delete','status_change','access')),
    actor_employee_id uuid REFERENCES core.employees(id),
    actor_type text NOT NULL DEFAULT 'user'
        CHECK (actor_type IN ('user','system','integration','ai_agent')),
    occurred_at timestamptz NOT NULL DEFAULT now(),
    reason text,
    old_values jsonb,
    new_values jsonb,
    correlation_id uuid
);
CREATE INDEX IF NOT EXISTS ix_audit_record ON security.audit_log(schema_name, table_name, record_id);
CREATE INDEX IF NOT EXISTS ix_audit_time ON security.audit_log(occurred_at);

-- ---------------------------------------------------------------------------
-- CRM
-- ---------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS crm.lead_sources (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    name text NOT NULL UNIQUE,
    is_active boolean NOT NULL DEFAULT true
);

CREATE TABLE IF NOT EXISTS crm.leads (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    lead_number text NOT NULL UNIQUE,
    organisation_id uuid REFERENCES core.organisations(id),
    contact_id uuid REFERENCES core.contacts(id),
    source_id uuid REFERENCES crm.lead_sources(id),
    source_detail text,
    assigned_to uuid REFERENCES core.employees(id),
    territory_id uuid REFERENCES core.territories(id),
    interested_products jsonb NOT NULL DEFAULT '[]'::jsonb,
    status text NOT NULL DEFAULT 'new'
        CHECK (status IN ('new','contacted','qualified','converted','lost','junk')),
    qualification_notes text,
    converted_at timestamptz,
    created_at timestamptz NOT NULL DEFAULT now(),
    created_by uuid REFERENCES core.employees(id),
    updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_leads_status_owner ON crm.leads(status, assigned_to);
CREATE INDEX IF NOT EXISTS ix_leads_created ON crm.leads(created_at);

CREATE TABLE IF NOT EXISTS crm.activities (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organisation_id uuid REFERENCES core.organisations(id),
    lead_id uuid REFERENCES crm.leads(id),
    contact_id uuid REFERENCES core.contacts(id),
    owner_employee_id uuid REFERENCES core.employees(id),
    activity_type text NOT NULL
        CHECK (activity_type IN ('call','whatsapp','email','meeting','visit','task','note','other')),
    subject text NOT NULL,
    outcome text,
    due_at timestamptz,
    completed_at timestamptz,
    status text NOT NULL DEFAULT 'open'
        CHECK (status IN ('open','in_progress','completed','cancelled')),
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_activities_owner_due ON crm.activities(owner_employee_id, due_at)
    WHERE status IN ('open','in_progress');

CREATE TABLE IF NOT EXISTS crm.opportunities (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    lead_id uuid REFERENCES crm.leads(id),
    organisation_id uuid NOT NULL REFERENCES core.organisations(id),
    owner_employee_id uuid REFERENCES core.employees(id),
    title text NOT NULL,
    stage text NOT NULL DEFAULT 'qualification'
        CHECK (stage IN ('qualification','needs_analysis','quotation','negotiation',
                         'won','lost')),
    estimated_value numeric(18,2),
    currency_code char(3) NOT NULL DEFAULT 'INR',
    expected_close_date date,
    lost_reason text,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);

-- ---------------------------------------------------------------------------
-- PRODUCTS AND SALES
-- ---------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS products.product_categories (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    parent_id uuid REFERENCES products.product_categories(id),
    name text NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS products.products (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    sku text NOT NULL UNIQUE,
    product_name text NOT NULL,
    category_id uuid REFERENCES products.product_categories(id),
    product_type text NOT NULL DEFAULT 'finished_good'
        CHECK (product_type IN ('finished_good','raw_material','packing_material','service')),
    base_uom text NOT NULL,
    hsn_sac text,
    is_batch_tracked boolean NOT NULL DEFAULT true,
    is_active boolean NOT NULL DEFAULT true,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS products.product_variants (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    product_id uuid NOT NULL REFERENCES products.products(id),
    sku text NOT NULL UNIQUE,
    variant_name text NOT NULL,
    pack_size numeric(18,4),
    pack_uom text,
    units_per_case numeric(12,3),
    gross_weight_kg numeric(12,3),
    is_active boolean NOT NULL DEFAULT true,
    UNIQUE(product_id, variant_name)
);

CREATE TABLE IF NOT EXISTS products.price_lists (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    name text NOT NULL,
    customer_type text,
    currency_code char(3) NOT NULL DEFAULT 'INR',
    valid_from date NOT NULL,
    valid_to date,
    is_active boolean NOT NULL DEFAULT true,
    CHECK (valid_to IS NULL OR valid_to >= valid_from)
);

CREATE TABLE IF NOT EXISTS products.price_list_items (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    price_list_id uuid NOT NULL REFERENCES products.price_lists(id) ON DELETE CASCADE,
    product_variant_id uuid NOT NULL REFERENCES products.product_variants(id),
    unit_price numeric(18,4) NOT NULL CHECK (unit_price >= 0),
    tax_rate numeric(7,4),
    UNIQUE(price_list_id, product_variant_id)
);

CREATE TABLE IF NOT EXISTS sales.quotations (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    quotation_number text NOT NULL UNIQUE,
    opportunity_id uuid REFERENCES crm.opportunities(id),
    organisation_id uuid NOT NULL REFERENCES core.organisations(id),
    billing_address_id uuid REFERENCES core.addresses(id),
    delivery_address_id uuid REFERENCES core.addresses(id),
    status text NOT NULL DEFAULT 'draft'
        CHECK (status IN ('draft','pending_approval','approved','sent','accepted','rejected','expired','converted')),
    currency_code char(3) NOT NULL DEFAULT 'INR',
    valid_until date,
    subtotal numeric(18,2) NOT NULL DEFAULT 0,
    tax_total numeric(18,2) NOT NULL DEFAULT 0,
    grand_total numeric(18,2) NOT NULL DEFAULT 0,
    created_by uuid REFERENCES core.employees(id),
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS sales.quotation_items (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    quotation_id uuid NOT NULL REFERENCES sales.quotations(id) ON DELETE CASCADE,
    product_variant_id uuid NOT NULL REFERENCES products.product_variants(id),
    description text,
    quantity numeric(18,4) NOT NULL CHECK (quantity > 0),
    unit_price numeric(18,4) NOT NULL CHECK (unit_price >= 0),
    tax_rate numeric(7,4),
    line_total numeric(18,2) NOT NULL
);

CREATE TABLE IF NOT EXISTS sales.sales_orders (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    order_number text NOT NULL UNIQUE,
    organisation_id uuid NOT NULL REFERENCES core.organisations(id),
    quotation_id uuid REFERENCES sales.quotations(id),
    billing_address_id uuid REFERENCES core.addresses(id),
    delivery_address_id uuid REFERENCES core.addresses(id),
    order_date date NOT NULL DEFAULT CURRENT_DATE,
    requested_delivery_date date,
    status text NOT NULL DEFAULT 'draft'
        CHECK (status IN ('draft','pending_approval','confirmed','partially_fulfilled',
                          'fulfilled','cancelled','on_hold')),
    currency_code char(3) NOT NULL DEFAULT 'INR',
    payment_terms text,
    freight_terms text,
    subtotal numeric(18,2) NOT NULL DEFAULT 0,
    tax_total numeric(18,2) NOT NULL DEFAULT 0,
    grand_total numeric(18,2) NOT NULL DEFAULT 0,
    created_by uuid REFERENCES core.employees(id),
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_orders_customer_date ON sales.sales_orders(organisation_id, order_date DESC);

CREATE TABLE IF NOT EXISTS sales.order_items (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    sales_order_id uuid NOT NULL REFERENCES sales.sales_orders(id),
    product_variant_id uuid NOT NULL REFERENCES products.product_variants(id),
    description text,
    ordered_qty numeric(18,4) NOT NULL CHECK (ordered_qty > 0),
    unit_price numeric(18,4) NOT NULL CHECK (unit_price >= 0),
    tax_rate numeric(7,4),
    line_total numeric(18,2) NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_order_items_order ON sales.order_items(sales_order_id);

CREATE TABLE IF NOT EXISTS sales.order_status_history (
    id bigserial PRIMARY KEY,
    sales_order_id uuid NOT NULL REFERENCES sales.sales_orders(id),
    old_status text,
    new_status text NOT NULL,
    changed_by uuid REFERENCES core.employees(id),
    changed_at timestamptz NOT NULL DEFAULT now(),
    reason text
);

-- ---------------------------------------------------------------------------
-- INVENTORY AND FUTURE MULTI-WAREHOUSE SUPPORT
-- ---------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS inventory.facilities (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    facility_code text NOT NULL UNIQUE,
    facility_name text NOT NULL,
    facility_type text NOT NULL
        CHECK (facility_type IN ('warehouse','manufacturing','combined','transit')),
    address_id uuid REFERENCES core.addresses(id),
    is_active boolean NOT NULL DEFAULT true,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS inventory.bins (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    facility_id uuid NOT NULL REFERENCES inventory.facilities(id),
    bin_code text NOT NULL,
    description text,
    is_active boolean NOT NULL DEFAULT true,
    UNIQUE(facility_id, bin_code)
);

CREATE TABLE IF NOT EXISTS inventory.batches (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    product_id uuid NOT NULL REFERENCES products.products(id),
    batch_number text NOT NULL,
    manufacturing_facility_id uuid REFERENCES inventory.facilities(id),
    manufactured_on date,
    expiry_date date,
    quality_status text NOT NULL DEFAULT 'pending'
        CHECK (quality_status IN ('pending','released','rejected','quarantined')),
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE(product_id, batch_number)
);

CREATE TABLE IF NOT EXISTS inventory.stock_movements (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    facility_id uuid NOT NULL REFERENCES inventory.facilities(id),
    bin_id uuid REFERENCES inventory.bins(id),
    product_id uuid NOT NULL REFERENCES products.products(id),
    batch_id uuid REFERENCES inventory.batches(id),
    movement_type text NOT NULL
        CHECK (movement_type IN ('receipt','issue','transfer_in','transfer_out',
                                 'production_in','production_out','adjustment','return')),
    quantity numeric(18,4) NOT NULL CHECK (quantity > 0),
    reference_type text,
    reference_id uuid,
    occurred_at timestamptz NOT NULL DEFAULT now(),
    created_by uuid REFERENCES core.employees(id),
    notes text
);
CREATE INDEX IF NOT EXISTS ix_stock_product_facility ON inventory.stock_movements(product_id, facility_id, occurred_at);

CREATE TABLE IF NOT EXISTS inventory.stock_reservations (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    order_item_id uuid NOT NULL REFERENCES sales.order_items(id),
    facility_id uuid NOT NULL REFERENCES inventory.facilities(id),
    batch_id uuid REFERENCES inventory.batches(id),
    reserved_qty numeric(18,4) NOT NULL CHECK (reserved_qty > 0),
    status text NOT NULL DEFAULT 'active'
        CHECK (status IN ('active','released','consumed','cancelled')),
    created_at timestamptz NOT NULL DEFAULT now()
);

-- ---------------------------------------------------------------------------
-- MANUFACTURING: enabled structurally, activated when required
-- ---------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS manufacturing.boms (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    product_id uuid NOT NULL REFERENCES products.products(id),
    version text NOT NULL,
    output_qty numeric(18,4) NOT NULL CHECK (output_qty > 0),
    output_uom text NOT NULL,
    status text NOT NULL DEFAULT 'draft'
        CHECK (status IN ('draft','approved','retired')),
    UNIQUE(product_id, version)
);

CREATE TABLE IF NOT EXISTS manufacturing.bom_items (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    bom_id uuid NOT NULL REFERENCES manufacturing.boms(id) ON DELETE CASCADE,
    input_product_id uuid NOT NULL REFERENCES products.products(id),
    input_qty numeric(18,4) NOT NULL CHECK (input_qty > 0),
    input_uom text NOT NULL
);

CREATE TABLE IF NOT EXISTS manufacturing.production_orders (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    production_number text NOT NULL UNIQUE,
    facility_id uuid NOT NULL REFERENCES inventory.facilities(id),
    bom_id uuid REFERENCES manufacturing.boms(id),
    output_product_id uuid NOT NULL REFERENCES products.products(id),
    planned_qty numeric(18,4) NOT NULL CHECK (planned_qty > 0),
    actual_qty numeric(18,4),
    status text NOT NULL DEFAULT 'planned'
        CHECK (status IN ('planned','released','in_progress','completed','cancelled')),
    planned_start timestamptz,
    completed_at timestamptz,
    created_at timestamptz NOT NULL DEFAULT now()
);

-- ---------------------------------------------------------------------------
-- LOGISTICS: manual tracking first; provider/API-ready data model
-- ---------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS logistics.transporters (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organisation_id uuid REFERENCES core.organisations(id),
    transporter_code text UNIQUE,
    name text NOT NULL,
    gstin text,
    contact_name text,
    phone text,
    email text,
    status text NOT NULL DEFAULT 'active'
        CHECK (status IN ('active','inactive','blocked')),
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS logistics.vehicles (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    transporter_id uuid REFERENCES logistics.transporters(id),
    registration_number text NOT NULL UNIQUE,
    vehicle_type text,
    capacity_kg numeric(14,3),
    is_active boolean NOT NULL DEFAULT true
);

CREATE TABLE IF NOT EXISTS logistics.dispatches (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    dispatch_number text NOT NULL UNIQUE,
    sales_order_id uuid NOT NULL REFERENCES sales.sales_orders(id),
    facility_id uuid NOT NULL REFERENCES inventory.facilities(id),
    dispatch_date timestamptz,
    status text NOT NULL DEFAULT 'planned'
        CHECK (status IN ('planned','picking','packed','ready','dispatched','cancelled')),
    invoice_reference text,
    eway_bill_number text,
    created_by uuid REFERENCES core.employees(id),
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_dispatch_order ON logistics.dispatches(sales_order_id);

CREATE TABLE IF NOT EXISTS logistics.dispatch_items (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    dispatch_id uuid NOT NULL REFERENCES logistics.dispatches(id) ON DELETE CASCADE,
    order_item_id uuid NOT NULL REFERENCES sales.order_items(id),
    product_variant_id uuid NOT NULL REFERENCES products.product_variants(id),
    batch_id uuid REFERENCES inventory.batches(id),
    quantity_packed numeric(18,4) NOT NULL CHECK (quantity_packed > 0),
    package_count numeric(14,3),
    gross_weight_kg numeric(14,3)
);

CREATE TABLE IF NOT EXISTS logistics.shipments (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    shipment_number text NOT NULL UNIQUE,
    dispatch_id uuid NOT NULL REFERENCES logistics.dispatches(id),
    transporter_id uuid REFERENCES logistics.transporters(id),
    vehicle_id uuid REFERENCES logistics.vehicles(id),
    destination_address_id uuid REFERENCES core.addresses(id),
    transport_mode text NOT NULL DEFAULT 'road'
        CHECK (transport_mode IN ('road','rail','air','sea','courier','other')),
    lr_gr_number text,
    container_number text,
    seal_number text,
    shipping_line text,
    booking_reference text,
    bill_of_lading text,
    dispatch_at timestamptz,
    estimated_delivery_at timestamptz,
    delivered_at timestamptz,
    status text NOT NULL DEFAULT 'planned'
        CHECK (status IN ('planned','dispatched','in_transit','delayed','exception',
                          'out_for_delivery','delivered_confirmation_pending',
                          'customer_confirmed','pod_pending','pod_verified',
                          'partially_delivered','claim_open','closed','returned','cancelled')),
    tracking_method text NOT NULL DEFAULT 'manual'
        CHECK (tracking_method IN ('manual','transporter_api','shipping_line_api','other')),
    freight_currency char(3) NOT NULL DEFAULT 'INR',
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_shipments_status_eta ON logistics.shipments(status, estimated_delivery_at);

CREATE TABLE IF NOT EXISTS logistics.shipment_items (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    shipment_id uuid NOT NULL REFERENCES logistics.shipments(id) ON DELETE CASCADE,
    dispatch_item_id uuid NOT NULL REFERENCES logistics.dispatch_items(id),
    product_variant_id uuid NOT NULL REFERENCES products.product_variants(id),
    batch_id uuid REFERENCES inventory.batches(id),
    quantity_dispatched numeric(18,4) NOT NULL CHECK (quantity_dispatched > 0),
    quantity_transporter_delivered numeric(18,4),
    quantity_customer_confirmed numeric(18,4),
    quantity_damaged numeric(18,4) NOT NULL DEFAULT 0,
    quantity_short numeric(18,4) NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS logistics.tracking_events (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    shipment_id uuid NOT NULL REFERENCES logistics.shipments(id) ON DELETE CASCADE,
    event_type text NOT NULL,
    event_status text,
    location_text text,
    event_at timestamptz NOT NULL DEFAULT now(),
    reported_by uuid REFERENCES core.employees(id),
    source text NOT NULL DEFAULT 'manual'
        CHECK (source IN ('manual','transporter','customer','api','system')),
    notes text,
    evidence_object_key text
);
CREATE INDEX IF NOT EXISTS ix_tracking_shipment_time ON logistics.tracking_events(shipment_id, event_at DESC);

CREATE TABLE IF NOT EXISTS logistics.logistics_issues (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    shipment_id uuid NOT NULL REFERENCES logistics.shipments(id),
    issue_type text NOT NULL,
    severity text NOT NULL DEFAULT 'medium'
        CHECK (severity IN ('low','medium','high','critical')),
    description text NOT NULL,
    owner_employee_id uuid REFERENCES core.employees(id),
    reported_at timestamptz NOT NULL DEFAULT now(),
    resolution_due_at timestamptz,
    status text NOT NULL DEFAULT 'open'
        CHECK (status IN ('open','investigating','waiting_external','resolved','closed')),
    resolution_notes text,
    resolved_at timestamptz
);

CREATE TABLE IF NOT EXISTS logistics.freight_records (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    shipment_id uuid NOT NULL REFERENCES logistics.shipments(id),
    transporter_id uuid REFERENCES logistics.transporters(id),
    estimated_amount numeric(18,2),
    actual_amount numeric(18,2),
    currency_code char(3) NOT NULL DEFAULT 'INR',
    freight_payer text NOT NULL DEFAULT 'company'
        CHECK (freight_payer IN ('company','customer','third_party')),
    transporter_bill_number text,
    tally_voucher_reference text,
    payment_status text NOT NULL DEFAULT 'unbilled'
        CHECK (payment_status IN ('unbilled','billed','part_paid','paid','disputed')),
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS logistics.delivery_confirmations (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    shipment_id uuid NOT NULL REFERENCES logistics.shipments(id),
    confirmation_channel text NOT NULL
        CHECK (confirmation_channel IN ('secure_link','whatsapp','customer_portal','employee_entry')),
    confirmation_status text NOT NULL
        CHECK (confirmation_status IN ('complete','partial','damaged','wrong_goods',
                                       'not_received','rejected','other')),
    customer_contact_id uuid REFERENCES core.contacts(id),
    confirmed_at timestamptz,
    customer_remarks text,
    verification_status text NOT NULL DEFAULT 'pending'
        CHECK (verification_status IN ('pending','verified','rejected')),
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS logistics.delivery_confirmation_items (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    confirmation_id uuid NOT NULL REFERENCES logistics.delivery_confirmations(id) ON DELETE CASCADE,
    shipment_item_id uuid NOT NULL REFERENCES logistics.shipment_items(id),
    quantity_received numeric(18,4) NOT NULL DEFAULT 0 CHECK (quantity_received >= 0),
    quantity_damaged numeric(18,4) NOT NULL DEFAULT 0 CHECK (quantity_damaged >= 0),
    quantity_short numeric(18,4) NOT NULL DEFAULT 0 CHECK (quantity_short >= 0),
    condition_notes text
);

CREATE TABLE IF NOT EXISTS logistics.pod_documents (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    shipment_id uuid NOT NULL REFERENCES logistics.shipments(id),
    document_type text NOT NULL
        CHECK (document_type IN ('signed_lr','delivery_challan','e_pod','photo','customer_acknowledgement','other')),
    object_key text NOT NULL,
    original_filename text,
    mime_type text,
    uploaded_by uuid REFERENCES core.employees(id),
    uploaded_at timestamptz NOT NULL DEFAULT now(),
    verification_status text NOT NULL DEFAULT 'pending'
        CHECK (verification_status IN ('pending','verified','rejected')),
    verified_by uuid REFERENCES core.employees(id),
    verified_at timestamptz,
    rejection_reason text
);

CREATE TABLE IF NOT EXISTS logistics.delivery_claims (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    shipment_id uuid NOT NULL REFERENCES logistics.shipments(id),
    claim_number text NOT NULL UNIQUE,
    claim_type text NOT NULL
        CHECK (claim_type IN ('shortage','damage','wrong_product','non_delivery','rejection','other')),
    description text NOT NULL,
    claimed_amount numeric(18,2),
    currency_code char(3) NOT NULL DEFAULT 'INR',
    status text NOT NULL DEFAULT 'reported'
        CHECK (status IN ('reported','evidence_pending','investigating','awaiting_transporter',
                          'resolution_proposed','approved','rejected','closed')),
    owner_employee_id uuid REFERENCES core.employees(id),
    created_at timestamptz NOT NULL DEFAULT now(),
    closed_at timestamptz
);

CREATE TABLE IF NOT EXISTS logistics.customer_confirmation_tokens (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    shipment_id uuid NOT NULL REFERENCES logistics.shipments(id),
    contact_id uuid REFERENCES core.contacts(id),
    token_hash text NOT NULL UNIQUE,
    expires_at timestamptz NOT NULL,
    used_at timestamptz,
    revoked_at timestamptz,
    created_at timestamptz NOT NULL DEFAULT now()
);
-- Store only a cryptographic hash of the one-time token, never the raw token.

CREATE TABLE IF NOT EXISTS logistics.notification_events (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    shipment_id uuid REFERENCES logistics.shipments(id),
    contact_id uuid REFERENCES core.contacts(id),
    channel text NOT NULL CHECK (channel IN ('whatsapp','sms','email','portal')),
    template_code text NOT NULL,
    event_type text NOT NULL,
    provider_message_id text,
    send_status text NOT NULL DEFAULT 'queued'
        CHECK (send_status IN ('queued','sent','delivered','read','failed')),
    sent_at timestamptz,
    delivered_at timestamptz,
    failure_reason text,
    created_at timestamptz NOT NULL DEFAULT now()
);

-- ---------------------------------------------------------------------------
-- FINANCE REFERENCES AND TALLYPRIME CONNECTOR
-- ---------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS integration.external_systems (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    system_code text NOT NULL UNIQUE,
    system_name text NOT NULL,
    system_type text NOT NULL,
    is_active boolean NOT NULL DEFAULT true
);

CREATE TABLE IF NOT EXISTS integration.tally_companies (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    external_system_id uuid NOT NULL REFERENCES integration.external_systems(id),
    tally_company_name text NOT NULL,
    tally_company_guid text,
    financial_year_start date,
    financial_year_end date,
    is_primary boolean NOT NULL DEFAULT false,
    is_active boolean NOT NULL DEFAULT true
);

CREATE TABLE IF NOT EXISTS integration.tally_sync_runs (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tally_company_id uuid NOT NULL REFERENCES integration.tally_companies(id),
    started_at timestamptz NOT NULL DEFAULT now(),
    completed_at timestamptz,
    sync_type text NOT NULL,
    status text NOT NULL DEFAULT 'running'
        CHECK (status IN ('running','success','partial','failed')),
    records_read integer NOT NULL DEFAULT 0,
    records_created integer NOT NULL DEFAULT 0,
    records_updated integer NOT NULL DEFAULT 0,
    error_count integer NOT NULL DEFAULT 0,
    error_summary text
);

CREATE TABLE IF NOT EXISTS integration.tally_ledger_maps (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tally_company_id uuid NOT NULL REFERENCES integration.tally_companies(id),
    organisation_id uuid NOT NULL REFERENCES core.organisations(id),
    tally_ledger_name text NOT NULL,
    tally_master_id text,
    last_synced_at timestamptz,
    UNIQUE(tally_company_id, organisation_id),
    UNIQUE(tally_company_id, tally_ledger_name)
);

CREATE TABLE IF NOT EXISTS integration.tally_voucher_maps (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tally_company_id uuid NOT NULL REFERENCES integration.tally_companies(id),
    gbo_record_type text NOT NULL,
    gbo_record_id uuid NOT NULL,
    voucher_type text NOT NULL,
    voucher_number text NOT NULL,
    voucher_date date,
    tally_master_id text,
    last_altered_at timestamptz,
    last_synced_at timestamptz,
    UNIQUE(tally_company_id, voucher_type, voucher_number)
);
CREATE INDEX IF NOT EXISTS ix_tally_voucher_gbo ON integration.tally_voucher_maps(gbo_record_type, gbo_record_id);

CREATE TABLE IF NOT EXISTS finance.invoice_snapshots (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tally_company_id uuid NOT NULL REFERENCES integration.tally_companies(id),
    voucher_map_id uuid REFERENCES integration.tally_voucher_maps(id),
    organisation_id uuid REFERENCES core.organisations(id),
    invoice_number text NOT NULL,
    invoice_date date,
    due_date date,
    currency_code char(3) NOT NULL DEFAULT 'INR',
    invoice_amount numeric(18,2) NOT NULL,
    outstanding_amount numeric(18,2),
    snapshot_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE(tally_company_id, invoice_number, invoice_date)
);

CREATE TABLE IF NOT EXISTS finance.receipt_snapshots (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tally_company_id uuid NOT NULL REFERENCES integration.tally_companies(id),
    voucher_type text NOT NULL,
    voucher_number text NOT NULL,
    voucher_date date,
    organisation_id uuid REFERENCES core.organisations(id),
    amount numeric(18,2) NOT NULL,
    currency_code char(3) NOT NULL DEFAULT 'INR',
    reference_invoice_number text,
    snapshot_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE(tally_company_id, voucher_type, voucher_number)
);

CREATE TABLE IF NOT EXISTS integration.tally_sync_errors (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    sync_run_id uuid NOT NULL REFERENCES integration.tally_sync_runs(id),
    record_type text,
    external_record_key text,
    error_code text,
    error_message text NOT NULL,
    occurred_at timestamptz NOT NULL DEFAULT now(),
    resolved_at timestamptz
);

-- ---------------------------------------------------------------------------
-- AGRONOMY / FARMER SUPPORT
-- ---------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS agronomy.farms (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organisation_id uuid NOT NULL REFERENCES core.organisations(id),
    farm_name text,
    address_id uuid REFERENCES core.addresses(id),
    area numeric(14,3),
    area_uom text,
    latitude numeric(10,7),
    longitude numeric(10,7),
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS agronomy.farmer_cases (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    case_number text NOT NULL UNIQUE,
    organisation_id uuid NOT NULL REFERENCES core.organisations(id),
    farm_id uuid REFERENCES agronomy.farms(id),
    assigned_employee_id uuid REFERENCES core.employees(id),
    crop text NOT NULL,
    variety text,
    plant_age_years numeric(8,2),
    growth_stage text,
    problem_description text NOT NULL,
    severity text CHECK (severity IN ('low','medium','high','critical')),
    status text NOT NULL DEFAULT 'open'
        CHECK (status IN ('open','assigned','investigating','recommendation_given','follow_up','resolved','closed')),
    opened_at timestamptz NOT NULL DEFAULT now(),
    resolved_at timestamptz
);

CREATE TABLE IF NOT EXISTS agronomy.case_recommendations (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    farmer_case_id uuid NOT NULL REFERENCES agronomy.farmer_cases(id),
    recommendation_text text NOT NULL,
    recommended_by uuid REFERENCES core.employees(id),
    recommended_at timestamptz NOT NULL DEFAULT now(),
    follow_up_date date,
    outcome_notes text
);

-- ---------------------------------------------------------------------------
-- INTELLIGENCE, EVENTS AND FILE METADATA
-- ---------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS intelligence.business_events (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    event_type text NOT NULL,
    aggregate_type text NOT NULL,
    aggregate_id uuid NOT NULL,
    payload jsonb NOT NULL DEFAULT '{}'::jsonb,
    occurred_at timestamptz NOT NULL DEFAULT now(),
    processed_at timestamptz,
    processing_status text NOT NULL DEFAULT 'pending'
        CHECK (processing_status IN ('pending','processing','processed','failed')),
    correlation_id uuid
);
CREATE INDEX IF NOT EXISTS ix_business_events_pending ON intelligence.business_events(occurred_at)
    WHERE processing_status IN ('pending','failed');

CREATE TABLE IF NOT EXISTS intelligence.ai_insights (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    insight_type text NOT NULL,
    title text NOT NULL,
    summary text NOT NULL,
    severity text NOT NULL DEFAULT 'info'
        CHECK (severity IN ('info','low','medium','high','critical')),
    source_records jsonb NOT NULL DEFAULT '[]'::jsonb,
    generated_at timestamptz NOT NULL DEFAULT now(),
    data_as_of timestamptz,
    status text NOT NULL DEFAULT 'new'
        CHECK (status IN ('new','reviewed','actioned','dismissed')),
    reviewed_by uuid REFERENCES core.employees(id),
    reviewed_at timestamptz
);

CREATE TABLE IF NOT EXISTS core.file_objects (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    object_key text NOT NULL UNIQUE,
    original_filename text NOT NULL,
    mime_type text,
    file_size_bytes bigint,
    checksum_sha256 text,
    uploaded_by uuid REFERENCES core.employees(id),
    uploaded_at timestamptz NOT NULL DEFAULT now(),
    access_classification text NOT NULL DEFAULT 'internal'
        CHECK (access_classification IN ('public','internal','confidential','restricted'))
);

-- ---------------------------------------------------------------------------
-- INITIAL CONFIGURATION NOTES (seed controlled master data separately)
-- ---------------------------------------------------------------------------
-- Create one active facility record for the current warehouse/site.
-- If the same premises include manufacturing and warehousing, facility_type='combined'.
-- Future locations are added as additional facility rows; no schema redesign required.
--
-- Create one integration.external_systems row with system_code='TALLYPRIME_DESKTOP'.
-- Create one integration.tally_companies row per company maintained inside that installation.
-- The current assumption is one Tally installation, NOT necessarily one Tally company.
--
-- Shipment tracking_events.source='manual' is the initial operating mode.
-- API sources can be enabled later without changing the event table.
--
-- Customer confirmation supports secure_link and whatsapp channels.
-- Secure link tokens are random, one-time, expiring values; store only token_hash.
--
-- Recommended next migrations (not included in this baseline):
--   * Row-level security policies and application roles.
--   * Trigger-based audit capture for selected critical tables.
--   * Views for available stock, order fulfilment, shipment reconciliation,
--     receivables ageing and executive dashboard.
--   * Controlled stored procedures for stock posting and order/dispatch transitions.
--   * Tally connector staging tables for raw XML payloads with restricted retention.
--
COMMIT;
