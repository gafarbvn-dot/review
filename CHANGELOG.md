# Changelog

## Unreleased: phase 4a, inventory and dispatch

Rules that depend on open GBO decisions D8 and D9 are provisional defaults. See `docs/decisions/0007-inventory-dispatch-provisional-rules.md`.

### Added
- Migration `0006`:
  - Stock movements carry the variant, a direction and a unit; batches carry quality decisions; dispatches carry dispatch and cancellation details; reservations link to dispatch lines.
  - `logistics.dispatch_status_history` and `inventory.stock_adjustments` (never decided by the requester).
  - Ten inventory and dispatch permissions with draft grants, and `inventory.view` for `finance` (see `docs/role-permission-matrix.md`).
- Facilities, and batches that start "awaiting quality release". Only released, unexpired batches can be reserved or dispatched.
- An append-only stock ledger. On hand, reserved and available are worked out from it per facility, variant and batch; concurrent requests for the same stock are serialised.
- Receipts (with a required reference), transfers between facilities, and adjustments that someone other than the requester must approve.
- Dispatches: planning one reserves the stock; picking, packed and ready are optional steps; marking it dispatched issues the stock and moves the order to part-fulfilled or fulfilled. A dispatch can be cancelled before it leaves, which releases its stock. An order with a live dispatch cannot be cancelled or amended. Held orders and quarantined or expired batches cannot be dispatched.
- Part-fulfilled orders can be put on hold; releasing returns them to their earlier status.
- Web: Stock, Batches, Stock ledger, Adjustments and Facilities under Inventory; Ready to dispatch, Dispatches, plan-a-dispatch and dispatch detail under Dispatch & Logistics; a Fulfilment section on the order page.
- Dev seed: `DEV-WAREHOUSE`, `DEV-DISPATCH` and `DEV-PRODMGR`, two fictional facilities, three fictional batches (one awaiting release) and opening stock.

### Not yet (phase 4b)
- Shipments, tracking, the customer delivery-confirmation link, proof of delivery, claims and the WhatsApp adapter.

### Verified
- Backend: 143 tests, ruff and mypy clean; migration upgrade/downgrade and contract tests pass. The dev seed was run twice on a fresh database without duplicating stock.
- Web: lint, type check, 47 unit tests and production build pass.
- In the browser against the local stack: stock view with batch breakdown; plan a dispatch from the queue (only the released batch offered) → reserved → packed → dispatched; order shows part-fulfilled with 4 left; ledger shows the issue against the dispatch number; an adjustment request shows no approve button to its requester; no horizontal overflow at 375 px.

## Unreleased: phase 3, products and sales

All sales rules that depend on open GBO decisions D1, D6 and D7 are provisional defaults. See `docs/decisions/0006-sales-provisional-rules.md`.

### Added
- Migration `0005`:
  - Product class, description and GST rate; variant sales unit; price-list customer type.
  - Quotation revisions, terms and customer-answer fields; line numbers, units, list price, discount and tax amount on quotation and order lines.
  - `sales.quotation_revisions`, `sales.approval_requests` (one pending request per document, never decided by its requester) and a one-row `sales.approval_policy`.
  - Ten product and sales permissions with draft grants (see `docs/role-permission-matrix.md`).
- Product catalogue: products, categories and pack variants, with SKUs unique across both. Changing a GST rate affects new lines only.
- Price lists per currency, optionally per customer type. The customer's type beats a general list; then the latest start date wins.
- Quotations: draft, submit, approval, record as sent, record the customer's acceptance or refusal, revise (earlier revisions frozen), and convert to a sales order. Expired quotations are flagged and blocked.
- Sales orders: from an accepted quotation or entered directly; confirm, hold, release, cancel and amend, with a full status history. After confirmation only the delivery date, delivery address and internal notes can change without an amendment.
- Approvals: a discount above the free limit (default 0%), a price below list, or a line with no list price sends the document to a manager. Nobody can approve their own request. Lines carried unchanged from an approved quotation are not re-approved on the order. The threshold is configurable.
- Money is decimal throughout; line totals round half-up to 2 places; GST is indicative and the Tally invoice stays the tax document.
- Web: Quotations, Orders and Approvals under Sales & Orders; Catalogue and Price lists under Products & Pricing; quotations and orders on the customer 360 page with "New quotation" and "New order" shortcuts; print styles.
- Dev seed: `DEV-SALESMGR2` (second approver) and a fictional catalogue and price list.

### Verified
- Backend: 140 tests, ruff and mypy clean; migration upgrade/downgrade and contract tests pass.
- Web: lint, type check, 39 unit tests and production build pass.
- In the browser against the local stack: quotation with a discount → blocked self-approval → approval by a second manager → sent → accepted → converted → confirmed → hold → release; price list editing; variant editing; customer 360 sections; no horizontal overflow at 375 px.

## Unreleased: pre-pilot fixes

