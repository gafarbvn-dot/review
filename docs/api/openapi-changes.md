# Proposed API additions and differences from the spec

The supplied `GBO_IP_API_Specification_v1.0.yaml` defines `/health`, `/ready` and `/admin/audit-events`, which are implemented as specified and checked against the spec's schemas by `apps/api/tests/test_contract.py`.

Phase 1 also needs identity and administration endpoints that the spec does not define. They are implemented as **proposals** and listed here so GBO can accept, change or reject them before they are merged into the spec. The contract test fails if any route outside the spec plus this list is added.

All endpoints sit under `/api/v1`, return the spec's error envelope (`code`, `message`, `request_id`, `details`, `field_errors`) and echo `X-Request-ID`. The full generated schema is at `/api/v1/openapi.json` when `GBO_ENV` is not `production`.

| Method | Path | Permission | Notes |
|---|---|---|---|
| GET | `/me` | signed in | Current employee, role assignments with scopes, and effective permissions. The web app builds its navigation from this. |
| GET | `/admin/roles` | `admin.roles.read` | Roles with their permission codes. |
| GET | `/admin/employees` | `admin.employees.read` | Query `q` (name, code, email), `status`, `page`, `page_size`. |
| POST | `/admin/employees` | `admin.employees.manage` | Requires `Idempotency-Key`. Optional `idp_issuer` + `idp_subject` link the record to the identity provider. 409 `DUPLICATE_EMPLOYEE`. |
| GET | `/admin/employees/{employee_id}` | `admin.employees.read` | Returns an `ETag` carrying `row_version`. |
| PATCH | `/admin/employees/{employee_id}` | `admin.employees.manage` | Requires `If-Match`; 412 on a stale version. 409 `SELF_DEACTIVATION` (nobody can deactivate themselves). |
| POST | `/admin/employees/{employee_id}/role-assignments` | `admin.roles.assign` | Body `role_code`, `scope_type` (`company`, `assigned_records`, `territory`, `department`, `facility`), `scope_id` (required for territory, department and facility). Requires `Idempotency-Key`. 403 `PRIVILEGE_ESCALATION` when a non-Super-Admin grants `super_admin`; 409 `DUPLICATE_GRANT`. |
| GET | `/admin/scope-targets` | `admin.employees.read` | Departments, territories (with `parent_id` and type) and facilities that a role grant can be limited to. Feeds the scope picker and labels existing grants. |
| DELETE | `/admin/employees/{employee_id}/role-assignments/{assignment_id}` | `admin.roles.assign` | 204. 409 `LAST_SUPER_ADMIN` when revoking the last active company-wide Super Admin; 403 `PRIVILEGE_ESCALATION` when a non-Super-Admin revokes `super_admin`. |

Administration and audit permissions only count when held company-wide.

Every write and every denied sign-in (unmapped identity, inactive employee, missing MFA) is recorded in `security.audit_log`.

## Phase 2: CRM

### Implemented from the spec

`GET/POST /organisations`, `GET/PATCH /organisations/{id}`, `GET/POST /organisations/{id}/contacts`, `GET/POST /leads`, `GET/PATCH /leads/{id}`, `GET/POST /leads/{id}/activities` and `POST /leads/{id}/convert`. `test_contract.py` checks that responses validate against the spec's `Organisation`, `OrganisationPage`, `Contact`, `ContactList`, `LeadCaptureResult`, `Lead`, `LeadPage`, `Activity`, `ActivityList` and `LeadConvertResult` schemas.

### Proposed additions

| Method | Path | Permission | Notes |
|---|---|---|---|
| GET | `/lead-sources` | `crm.leads.read` or `crm.organisations.read` | Lead sources with stable `code` (D4). |
| GET | `/territories` | `crm.leads.read` or `crm.organisations.read` | Territory tree (flat list with `parent_id`). |
| POST | `/territories` | `crm.territories.manage` (company-wide) | Requires `Idempotency-Key`. |
| GET | `/lead-assignees` | `crm.leads.assign` | Active employees who may own leads (hold `crm.leads.manage`). |
| GET | `/organisations/{id}/360` | `crm.organisations.read` | Customer 360: account, contacts, addresses, leads, activities and a `not_yet_available` list naming the later-phase sections. |
| GET | `/organisations/{id}/addresses` | `crm.organisations.read` | |
| POST | `/organisations/{id}/addresses` | `crm.organisations.manage` | One default address per type. |
| PATCH | `/contacts/{id}` | `crm.organisations.manage` | `If-Match`. Set primary (unsets the previous one) or deactivate. |
| POST | `/leads/{id}/duplicate-matches/{match_id}/resolve` | `crm.duplicates.review` | Body `decision` (`confirmed`/`dismissed`), optional `note`. See ADR 0005. |
| POST | `/leads/{id}/duplicate-check` | `crm.leads.manage` | Re-runs matching after details change. |

### Differences from the spec, for GBO to accept or change

- **Null fields are omitted.** The spec's schemas don't declare fields as nullable, so CRM responses leave out fields that have no value instead of sending `null`.
- **`version` is added** to `Organisation`, `Contact` and `Lead`. It is the value the `ETag` carries, so clients can send `If-Match` without a separate GET.
- **Added lead fields:** `contact_name` is exposed as `name`. Also added are `organisation_name`, `organisation_type`, `gstin`, `campaign`, `crop_interest`, `priority`, `next_follow_up_at`, `notes`, `lost_reason`, `duplicate_check`, `matched_organisation_id` and `owner` (id plus name). Lead status gains `assigned`.
- **`PATCH /leads/{id}` also corrects contact details** (`name`, `phone`, `email`, `organisation_name`, `organisation_type`, `gstin`, `source_detail`, `campaign`, `crop_interest`) until the lead is converted. A phone or email must remain. Changing phone, email, GSTIN or business name re-runs duplicate matching on an open lead: pending matches that no longer apply are dismissed with a note, and new ones are recorded for review.
- **Lead list filters** go beyond the spec: `status` can repeat, plus `owner_id`, `unassigned`, `source`, `territory_id`, `due_before` (follow-up queue, ordered by due time) and `duplicate_check`.
- **`duplicate_check` is never `matched_existing`.** Matches are only flagged (`possible_duplicate`) and reviewed by a person; nothing is merged automatically (ADR 0005).
- **`POST /organisations?acknowledge_duplicates=true`.** Without it, a possible duplicate returns 409 `POSSIBLE_DUPLICATE` with `details.possible_matches`. With it, the account is created and the override is audited.
- **Conversion** returns 409 `LEAD_NOT_QUALIFIED`, `DUPLICATE_REVIEW_PENDING`, `LEAD_ALREADY_CONVERTED`, `ORGANISATION_BLOCKED` or `POSSIBLE_DUPLICATE`. In the last case, the new matches are saved on the lead for review. `LeadConvertResult` adds `contact_id`.
- **`Idempotency-Key`** is required on `POST /leads`, `/organisations`, `/territories` and `/leads/{id}/convert`, and optional on child records (`POST` contacts, addresses, activities). When sent, a retry replays the first response.
- **Organisation types** are the union of the SQL and API lists (D3). Contacts gain `preferred_language` (`en`, `hi`, `gu`).
- **`product_interest`** on leads is not stored yet. It needs the product catalogue from phase 3.

## Not included yet

- Browser OIDC sign-in (authorisation-code + PKCE). The API already validates OIDC bearer tokens; the browser flow waits on GBO choosing an identity provider.
- A typed client package generated from this schema. The web app uses a small hand-written client for now.
