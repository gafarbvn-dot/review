# GBO-IP Specification Review

**Status:** Phase 0 deliverable — draft for GBO and technical-lead review
**Date:** 2 December 2026
**Reviewed artifacts** (copied unchanged into `docs/specs/`, SHA-256 verified against `GBO_IP_SHA256SUMS.txt`):

| Artifact | Lines | How it was checked |
|---|---|---|
| `GBO_IP_PostgreSQL_Physical_Database_v1.sql` | 957 | Read in full; **applied to an empty PostgreSQL 16.2 database** (embedded, throwaway); re-applied a second time; catalog queries run for unindexed FKs, triggers and columns |
| `GBO_IP_API_Specification_v1.0.yaml` | 2,159 | Read in full; **validated with `openapi-spec-validator` (OpenAPI 3.1) — result: OK** |
| `GBO_IP_Backend_Implementation_Blueprint_v1.0.md` | 476 | Read in full |
| `GBO_IP_Developer_Master_Build_Prompt_v1.0.md` | 767 | Read in full |

The specifications have **not** been modified. Everything below is a finding or a proposal; nothing here is approved until GBO / the technical lead signs it off.

---

## 1. Summary

1. **Both artifacts are technically sound on their own.** The SQL runs cleanly on PostgreSQL 16.2 (64 tables across 12 schemas) and is re-runnable; the OpenAPI document is valid 3.1.
2. **They are not yet aligned with each other.** Almost every resource has field-name, enum or structural differences between SQL and API. These are not cosmetic: several would cause runtime failures (e.g. the public confirmation page cannot submit what the API requires — see §4.6 #1).
3. **Four structural decisions must be made before the sales/inventory slices** (they change table shapes, not just names):
   - What is stocked and sold: **product or product variant (pack)?** (§4.3)
   - **Stock ledger sign convention** — the SQL has no way to record a negative adjustment or reversal (§4.4).
   - **Units of measure** — no UOM columns on order, reservation or movement rows; no conversion table (§4.4).
   - **Shipment status model** — one 15-value enum mixes transport, confirmation, POD and claim states (§4.6).
4. **Phase 1 (platform foundation) is blocked only on small, schema-level additions** we can make ourselves (identity-provider subject on employees, entity versions, idempotency store, outbox, facility scope). None needs a GBO business decision; IdP choice can be deferred behind a dev-only auth mode as the brief allows.
5. **Several workflows the brief requires have no API at all**: POD verification, claim resolution, quotation approve/accept, reservation release, WhatsApp webhooks, addresses, employee/role administration, Tally company/mapping management, agronomy review. (§5)

---

## 2. Confirmed alignment

These points are consistent across all four documents and can be built as specified:

- Modular monolith; FastAPI + SQLAlchemy 2 + Alembic + PostgreSQL; Next.js web; separate worker; Windows Tally connector.
- UUID primary keys (except audit log — see §4.9), `timestamptz` everywhere, `/api/v1` base path, 25/100 pagination.
- Schema-per-module layout in SQL matches blueprint module list (core, security, crm, products, sales, inventory, manufacturing, logistics, finance, integration, agronomy, intelligence).
- Multi-facility and multi-Tally-company support is present structurally (`inventory.facilities`, `integration.tally_companies`).
- TallyPrime is a read source; finance tables are snapshots, not a ledger. Connector is outbound-only polling with its own credential (`connectorAuth`).
- Confirmation tokens: hash-only storage (`token_hash UNIQUE`), expiry, single-use (`used_at`), revocation (`revoked_at`).
- Manual tracking first with a `source`/`tracking_method` column ready for APIs.
- Append-only stock ledger *intent* is stated in API and brief (but not enforced in SQL — see §6).
- Money as decimal; `numeric` in SQL, decimal strings in API (with exceptions — §4.10).
- Idempotency-Key required on retryable creates; If-Match on PATCH.
- Separate public (unauthenticated) confirmation routes.

---

## 3. Inconsistencies between the blueprint and the build prompt

| Topic | Blueprint | Build prompt | Proposed resolution |
|---|---|---|---|
| PostgreSQL version | 16+ (15 acceptable) | 15+ | **Target 16** (tested on 16.2); keep SQL 15-compatible |
| Job queue | Celery *or* Dramatiq | Redis + Celery | **Redis + Celery** (prompt is the master brief) |
| Repo layout | `apps/tally-connector`, `deploy/` | `connectors/tally-windows`, `infra/`, `packages/` | **Use the prompt's layout** (§8); it adds `packages/api-client` for the typed client the prompt requires |
| Roles | 11 roles; "Warehouse" | 12 roles; adds **Export Manager**; "Warehouse Operator" | Use the prompt's 12; confirm with GBO |
| AI provider | Provider-neutral | Provider-neutral | API spec's `x-gbo-ip-security-and-operations` names **OpenAI** secrets — remove vendor name |

---

## 4. Field, enum and structure mismatches (SQL ↔ API)

Notation: **SQL** = `GBO_IP_PostgreSQL_Physical_Database_v1.sql`, **API** = OpenAPI schemas. "Blocking" = will cause wrong behaviour or runtime failure if implemented as written.

### 4.1 Organisations and contacts

| # | Item | SQL | API | Severity |
|---|---|---|---|---|
| 1 | Name field | `legal_name` (+ `display_name`) | `name` | Naming |
| 2 | `organisation_type` enum | `export_buyer`, `institutional_buyer` | `exporter`, `importer`, `institution` | **Blocking** — values rejected by CHECK |
| 3 | Status enum | includes `on_hold` | no `on_hold` | Minor |
| 4 | Phone / email / notes on organisation | not present (only on contacts) | present on create/patch | **Blocking** — nowhere to store |
| 5 | Territory | M:N table `organisation_territories` | single `territory_id` | Structural |
| 6 | `roles` | CHECK-constrained `role_code` values | free-text string array | Validation gap |
| 7 | Contact name | `full_name` | `name` | Naming |
| 8 | WhatsApp number | `whatsapp_phone` | `whatsapp` | Naming |
| 9 | `preferred_language` (en/hi/gu) | missing | present | **Blocking** — needed for template language |
| 10 | Addresses | `core.addresses` table exists | **no API at all** | **Blocking** — orders/quotations reference `billing_address_id`/`delivery_address_id` |
| 11 | Versioning | no `version` column on any table | `version` exposed; `If-Match` on PATCH | **Blocking** for optimistic concurrency |

### 4.2 CRM (leads, activities, opportunities)

| # | Item | SQL | API | Severity |
|---|---|---|---|---|
| 1 | Raw lead contact data | lead only has FKs `organisation_id`/`contact_id` | `name`, `phone`, `email`, `organisation_name` on lead | **Blocking** — a website lead can't be stored without first creating an org/contact, which defeats duplicate review |
| 2 | Status enum | no `assigned` | includes `assigned` | **Blocking** |
| 3 | Source | FK `source_id` to `lead_sources` | free-text `source` string | Structural |
| 4 | Missing on lead | — | `campaign`, `crop_interest`, `priority`, `next_follow_up_at`, `notes`, `matched_organisation_id` | **Blocking** |
| 5 | Product interest | `interested_products jsonb` | `product_interest` uuid[] | Naming / FK integrity lost in jsonb |
| 6 | Activity time | `due_at`, `completed_at` | required `occurred_at`, `next_follow_up_at` | **Blocking** |
| 7 | Activity subject | `NOT NULL` | optional | **Blocking** — inserts fail |
| 8 | Activity `notes`, `created_by` | missing | present | Gap |
| 9 | Opportunities | full table | **no API**; lead convert doesn't create one | Decide: keep for v1 or defer |
| 10 | Duplicate-review record | none | `possible_matches` returned on capture | Gap — no table records the pending match decision or who resolved it |

### 4.3 Products and pricing

| # | Item | SQL | API | Severity |
|---|---|---|---|---|
| 1 | **Sellable unit** | quotation/order/dispatch items reference **`product_variant_id`** | items reference **`product_id`**; API has **no variants** | **Blocking — structural decision** |
| 2 | `product_type` | `finished_good`, `raw_material`, `packing_material`, `service` (inventory nature) | `fertilizer`, `biostimulant`, `biofertilizer`, `soil_conditioner`, `input`, `service`, `other` (commercial class) | These are **two different attributes**; propose keeping both (`product_type` + `product_class` or category) |
| 3 | Names | `product_name`, `base_uom`, `is_active` | `name`, `base_unit`, `active` | Naming |
| 4 | `description` | missing | present | Gap |
| 5 | `hsn_sac`, `is_batch_tracked` | present | missing from API | Gap — batch tracking drives dispatch validation |
| 6 | Price lists | tables exist | **no API** | Gap |
| 7 | Categories | table exists | no API | Gap |

**Proposal:** stock and sell at **variant (SKU/pack) level**, since GBO sells packs (e.g. 1 kg, 25 kg bag). Batches stay at product level or move to variant level — needs a production-side answer (is one batch filled into several pack sizes?).

### 4.4 Inventory

| # | Item | SQL | API | Severity |
|---|---|---|---|---|
| 1 | **Ledger sign** | `quantity > 0` and no direction column | `adjustment_in/out`, `reversal`, `production_consumption` | **Blocking** — a reversal or negative adjustment cannot be expressed; on-hand cannot be summed unambiguously |
| 2 | Movement types | `receipt, issue, transfer_in, transfer_out, production_in, production_out, adjustment, return` | `receipt, production_output, production_consumption, dispatch, transfer_in, transfer_out, adjustment_in, adjustment_out, return_in, reversal` | **Blocking** — 6 API values rejected |
| 3 | **UOM** | no unit column on `order_items`, `stock_movements`, `stock_reservations`, `dispatch_items` | every quantity carries `unit` | **Blocking** — the unit sent is silently dropped; no conversion table though brief requires central conversions |
| 4 | Stock keyed on | `product_id` | `product_id` (but orders on variant in SQL) | See §4.3 #1 |
| 5 | Reservation shape | one row per order item | header (`order_id`, `facility_id`) + items | Structural |
| 6 | Reservation status | `active, released, consumed, cancelled` | `active, partially_fulfilled, fulfilled, released, expired` | **Blocking** |
| 7 | Facility type | `warehouse, manufacturing, combined, transit` | `warehouse, manufacturing_plant, office, third_party` | **Blocking** |
| 8 | Batch dates | `manufactured_on`, `quality_status` | `manufacture_date`, `status` | Naming |
| 9 | Bins | table | no API | Gap |
| 10 | Batch creation | — | no endpoint to create a batch on goods receipt (only via production completion) | **Gap** — opening stock and purchased raw materials need batches |
| 11 | Reversal link | no `reverses_movement_id` | `reversal` type | Gap |

### 4.5 Sales

| # | Item | SQL | API | Severity |
|---|---|---|---|---|
| 1 | Quotation status | `draft, pending_approval, approved, sent, accepted, rejected, expired, converted` | `draft, submitted, approved, rejected, accepted, expired, converted` | **Blocking** |
| 2 | Quotation versions/revisions | none | brief requires "versioned quotation", "preserve revisions" | **Gap** |
| 3 | Approvals | no approval table anywhere | brief requires approval history; `pending_approval` statuses exist | **Gap** — needs `approval_requests` table + endpoints |
| 4 | `payment_terms`, `delivery_terms` on quotation | missing | present | Gap |
| 5 | `discount_percent` | missing on item tables | present (as float — see §4.10) | Gap |
| 6 | Tax | `tax_rate numeric` | `tax_code string` | Structural; tax rules pending GBO |
| 7 | Order fields | `billing_address_id`, `freight_terms` | `customer_po_number`, `internal_notes` | Each side missing the other's |
| 8 | Order status enum | defined in SQL | free string in API | Contract gap |
| 9 | Line UOM | missing | `Quantity.unit` | See §4.4 #3 |

### 4.6 Logistics, confirmation, POD, claims

| # | Item | Detail | Severity |
|---|---|---|---|
| 1 | **Public confirmation round-trip is broken** | `PublicConfirmationView.items` returns only `description` + `dispatched_quantity`; `PublicConfirmationSubmit.items` **requires `dispatch_item_id`**. The page has no id to send back. Also, exposing `dispatch_item_id` contradicts "never expose internal database IDs through public confirmation links". | **Blocking** — propose opaque per-token line refs (`line_ref: 1..n`) |
| 2 | Confirmation item key | SQL `delivery_confirmation_items.shipment_item_id`; API `dispatch_item_id` | **Blocking** |
| 3 | Shipment items never created | SQL needs `shipment_items` (confirmation hangs off them); `ShipmentCreate` has no items | **Blocking** — propose v1 rule: one shipment per dispatch; server copies dispatch items |
| 4 | Dispatch ↔ shipment cardinality | SQL allows many shipments per dispatch; API `Dispatch.shipment_id` is singular | Decide |
| 5 | Transport fields on dispatch | API `DispatchCreate` carries `vehicle_number`, `transporter_id`, `lr_number`, `freight`; SQL holds these on `shipments`/`freight_records` | Structural |
| 6 | `batch_id` required on dispatch items | API requires it; SQL `products.is_batch_tracked` can be false | **Blocking** for non-batch products |
| 7 | Stock posting moment | API workflow posts stock at dispatch *creation*; SQL dispatch statuses (`planned → picking → packed → ready → dispatched`) imply posting at `dispatched` | **Decision** |
| 8 | Shipment fields | API `transporter_name` (required), `driver_phone`, `tracking_reference` — missing in SQL | Gap |
| 9 | Tracking mode enum | SQL `manual, transporter_api, shipping_line_api, other`; API `manual, carrier_api` | **Blocking** |
| 10 | Tracking event | SQL `event_type` free text, `event_at`, no recorded-at; API enum `event_type`, `event_time`; acceptance test requires "event time, recorded time, actor" | **Gap** — add `recorded_at` |
| 11 | Tracking evidence | SQL `evidence_object_key` (string); API `attachment_id` (file id) | Structural — use FK to `core.file_objects` |
| 12 | Logistics issue | SQL free-text `issue_type`; status `waiting_external`; API enum + `awaiting_customer`; API `affected_items`, `attachment_ids` not in SQL | **Blocking** |
| 13 | Confirmation status vocab | SQL `complete, partial, damaged, wrong_goods, not_received, rejected, other`; API `received_complete, received_with_discrepancy, not_received` + separate `condition` | **Blocking** |
| 14 | Confirmation fields missing in SQL | `confirmer_name`, `confirmer_phone`, `received_at`, `condition`, `acknowledgement`, `verification_method`, link to the **token consumed** | **Blocking** — brief requires confirmer name |
| 15 | Channel vocab | SQL `secure_link, whatsapp, customer_portal, employee_entry`; API `verification_method: secure_token, otp, verified_whatsapp, staff_recorded` | Naming |
| 16 | Per-item damaged/short | SQL stores; API submits only `received_quantity` + reason | Decide |
| 17 | Confirmation request record | API returns `request_id`, accepts `require_otp`, `language`, `channels`; SQL token table stores none of these; no OTP table | Gap |
| 18 | POD storage | SQL duplicates file metadata (`object_key`, `mime_type`…) on `pod_documents`; API references `file_id` | Structural — FK to `core.file_objects` |
| 19 | POD doc types | SQL `signed_lr, delivery_challan, e_pod, photo, customer_acknowledgement, other`; API `signed_pod, delivery_photo, lorry_receipt, eway_bill, other` | **Blocking** |
| 20 | Claim types | API adds `quality`, `freight`; SQL adds `rejection` | **Blocking** |
| 21 | Claim status | SQL 8 states (`reported…closed`); API 6 different states (`open, under_review, approved, rejected, settled, closed`) | **Blocking** |
| 22 | Claim resolution | no resolution type (credit/replacement), notes, items, evidence links, status history | Gap — brief requires them |
| 23 | Shipment status | single 15-value enum mixing transport (`in_transit`), confirmation (`customer_confirmed`), POD (`pod_verified`) and claims (`claim_open`) | **Design risk** — a shipment can be `delivered`, `pod_pending` and `claim_open` at once. Propose separate `transport_status`, `confirmation_status`, `pod_status`, `has_open_claim` |

### 4.7 Notifications and files

| # | Item | Detail | Severity |
|---|---|---|---|
| 1 | Channels | API includes `secure_link` as a notification channel; SQL `notification_events.channel` has no such value. A link must travel over *some* transport (WhatsApp/SMS/email) | Decision |
| 2 | Duplicate-send protection | no unique idempotency key on `notification_events` | **Gap** — brief: "do not create duplicate customer messages on worker retries" |
| 3 | Consent / opt-in | no table | **Gap** — required by brief and WhatsApp policy |
| 4 | Template registry | no table | Gap |
| 5 | Scope | `notification_events` only links to shipments | Gap — leads/orders/cases need notifications too |
| 6 | File lifecycle | `core.file_objects` lacks `purpose`, related entity, upload state, **malware-scan status** | **Gap** — "require verification before trusted" can't be tracked |
| 7 | `access_classification = 'public'` | allowed | Conflicts with "private object storage"; propose removing |
| 8 | Download | no signed-download endpoint | Gap |

### 4.8 TallyPrime integration and finance

| # | Item | Detail | Severity |
|---|---|---|---|
| 1 | Sync run status | SQL `running, success, partial, failed`; API `queued, running, succeeded, partial, failed` | **Blocking** — `queued` is the state `POST /tally/sync-runs` creates |
| 2 | Connector registry | no table for connector identity, credential hash, last heartbeat, version | **Gap** |
| 3 | Connector jobs | no job table backing `/tally/connector/jobs/next` | **Gap** |
| 4 | Sync request params | `data_scope`, `mode`, `from_date`, `to_date` not stored | Gap |
| 5 | **Voucher idempotency key** | `UNIQUE(tally_company_id, voucher_type, voucher_number)` — Tally voucher numbers commonly **restart each financial year**, so FY2 voucher "1" collides with FY1 voucher "1" | **Blocking** — brief itself says key on company + stable identity + FY; prefer Tally GUID/MasterID |
| 6 | Invoice uniqueness | `UNIQUE(company, invoice_number, invoice_date)` with nullable `invoice_date` → NULLs bypass uniqueness | Bug |
| 7 | Snapshot history | unique keys force overwrite of snapshots; brief forbids deleting snapshot history | Decision: versioned snapshots or overwrite + audit |
| 8 | Missing data types | no outstanding snapshot, credit-note or ledger snapshot tables; receipts allocate to invoices via one text field (bill-wise allocation is many-to-many) | Gap |
| 9 | Ledger mapping cardinality | `UNIQUE(tally_company_id, organisation_id)` — one org can have only one ledger per company | Decision |
| 10 | Result upload | `ConnectorJobResult` has only counts + `result_reference`; no endpoint to upload the normalised data itself | **Gap** |
| 11 | Arbitrary payload | `ConnectorJob.payload` is `additionalProperties: true`; brief: connector must not accept arbitrary commands | Tighten to per-`job_type` schemas |
| 12 | Raw payload staging / reconciliation results | not in SQL (listed as future) | Needed for Phase 5 |

### 4.9 Agronomy, intelligence, audit, security admin

| # | Item | Detail | Severity |
|---|---|---|---|
| 1 | Farm | API `crop`, `variety`, `irrigation_source`, `location_text`, soil/water test file ids — none in SQL | **Blocking** |
| 2 | Case | API `symptoms`, `paclobutrazol_history`, `pump_capacity_litres`, `photo_file_ids` — not in SQL; `problem_summary` vs `problem_description`; status enums differ | **Blocking**. Note: `paclobutrazol_history`/`pump_capacity_litres` are mango-specific; propose a crop-specific `attributes jsonb` with configured field sets |
| 3 | Recommendation | API: products/dose/method/timing, `safety_notes`, `source_references`, `ai_generated`, `review_status`; SQL has only text + author | **Blocking** — the review gate the brief requires has nowhere to live |
| 4 | Review workflow | no reviewer columns, no approve/reject endpoint | **Gap** |
| 5 | Audit id | SQL `bigserial`; API `uuid` | **Blocking** for contract |
| 6 | Audit fields | SQL `schema_name/table_name/old_values/new_values/correlation_id uuid`; API `entity_type/change_summary/request_id string` | Naming/structure |
| 7 | Scope types | `employee_roles.scope_type` = company, department, territory, assigned_records — **no `facility`** | **Blocking** — brief requires facility scope |
| 8 | Scope sentinel | `scope_id` defaults to all-zero UUID, no FK | Design smell; propose nullable + CHECK |
| 9 | Employee ↔ IdP | `core.employees` has no IdP subject/issuer column | **Blocking for Phase 1** |
| 10 | Admin API | no endpoints for employees, roles, permissions, role assignment, territories, `/me` | Gap |

### 4.10 Cross-cutting contract issues

| # | Item | Detail |
|---|---|---|
| 1 | Floats in API | `discount_percent`, `plant_age_years`, `pump_capacity_litres`, `conversion_rate` are JSON `number` — contradicts "decimal strings". `discount_percent` affects money and must be a decimal string |
| 2 | Precision | API `Quantity` allows 6 dp; SQL `numeric(18,4)` → silent rounding. `Money` allows 4 dp; totals are `numeric(18,2)` |
| 3 | Negative quantities | `Quantity` pattern allows `-`; order/dispatch quantities must be positive (server validation) |
| 4 | Undeclared responses | 401, 403, 429 not declared on operations; 422 declared only on `POST /leads`; 404 missing on most item GETs |
| 5 | Headers | `ETag` response header and `X-Request-ID` not declared |
| 6 | Client-set server facts | `RecommendationCreate.author_id`, `review_status`, `ai_generated`; `TrackingEventCreate.source` — all should be set by the server from the authenticated principal/context |
| 7 | Document numbers | no numbering scheme for `lead_number`, `quotation_number`, `order_number`, `dispatch_number`, `shipment_number`, `claim_number`, `case_number` (Indian practice is usually per financial year) |

---

## 5. Missing API operations for required workflows

Grouped by build phase. Per the brief, each will be proposed as an OpenAPI change before implementation.

**Phase 1 — foundation:** `GET /me`; employees CRUD; roles/permissions read; role assignment with scope; `GET /lead-sources`, `/territories`.

**Phase 2 — CRM:** organisation addresses CRUD; `PATCH /contacts/{id}`; `GET /organisations/{id}/360` (customer 360); duplicate-review resolve endpoint; global search (`GET /search?q=`); activity list across owner (follow-up queue: `GET /activities?owner_id=&due_before=`).

**Phase 3 — sales:** product variants and categories; price lists; `GET/PATCH /quotations/{id}`; quotation revise/approve/reject/send/accept; approval request list/decide; `POST /sales-orders/{id}/cancel|hold|amend`; `GET /sales-orders/{id}/status-history`.

**Phase 4 — inventory & logistics:** facilities/bins CRUD; `POST /batches`; `GET /inventory/movements`; `POST /inventory/reservations/{id}/release`; transporters/vehicles master; `PATCH /dispatches/{id}` status transitions; `GET /shipments` (dispatch board); `PATCH /shipments/{id}/issues/{id}`; confirmation status + `POST …/revoke`; `GET /shipments/{id}/pod`, `POST /pod/{id}/verify|reject`; `GET /claims`, `PATCH /claims/{id}`, claim resolve/close; **WhatsApp BSP webhook** (status callbacks + inbound confirmation replies); `GET /files/{id}/download-url`.

**Phase 5 — Tally:** Tally companies list/register; connector registration and credential rotation; ledger/voucher mapping list/edit; sync errors list; reconciliation report; snapshot reads (invoices, receipts, outstanding); connector data-upload endpoint.

**Phase 6 — manufacturing & agronomy:** BOM CRUD/approve; production order release/issue materials/QC; batch genealogy read; `GET /agronomy/cases/{id}`; recommendation review approve/reject; follow-up/outcome recording.

---

## 6. Security gaps

| # | Gap | Risk | Proposal |
|---|---|---|---|
| S1 | Confirmation token in **URL path** (`/public/delivery-confirmations/{token}`) | Token leaks into proxy/access logs, browser history and `Referer` headers | Strip token from access logs; `Referrer-Policy: no-referrer`; consider exchanging the URL token for a short-lived session on first GET |
| S2 | Internal UUIDs exposed on public submit (`dispatch_item_id`) | Contradicts the spec's own rule; enables enumeration probing | Opaque per-token line refs (§4.6 #1) |
| S3 | No OTP storage, attempt counter or lockout | OTP brute force | Add `confirmation_otps` with hashed code, attempts, expiry |
| S4 | Client-supplied `author_id`, `review_status`, `ai_generated` | A user can impersonate an author or **self-approve** an agronomic recommendation | Server derives author; review status changes only via reviewer endpoint with permission check |
| S5 | `audit_log` not protected | Rows can be updated/deleted by the app role | Revoke UPDATE/DELETE from app role; insert-only role or trigger guard |
| S6 | No audit triggers, no RLS (both deferred in SQL) | Audit completeness depends entirely on app code | Accept for v1 with service-layer audit + tests; RLS as later migration (brief: "where appropriate") |
| S7 | No facility scope type | Warehouse users can't be limited to their facility | Add `facility` to `scope_type` |
| S8 | Connector: no registry, no rotation, unrestricted job payload | Stolen token can't be scoped or rotated; server could push arbitrary instructions | Connector table with credential hash + allowed companies; typed job payloads |
| S9 | `access_classification='public'` on files | Accidental public exposure | Remove value |
| S10 | PII without retention/consent fields | Farmer location/photos, phone numbers, PAN | Retention policy (GBO decision #7) + consent table; restrict `pan_reference` to finance role |
| S11 | Rate limits undeclared | Public endpoints and lead capture abusable | Declare 429 + limits per route |
| S12 | Webhook verification | No webhook endpoint defined yet | Signature verification + provider event-ID dedupe table when added |

---

## 7. Migration and data-integrity risks

1. **`CREATE TABLE IF NOT EXISTS` masks drift.** Re-running the script on a database with an older table shape succeeds silently. The SQL must be converted into an Alembic baseline migration and never run directly in staging/production (brief agrees).
2. **`updated_at` is never maintained** — no triggers exist (0 user triggers found). Set it in the ORM or add triggers.
3. **101 foreign-key columns have no index** (catalog query against the applied schema). Affects joins and makes `ON DELETE CASCADE` parent deletes scan whole tables. Add indexes in the baseline migration, prioritising high-volume tables (stock movements, order/dispatch/shipment items, audit, activities).
4. **No partial unique indexes** for: one primary contact per org, one default address per type, one primary Tally company, normalised phone/email for dedupe.
5. **GSTIN uniqueness** — not constrained. One legal entity can have one GSTIN per state, so `UNIQUE(gstin)` per organisation is wrong; a GSTIN-per-address model may be needed (GBO decision).
6. **Redundant columns that can disagree:** `dispatch_items.product_variant_id` vs its `order_items` row; `shipment_items.batch_id` vs `dispatch_items.batch_id`; stored totals vs line sums. Enforce in service + constraint tests.
7. **No over-dispatch guard in the database.** Cumulative dispatched ≤ ordered is service-only; needs row locking on the order item and a concurrency test.
8. **Snapshot overwrite** (§4.8 #7) and **FY voucher-number collision** (§4.8 #5).
9. **Opening data:** brief forbids importing unverified opening stock/balances as authoritative — need an `opening_balance` movement type plus a sign-off record.
10. **Local environment:** this machine has **no Docker and no PostgreSQL**; system Python is 3.9 (`uv` can provide 3.12). Docker Desktop (or an alternative) is needed for the prescribed Docker Compose setup.

---

## 8. Proposed corrections (prioritised)

**P0 — before Phase 1 code (technical, no GBO decision needed):**
1. Add `idp_issuer`, `idp_subject` (unique pair) to `core.employees`.
2. Add `version integer` to all mutable master/transaction tables for ETag/If-Match.
3. Add `core.idempotency_keys` (key, principal, route, request hash, response, expiry).
4. Add `core.outbox` (or repurpose `intelligence.business_events`) with attempts, next-attempt time and dedupe key.
5. Add `facility` scope type; replace zero-UUID sentinel with nullable `scope_id` + CHECK.
6. Make `security.audit_log` insert-only for the application role; align its contract (§4.9 #5–6).
7. Index all FKs in the Alembic baseline; add `updated_at` handling.
8. Declare 401/403/404/422/429, `ETag` and `X-Request-ID` across the OpenAPI.

**P1 — before Phase 2 (CRM):**
9. Add raw contact fields + `campaign`, `priority`, `next_follow_up_at`, `notes` to `crm.leads`; add `assigned` status; add a duplicate-match review table.
10. Align activity columns (`occurred_at`, `notes`, `created_by`, nullable `subject`).
11. Align organisation type/status enums; add organisation phone/email/notes or drop them from the API; add `preferred_language` to contacts.
12. Add address endpoints.

**P2 — before Phase 3/4 (needs GBO decisions in §9):**
13. Variant-level selling and stocking (pending decision D1).
14. Ledger direction (`direction` ±1 or signed quantity), unified movement-type vocabulary, `reverses_movement_id`, `opening_balance` type.
15. UOM master + conversion table; unit columns on all quantity rows.
16. Approval requests table; quotation revisions.
17. Split shipment status into separate dimensions; create shipment items server-side; fix the public confirmation round-trip with opaque line refs; add confirmer/verification fields and token link.
18. Unify POD, claim, issue, tracking and facility enums; move POD/evidence to `file_objects` FKs; add file scan status.
19. Notification idempotency key, consent and template tables.

**P3 — before Phase 5/6:**
20. Tally connector, job, raw-payload, outstanding, credit-note and reconciliation tables; FY/GUID-based voucher keys; typed job payloads; result upload endpoint.
21. Agronomy farm/case/recommendation columns, crop-specific attributes, and review workflow.
22. Production material issues, batch genealogy and QC checkpoint tables.

---

## 9. Decision register

### Blocking — needed before the named phase

| ID | Decision | Owner | Needed before | Safe default if unanswered |
|---|---|---|---|---|
| D1 | Do GBO sell and stock at **pack/variant** level? Is one production batch filled into several pack sizes? | Sales + Production | Phase 3 | Variant-level selling and stock; batch at product level |
| D2 | **Lead duplicate-matching rules** (phone, email, GSTIN, name) and who resolves matches | Sales lead | Phase 2 | Exact normalised phone/email/GSTIN → "possible duplicate"; never auto-merge |
| D3 | **Organisation type list** and channel roles (exporter vs export buyer, etc.) | Sales lead | Phase 2 | Union of SQL + API values, configurable |
| D4 | **Lead sources** and territory hierarchy (state/district/taluka/zone) | Sales lead | Phase 2 | Sources from the brief; state → district only |
| D5 | **Document numbering** formats (per FY? prefixes?) | Finance | Phase 2 | `LD/2026-27/000001` style, per FY |
| D6 | **Approval matrix** — discount, credit, quotation, stock-adjustment thresholds | Leadership | Phase 3 | Every discount and adjustment requires manager approval (configurable) |
| D7 | **Tax treatment** — GST rates/codes, HSN source; do quotations show tax? | Finance | Phase 3 | Tax rate copied from product master; no auto-calculation |
| D8 | When is stock **posted** — dispatch created or dispatch marked dispatched? | Dispatch + Finance | Phase 4 | Reserve at creation, post issue at `dispatched` |
| D9 | One shipment per dispatch in v1? | Dispatch | Phase 4 | Yes |
| D10 | How is the secure link **delivered** if not WhatsApp (SMS? email?) and is OTP required? | Dispatch + Leadership | Phase 4 | WhatsApp only; OTP off; 72 h expiry |
| D11 | **WhatsApp BSP**, number ownership, template approval process | Leadership | Phase 4 (WhatsApp part) | Adapter with a log-only fake provider in dev |
| D12 | Claim resolution types (credit note, replacement, write-off) and who approves | Finance + Dispatch | Phase 4 | Record decision only; credit notes stay in Tally |
| D13 | **Tally**: version, Windows host, company names, voucher types, whether voucher numbers reset per FY, ledger-to-customer cardinality | Finance | Phase 5 | — (must inspect real install) |
| D14 | Agronomy review policy — who may approve, when `not_required` is allowed | Technical head | Phase 6 | All recommendations require review |
| D15 | **Retention/privacy** for farmer photos/locations, confirmations, audit logs | Leadership | Before pilot with real data | Retain all; no real PII in dev/staging |

### Can safely wait (implement behind configuration)

- **Identity provider** (Google Workspace / Entra / other) — dev-only auth mode until chosen; production start-up refuses dev auth.
- **Hosting provider/region** — Docker images are provider-neutral; India region preferred.
- Supported UI languages beyond en/hi/gu.
- Opportunity pipeline usage in v1.
- Export-management workflows (Phase 7).
- KPI definitions (Phase 7).
- Pilot user group (needed for UAT, not for coding).

---

## 10. Proposed repository layout and commands

Following the build prompt's layout (§3 resolution):

```text
gbo-ip/
  apps/{api,worker,web}/
  connectors/tally-windows/
  packages/{api-client,shared-types}/
  database/{migrations,seed}/
  infra/{docker,reverse-proxy,monitoring,backup}/
  docs/{specs,architecture,decisions,runbooks,testing}/
  tests/{integration,e2e}/
  scripts/
  .env.example  docker-compose.yml  README.md
```

Planned commands (not yet created or run):

```bash
docker compose up -d db redis          # local PostgreSQL 16 + Redis
uv run alembic upgrade head            # apply migrations (apps/api)
uv run pytest                          # backend unit + integration tests
npm --prefix apps/web test             # frontend tests
npx playwright test                    # end-to-end tests
```

---

## 11. Next step

Once GBO / the technical lead accepts the P0 corrections (§8), start Phase 1: repo scaffold, Docker Compose, Alembic baseline that turns the supplied SQL plus the P0 additions into migrations, dev-only auth mode, RBAC skeleton, request IDs and audit middleware. Then the CRM slice once D2–D5 are answered or their defaults accepted.
