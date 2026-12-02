"""CRM vertical slice: P1 corrections from docs/spec-review.md (sections 4.1, 4.2, 8 P1).

Decisions D2-D5 are not yet answered by GBO; this migration applies the documented
safe defaults (docs/decisions/0005-crm-provisional-rules.md):
  D2 duplicate rules  - exact normalised phone / email / GSTIN / organisation name,
                        flagged for human review, never merged automatically.
  D3 organisation types - union of the SQL and API values.
  D4 lead sources     - the sources named in the build prompt.
  D5 numbering        - LD/<financial year>/<6 digits>, per financial year.

Changes:
 1. core.document_sequences for gap-tolerant, per-period document numbers.
 2. Organisations: phone, email, notes, account owner, normalised match keys,
    widened type list, one sales territory per organisation.
 3. Contacts: preferred_language, normalised match keys, one active primary contact.
 4. Lead sources: stable `code`; seeded from the build prompt's list.
 5. Leads: raw contact fields captured before any organisation exists, campaign,
    crop interest, priority, follow-up date, notes, lost reason, customer type,
    duplicate-check status, matched organisation; `assigned` status.
 6. Activities: occurred_at, notes, next_follow_up_at, created_by.
 7. crm.lead_duplicate_matches: the pending/confirmed/dismissed review record.
 8. CRM permissions and draft grants.

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-02
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ORG_TYPES_V1 = (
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
)
# D3 default: union of SQL and API values until GBO confirms the list.
ORG_TYPES = (*ORG_TYPES_V1, "exporter", "importer", "institution")

# D4 default: the sources listed in the build prompt (section 8A) plus manual entry.
LEAD_SOURCES: tuple[tuple[str, str], ...] = (
    ("manual", "Manual entry"),
    ("website", "Website"),
    ("whatsapp", "WhatsApp"),
    ("facebook", "Facebook"),
    ("phone", "Telephone"),
    ("exhibition", "Exhibition"),
    ("referral", "Referral"),
    ("dealer", "Dealer"),
    ("email", "Email"),
    ("other", "Other"),
)

PERMISSIONS: tuple[tuple[str, str], ...] = (
    ("crm.organisations.read", "View customer accounts, contacts, addresses and customer 360"),
    ("crm.organisations.manage", "Create and update customer accounts, contacts and addresses"),
    ("crm.leads.read", "View leads and their activity history"),
    ("crm.leads.capture", "Capture new leads"),
    ("crm.leads.manage", "Update lead status, priority, notes and follow-ups; log activities"),
    ("crm.leads.assign", "Assign leads to other employees"),
    ("crm.leads.convert", "Convert qualified leads into customer accounts"),
    ("crm.duplicates.review", "Confirm or dismiss possible duplicate matches"),
    ("crm.territories.manage", "Create sales territories"),
)

_ALL = tuple(code for code, _ in PERMISSIONS)
_READ = ("crm.organisations.read", "crm.leads.read")
_WORK = (
    *_READ,
    "crm.organisations.manage",
    "crm.leads.capture",
    "crm.leads.manage",
    "crm.leads.convert",
)
# DRAFT grants, documented in docs/role-permission-matrix.md.
GRANTS: dict[str, tuple[str, ...]] = {
    "super_admin": _ALL,
    "sales_manager": (*_WORK, "crm.leads.assign", "crm.duplicates.review"),
    "sales_executive": _WORK,
    "export_manager": _WORK,
    "executive": _READ,
    "auditor": _READ,
    "agronomist": ("crm.organisations.read",),
    "finance": ("crm.organisations.read",),
    "dispatch_logistics": ("crm.organisations.read",),
}


def _in_list(values: Sequence[str]) -> str:
    return ", ".join(f"'{v}'" for v in values)


def upgrade() -> None:
    # 1. Document numbering ---------------------------------------------------------
    op.execute(
        """
        CREATE TABLE core.document_sequences (
            doc_type text NOT NULL,
            period text NOT NULL,
            next_value bigint NOT NULL DEFAULT 1 CHECK (next_value > 0),
            PRIMARY KEY (doc_type, period)
        );
        """
    )

    # 2. Organisations ----------------------------------------------------------------
    op.execute(
        f"""
        ALTER TABLE core.organisations
            ADD COLUMN phone text,
            ADD COLUMN phone_normalised text,
            ADD COLUMN email text,
            ADD COLUMN email_normalised text,
            ADD COLUMN name_normalised text,
            ADD COLUMN notes text,
            ADD COLUMN account_owner_id uuid REFERENCES core.employees(id),
            DROP CONSTRAINT organisations_organisation_type_check,
            ADD CONSTRAINT organisations_organisation_type_check
                CHECK (organisation_type IN ({_in_list(ORG_TYPES)}));
        CREATE INDEX ix_organisations_phone_norm ON core.organisations(phone_normalised);
        CREATE INDEX ix_organisations_email_norm ON core.organisations(email_normalised);
        CREATE INDEX ix_organisations_name_norm ON core.organisations(name_normalised);
        CREATE INDEX ix_organisations_gstin ON core.organisations(gstin);
        CREATE INDEX ix_organisations_account_owner ON core.organisations(account_owner_id);
        CREATE UNIQUE INDEX uq_organisation_sales_territory
            ON core.organisation_territories(organisation_id) WHERE assignment_type = 'sales';
        """
    )

    # 3. Contacts ---------------------------------------------------------------------
    op.execute(
        """
        ALTER TABLE core.contacts
            ADD COLUMN preferred_language text CHECK (preferred_language IN ('en','hi','gu')),
            ADD COLUMN phone_normalised text,
            ADD COLUMN whatsapp_normalised text,
            ADD COLUMN email_normalised text;
        CREATE INDEX ix_contacts_phone_norm ON core.contacts(phone_normalised);
        CREATE INDEX ix_contacts_whatsapp_norm ON core.contacts(whatsapp_normalised);
        CREATE INDEX ix_contacts_email_norm ON core.contacts(email_normalised);
        CREATE UNIQUE INDEX uq_contacts_one_primary
            ON core.contacts(organisation_id) WHERE is_primary AND is_active;
        """
    )

    # 4. Lead sources -----------------------------------------------------------------
    op.execute("ALTER TABLE crm.lead_sources ADD COLUMN code text UNIQUE")
    bind = op.get_bind()
    for code, name in LEAD_SOURCES:
        bind.execute(
            sa.text(
                "INSERT INTO crm.lead_sources (code, name) VALUES (:code, :name) "
                "ON CONFLICT (name) DO UPDATE SET code = EXCLUDED.code"
            ),
            {"code": code, "name": name},
        )
    op.execute("ALTER TABLE crm.lead_sources ALTER COLUMN code SET NOT NULL")

    # 5. Leads ------------------------------------------------------------------------
    op.execute(
        f"""
        ALTER TABLE crm.leads
            ADD COLUMN contact_name text,
            ADD COLUMN phone text,
            ADD COLUMN phone_normalised text,
            ADD COLUMN email text,
            ADD COLUMN email_normalised text,
            ADD COLUMN organisation_name text,
            ADD COLUMN organisation_name_normalised text,
            ADD COLUMN organisation_type text
                CHECK (organisation_type IN ({_in_list(ORG_TYPES)})),
            ADD COLUMN gstin text,
            ADD COLUMN campaign text,
            ADD COLUMN crop_interest jsonb NOT NULL DEFAULT '[]'::jsonb,
            ADD COLUMN priority text NOT NULL DEFAULT 'normal'
                CHECK (priority IN ('low','normal','high','urgent')),
            ADD COLUMN next_follow_up_at timestamptz,
            ADD COLUMN notes text,
            ADD COLUMN lost_reason text,
            ADD COLUMN duplicate_status text NOT NULL DEFAULT 'new_record'
                CHECK (duplicate_status IN ('new_record','possible_duplicate','reviewed')),
            ADD COLUMN matched_organisation_id uuid REFERENCES core.organisations(id),
            DROP CONSTRAINT leads_status_check,
            ADD CONSTRAINT leads_status_check
                CHECK (status IN ('new','assigned','contacted','qualified','converted','lost','junk')),
            ADD CONSTRAINT ck_leads_converted
                CHECK ((status = 'converted') = (converted_at IS NOT NULL)),
            ADD CONSTRAINT ck_leads_contact_present
                CHECK (contact_name IS NOT NULL OR contact_id IS NOT NULL);
        CREATE INDEX ix_leads_phone_norm ON crm.leads(phone_normalised);
        CREATE INDEX ix_leads_email_norm ON crm.leads(email_normalised);
        CREATE INDEX ix_leads_org_name_norm ON crm.leads(organisation_name_normalised);
        CREATE INDEX ix_leads_gstin ON crm.leads(gstin);
        CREATE INDEX ix_leads_matched_org ON crm.leads(matched_organisation_id);
        CREATE INDEX ix_leads_follow_up ON crm.leads(assigned_to, next_follow_up_at)
            WHERE status NOT IN ('converted','lost','junk');
        """
    )

    # 6. Activities -------------------------------------------------------------------
    op.execute(
        """
        ALTER TABLE crm.activities
            ADD COLUMN occurred_at timestamptz,
            ADD COLUMN notes text,
            ADD COLUMN next_follow_up_at timestamptz,
            ADD COLUMN created_by uuid REFERENCES core.employees(id);
        CREATE INDEX ix_activities_created_by ON crm.activities(created_by);
        CREATE INDEX ix_activities_lead_time ON crm.activities(lead_id, occurred_at);
        """
    )

    # 7. Duplicate review -------------------------------------------------------------
    op.execute(
        """
        CREATE TABLE crm.lead_duplicate_matches (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            lead_id uuid NOT NULL REFERENCES crm.leads(id) ON DELETE CASCADE,
            matched_organisation_id uuid REFERENCES core.organisations(id),
            matched_lead_id uuid REFERENCES crm.leads(id),
            match_reasons text[] NOT NULL CHECK (cardinality(match_reasons) > 0),
            status text NOT NULL DEFAULT 'pending'
                CHECK (status IN ('pending','confirmed','dismissed')),
            resolved_by uuid REFERENCES core.employees(id),
            resolved_at timestamptz,
            resolution_note text,
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now(),
            row_version integer NOT NULL DEFAULT 1,
            CONSTRAINT ck_match_target
                CHECK ((matched_organisation_id IS NULL) <> (matched_lead_id IS NULL)),
            CONSTRAINT ck_match_not_self CHECK (matched_lead_id IS DISTINCT FROM lead_id),
            CONSTRAINT ck_match_resolution
                CHECK ((status = 'pending') = (resolved_at IS NULL))
        );
        CREATE UNIQUE INDEX uq_lead_duplicate_match ON crm.lead_duplicate_matches (
            lead_id,
            COALESCE(matched_organisation_id, '00000000-0000-0000-0000-000000000000'::uuid),
            COALESCE(matched_lead_id, '00000000-0000-0000-0000-000000000000'::uuid)
        );
        CREATE INDEX ix_ldm_org ON crm.lead_duplicate_matches(matched_organisation_id);
        CREATE INDEX ix_ldm_lead_match ON crm.lead_duplicate_matches(matched_lead_id);
        CREATE INDEX ix_ldm_resolved_by ON crm.lead_duplicate_matches(resolved_by);
        CREATE INDEX ix_ldm_pending ON crm.lead_duplicate_matches(lead_id) WHERE status = 'pending';
        CREATE TRIGGER trg_lead_duplicate_matches_touch BEFORE UPDATE
            ON crm.lead_duplicate_matches FOR EACH ROW EXECUTE FUNCTION core.touch_updated_at();
        """
    )

    # 8. Permissions ------------------------------------------------------------------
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
    op.execute("DROP TABLE crm.lead_duplicate_matches")
    op.execute(
        """
        DROP INDEX crm.ix_activities_created_by;
        DROP INDEX crm.ix_activities_lead_time;
        ALTER TABLE crm.activities
            DROP COLUMN occurred_at, DROP COLUMN notes,
            DROP COLUMN next_follow_up_at, DROP COLUMN created_by;
        """
    )
    op.execute(
        """
        UPDATE crm.leads SET status = 'new' WHERE status = 'assigned';
        ALTER TABLE crm.leads
            DROP CONSTRAINT ck_leads_contact_present,
            DROP CONSTRAINT ck_leads_converted,
            DROP CONSTRAINT leads_status_check,
            ADD CONSTRAINT leads_status_check
                CHECK (status IN ('new','contacted','qualified','converted','lost','junk')),
            DROP COLUMN contact_name, DROP COLUMN phone, DROP COLUMN phone_normalised,
            DROP COLUMN email, DROP COLUMN email_normalised, DROP COLUMN organisation_name,
            DROP COLUMN organisation_name_normalised, DROP COLUMN organisation_type,
            DROP COLUMN gstin, DROP COLUMN campaign, DROP COLUMN crop_interest,
            DROP COLUMN priority, DROP COLUMN next_follow_up_at, DROP COLUMN notes,
            DROP COLUMN lost_reason, DROP COLUMN duplicate_status,
            DROP COLUMN matched_organisation_id;
        """
    )
    op.execute("ALTER TABLE crm.lead_sources DROP COLUMN code")
    bind.execute(
        sa.text("DELETE FROM crm.lead_sources WHERE name = ANY(:names)"),
        {"names": [name for _, name in LEAD_SOURCES]},
    )
    op.execute(
        """
        DROP INDEX core.uq_contacts_one_primary;
        ALTER TABLE core.contacts
            DROP COLUMN preferred_language, DROP COLUMN phone_normalised,
            DROP COLUMN whatsapp_normalised, DROP COLUMN email_normalised;
        """
    )
    op.execute(
        f"""
        DROP INDEX core.uq_organisation_sales_territory;
        UPDATE core.organisations SET organisation_type = 'other'
            WHERE organisation_type NOT IN ({_in_list(ORG_TYPES_V1)});
        ALTER TABLE core.organisations
            DROP CONSTRAINT organisations_organisation_type_check,
            ADD CONSTRAINT organisations_organisation_type_check
                CHECK (organisation_type IN ({_in_list(ORG_TYPES_V1)})),
            DROP COLUMN phone, DROP COLUMN phone_normalised, DROP COLUMN email,
            DROP COLUMN email_normalised, DROP COLUMN name_normalised, DROP COLUMN notes,
            DROP COLUMN account_owner_id;
        """
    )
    op.execute("DROP TABLE core.document_sequences")