### Added
- Lead contact details can be corrected after capture ("Correct details" on the lead page; `PATCH /leads/{id}` accepts name, phone, email, business name and type, GSTIN, campaign and crop interest). Changing a match key re-runs duplicate matching: stale pending matches are dismissed with a recorded reason and new matches go to review. Not allowed once converted.
- Scope picker on the employees screen. Grants can be company-wide, own records only, or limited to a territory (shown as a path, e.g. "State › District"), facility or department. Existing grants and the revoke dialog name their scope. New endpoint `GET /admin/scope-targets`.

### Verified
- Every CI step except the Docker image build and image scan was run locally: backend lint, format, type check, 126 tests and `pip-audit` (no known vulnerabilities); web clean `npm ci`, lint, type check, 22 tests, production build and `npm audit` (0 vulnerabilities).
- Docker is not installed on the development Mac, so the images were rehearsed without it. The API image's production-only install migrated a fresh database to head, seeded it and served `/ready` and authorised requests. The worker install loads both Celery tasks. The web standalone server serves pages. `docker build` and the Trivy scan still need to run on a machine with Docker or in GitHub Actions.

## Unreleased: phase 2, CRM vertical slice

All CRM rules that depend on open GBO decisions D2–D5 are provisional defaults. See `docs/decisions/0005-crm-provisional-rules.md`.

### Added
- Migration `0004`:
  - Document number sequences.
  - Organisation, contact and lead fields with normalised match columns.
  - Lead source codes.
  - Activity timing and authorship.
  - `crm.lead_duplicate_matches`.
  - Nine CRM permissions with draft grants.
  - Organisation types widened to the SQL + API union.
- Customer accounts: create, search (name, code, phone, email, GSTIN, contact phone), edit with `If-Match`, owner, status. Contacts (one primary, language preference) and addresses (one default per type).
- Lead capture with duplicate flagging:
  - Exact matching on normalised phone, email, GSTIN and business name, against accounts, their contacts and open leads.
  - Concurrent captures are serialised per match key.
  - Never auto-merges.
  - Numbers `LD/<FY>/<000001>` per Indian financial year.
- Duplicate review (confirm or dismiss, with notes, audited). Confirming an open lead closes the new one as a duplicate; confirming an account links conversion to it.
- Assignment rules:
  - Assigned-records scope.
  - Claim unassigned leads.
  - Only lead-assigners give leads to others.
  - Owners must be able to work leads.
- Status flow with reasons for lost/junk.
- Activity timeline with follow-ups, and a follow-up queue (due today / next 7 days, mine / everyone).
- Lead conversion to a new account plus primary contact, or to an existing account. Re-checks for duplicate accounts first, reuses matching contacts and moves the timeline onto the account.
- Customer 360 (first version): account, contacts, addresses, leads and activity. Sections for later phases are listed as not yet available.
- Web: leads list with fast capture, lead detail (review, update, log activity, convert), follow-ups, customers list with direct create and duplicate override, and the customer 360 page.
- Contract tests for the 13 CRM operations taken from the spec; 10 proposed CRM endpoints documented in `docs/api/openapi-changes.md`.
- Docs: ADR 0005, CRM rows in the role-permission matrix.

### Changed
- Development seed adds `DEV-SALESMGR`. `DEV-SALES` is now limited to assigned records. An existing local database keeps the old company-wide grant for `DEV-SALES` because the seed only inserts; remove it or recreate the database.
- `.stack` layouts constrain their column, so wide tables scroll inside their box on phones instead of widening the page.

## Unreleased: phase 1, platform foundation

### Added
- Monorepo: uv workspace (`apps/api`, `apps/worker`) and Next.js web app (`apps/web`).
- Migrations: `0001` applies GBO's v1 SQL unchanged after a SHA-256 check. `0002` adds the P0 corrections from the spec review: identity-provider link on employees, `row_version` + trigger-maintained `updated_at` on 39 mutable tables, idempotency-key and outbox tables, scoped role grants (company, territory, facility), append-only audit log and stock ledger, audit `event_id` and `deny` action, 101 foreign-key indexes. `0003` seeds 12 draft roles and 16 permissions.
- Authentication: OIDC bearer tokens (JWKS, issuer, audience, MFA via `amr` for Super Admin and Finance) and a development header mode refused in staging and production. Unmapped, inactive and MFA-failed sign-ins are audited.
- Authorisation: permission checks with record scopes; admin and audit permissions only count company-wide.
- API: `/health`, `/ready` (database and migration head), `/me`, `/admin/audit-events`, and proposed admin endpoints for employees and role assignments (see `docs/api/openapi-changes.md`). Error envelope, request IDs, JSON logs, `Idempotency-Key` replay, `ETag`/`If-Match` concurrency.
- Worker: transactional outbox relay with retries and dead-lettering; idempotency-key purge.
- Web: app shell with permission-driven navigation, development sign-in, employees and roles page (create, grant, revoke with confirmation), audit log page, honest placeholders for unbuilt modules, dark mode and phone layout.
- Docker Compose for local development (ports on 127.0.0.1), Dockerfiles, CI with dependency audits and image scanning.
- Docs: spec review, four ADRs, draft role-permission matrix, proposed API additions.
