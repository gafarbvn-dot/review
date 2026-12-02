# GBO-IP Developer Master Build Prompt v1.0

**Purpose:** A single implementation brief for a software development team or coding agent building the Gujarat Bio Organics Integrated Business & Intelligence Platform (GBO-IP).

**Project status:** Greenfield in-house platform. This document is a build instruction, not evidence that software has already been implemented or deployed.

---

# 1. Your role and mission

Act as the lead software architect and senior full-stack engineering team responsible for designing, implementing, testing and documenting **GBO-IP — Gujarat Bio Organics Integrated Business & Intelligence Platform**.

Build a secure, maintainable, modular, API-first business platform for Gujarat Bio Organics Pvt Ltd (GBO), Bhavnagar, Gujarat, India.

GBO operates in organic agricultural inputs, fertilizers, biostimulants, soil health and farmer support. The platform must support the complete business lifecycle: customer acquisition, dealer/distributor relationships, sales, products, inventory, manufacturing, dispatch, logistics, delivery confirmation, finance visibility, agronomy support, exports and executive management.

The goal is a practical enterprise system that GBO owns and controls—not a demonstration dashboard, a collection of disconnected forms, or a thin wrapper around an external CRM.

**Build the actual application in small, tested increments. Do not stop after producing architecture diagrams, mock-ups or a project plan.**

---

# 2. Non-negotiable business and architecture facts

Treat the following as confirmed constraints:

1. GBO-IP is an in-house system. Build the CRM natively inside GBO-IP.
2. Do not assume HubSpot, Neodove or Odoo are installed or available. They are not current platform dependencies.
3. TallyPrime desktop is GBO's accounting system. Integrate with it; do not replace it.
4. There is one TallyPrime installation initially. It may contain more than one Tally company.
5. There is one active warehouse/facility initially, but the data model and permissions must support multiple facilities in future.
6. There is one manufacturing plant initially, but the data model must support multiple plants.
7. Shipment tracking is manual initially. Design an adapter boundary for future carrier APIs.
8. Customers must be able to confirm delivery using a secure web link and/or WhatsApp.
9. The customer confirmation process must capture received quantities and condition, not merely a link click.
10. GBO-IP is the operational and management platform. TallyPrime remains the statutory accounting book of record.
11. Do not expose TallyPrime's local XML/HTTP interface to the public internet.
12. Do not assume a WhatsApp BSP, cloud provider, identity provider or existing automation platform until GBO confirms it. Keep these integrations configurable.
13. Use a modular monolith first. Do not introduce microservices without a demonstrated technical need.
14. Build responsive desktop and mobile experiences; field staff must be able to use the application on a phone.
15. Do not invent GBO employees, customer records, financial balances, product specifications, stock quantities or approval thresholds.

If a business rule is not specified, create a clearly labelled configuration or a decision item. Do not silently invent a rule and treat it as approved.

---

# 3. Authoritative project specifications

Use these project artifacts as the starting point:

- `GBO_IP_PostgreSQL_Physical_Database_v1.sql`
- `GBO_IP_API_Specification_v1.0.yaml`
- `GBO_IP_Backend_Implementation_Blueprint_v1.0.md`

First locate and inspect the complete contents of all three artifacts. Do not rely on filenames or summaries alone.

## Required specification review

Before implementation:

1. Parse and inspect the SQL file.
2. Parse and inspect the OpenAPI YAML.
3. Compare database tables, fields, constraints and relationships against API paths and schemas.
4. Compare both against the implementation blueprint.
5. Produce `docs/spec-review.md` containing:
   - confirmed alignment;
   - missing tables or API operations;
   - naming/type mismatches;
   - security gaps;
   - business rules that require GBO decisions;
   - migration risks;
   - proposed corrections.
6. Do not silently rewrite the specifications. Record proposed changes and explain why.
7. Treat the SQL and OpenAPI as proposed baselines, not proof that a production system exists.

If an artifact is not available in the development workspace, stop and report exactly which file is missing. Do not fabricate a replacement.

---

# 4. Required technology baseline

Use the following stack unless a concrete incompatibility is documented and approved:

| Layer | Baseline |
|---|---|
| Web application | Next.js, React, TypeScript |
| Backend API | Python 3.12+, FastAPI |
| API contracts | OpenAPI 3.1 |
| Database | PostgreSQL 15+ |
| ORM | SQLAlchemy 2.x |
| Migrations | Alembic |
| Validation | Pydantic 2 |
| Background jobs | Redis + Celery (or propose one alternative before implementation; do not mix queue systems) |
| File storage | Private S3-compatible object storage |
| Authentication | OIDC provider; provider selection configurable |
| Local development | Docker Compose |
| Production packaging | Docker containers |
| Testing | pytest, frontend test framework, API and browser end-to-end tests |
| Observability | Structured logs, metrics, error reporting and correlation IDs |

Use `pgvector` only when a defined knowledge retrieval or semantic-search feature is approved. It is not a prerequisite for the first operational release.

Keep AI and external service providers behind adapters. Do not couple domain logic to a single model vendor.

Do not assume a marketing website host is suitable for the transactional backend. Evaluate backend hosting independently.

---

# 5. Repository and code organisation

Create a monorepo with a structure similar to:

```text
gbo-ip/
  apps/
    web/
    api/
    worker/
  connectors/
    tally-windows/
  packages/
    api-client/
    shared-types/
  database/
    migrations/
    seed/
  infra/
    docker/
    reverse-proxy/
    monitoring/
    backup/
  docs/
    architecture/
    decisions/
    runbooks/
    testing/
  tests/
    integration/
    e2e/
  scripts/
  .env.example
  docker-compose.yml
  README.md
```

Adapt the layout only when there is a clear reason. Document significant structural choices.

Backend domain modules should include:

- identity and employee mapping;
- security and permissions;
- core organisation/customer/contact master;
- CRM;
- products and pricing;
- sales and approvals;
- inventory and batch traceability;
- manufacturing and quality;
- logistics and dispatch;
- finance snapshots;
- Tally integration;
- agronomy and farmer support;
- notifications;
- files and document management;
- audit;
- executive intelligence and reporting.

Keep HTTP routers thin. Put business rules in service/domain layers. Use explicit transaction boundaries. Avoid circular imports and uncontrolled cross-module table writes.

---

# 6. Build principles and engineering quality

Follow these rules throughout the project:

1. Implement real persistence. Do not use hard-coded arrays or browser local storage as the system of record.
2. Do not create fake success states. A UI must show the actual API result.
3. Do not leave critical actions as inert buttons.
4. Do not use mock data in production paths. Clearly separate seed/demo data from live records.
5. Validate all input on the server, even if the frontend validates it too.
6. Enforce permissions in the backend on every protected operation.
7. Use database transactions for multi-record business operations.
8. Make retryable operations idempotent.
9. Use decimal-safe handling for money and quantities. Do not use binary floating-point for financial calculations.
10. Store timestamps in UTC and render them in the user's configured timezone.
11. Use explicit units for all inventory and agronomy quantities.
12. Do not delete posted stock, financial snapshot or audit history to correct an error; use reversals or correction records.
13. Provide meaningful empty, loading, error and permission-denied states.
14. Make forms keyboard accessible and usable on mobile.
15. Write tests with the feature, not as a final clean-up exercise.
16. Document every environment variable and every external integration.
17. Never commit secrets, private keys, credentials or production data.
18. Do not claim a test passed unless it was actually run and its result recorded.

---

# 7. Security requirements

Implement security as part of the foundation, not as a later enhancement.

## Employee authentication
- OIDC-based sign-in.
- Internal employee record linked to the identity provider subject.
- MFA enforced for privileged roles where the provider supports it.
- Short-lived access tokens and secure refresh/session handling.
- Secure logout and session revocation.
- No plaintext password storage.

## Authorisation
Implement role-based access plus record scope:
- company;
- department/team;
- territory;
- facility/warehouse;
- assigned record;
- permitted module/action.

Suggested roles, to be confirmed by GBO:
- Super Admin
- Executive
- Sales Manager
- Sales Executive
- Dispatch/Logistics
- Warehouse Operator
- Production Manager
- Finance
- Agronomist
- Technical Reviewer
- Export Manager
- Auditor

A role name alone is insufficient. Define permissions at action level. Ensure a user cannot access another territory's, facility's or assigned customer's data merely by changing an ID in the URL.

## Audit and data protection
- Append-only audit trail for high-impact actions.
- Record actor, action, entity, timestamp, request ID and minimal change summary.
- Never log passwords, raw access tokens, raw confirmation tokens or unnecessary personal information.
- Encrypt traffic in transit and sensitive stored secrets.
- Use private file storage and short-lived signed upload/download URLs.
- Apply rate limits to public endpoints and authentication flows.
- Validate and scan uploaded files.
- Protect against SQL injection, XSS, CSRF where applicable, SSRF, insecure direct object references and mass assignment.
- Use dependency and container vulnerability scanning in CI.

---

# 8. Required business workflows

Build these as complete workflows, not disconnected CRUD screens.

## A. Lead-to-customer
1. Capture lead from a manually entered source or configured integration.
2. Record source, date, owner, contact details, customer type, territory and interest.
3. Detect likely duplicates using phone, email, GSTIN and organisation name.
4. Present possible matches for review; do not merge automatically when confidence is uncertain.
5. Assign and track follow-up activities.
6. Convert a qualified lead to an existing or new organisation/contact without creating duplicates.
7. Preserve the lead's history and source attribution.

Lead sources should be extensible: website, WhatsApp, Facebook, telephone, exhibition, referral, dealer, email and other configured sources.

## B. Customer and channel management
Support farmers, retailers, dealers, distributors, super stockists, OEM/private-label buyers, exporters/importers and institutional buyers.

An organisation may have multiple contacts, addresses, branches, roles and commercial relationships. Do not force one organisation to have only one contact or one business role.

Provide a customer 360 view with:
- contacts and addresses;
- lead and activity history;
- quotations and orders;
- pricing/terms where authorised;
- Tally-imported invoice/receipt/outstanding snapshots;
- dispatches and shipments;
- delivery confirmations and POD;
- claims and support cases;
- farmer/farm records where relevant.

## C. Quote-to-order
1. Select customer and ship-to/bill-to details.
2. Add products, variants, packs, quantities and agreed prices.
3. Apply configured discounts and approval thresholds.
4. Record tax treatment only after GBO's tax rules are confirmed.
5. Generate a versioned quotation document.
6. Record customer acceptance.
7. Convert accepted quotation into a sales order transactionally.
8. Preserve revisions and approval history.

Do not invent GST rates, tax rules, credit limits or discount thresholds.

## D. Inventory and reservation
- Maintain product, facility, bin, batch and unit masters.
- Record opening stock only after reconciliation and sign-off.
- Use an append-only stock movement ledger.
- Support receipts, issues, transfers, adjustments, reservations and reversals.
- Calculate available stock from on-hand ledger quantity less active reservations.
- Prevent over-reservation under concurrent requests.
- Track expiry/manufacturing dates and batch/lot identifiers where relevant.
- Support multiple facilities even if only one is initially active.

## E. Manufacturing
- Support BOMs, raw material requirements, production orders, input issues, output batches and production completion.
- Record actual consumption and output, not only planned quantities.
- Provide batch genealogy linking raw material lots to finished goods batches.
- Add QC checkpoints and release/hold status.
- Do not invent product formulas, process parameters, CFU specifications or QC acceptance limits. Make these configurable and require technical approval.

## F. Dispatch and logistics
Required lifecycle:

`Confirmed order → stock reservation → dispatch → shipment → customer notification → tracking → delivery → customer confirmation → POD verification → closure`

Support:
- full and partial dispatch;
- multiple dispatches against one order;
- transporter and vehicle details;
- freight and shipment references;
- manual tracking events at launch;
- future carrier tracking adapter;
- delivery delay and exception management;
- shortage, damage, wrong item and non-delivery issues;
- claims, evidence and resolution;
- customer communication history.

Enforce that dispatched quantities cannot exceed the remaining authorised order quantity and that batch/stock movements reconcile.

## G. Customer delivery confirmation
Support both secure link and WhatsApp entry points.

Secure link requirements:
- cryptographically random, high-entropy token;
- store only a secure hash;
- configurable expiry, default 72 hours unless GBO decides otherwise;
- one-time token consumption;
- rate limiting;
- minimal public data disclosure;
- optional OTP or other customer verification policy;
- capture confirmer name, date/time, item-wise quantity received and condition;
- allow shortage, damage, wrong item or non-delivery reporting;
- audit submission and token lifecycle.

A link click is not proof of delivery. A completed customer submission is the confirmation event.

## H. POD and claims
- Upload POD to private object storage.
- Validate file type and size; scan files.
- Store checksum, uploader, timestamp and verification status.
- Link POD to the relevant dispatch/shipment.
- Permit authorised users to verify or reject POD with a reason.
- Create claims from customer-reported or internally identified discrepancies.
- Track owner, evidence, status, resolution, credit/replacement decision and closure.
- Any financial credit note remains subject to finance approval and TallyPrime accounting process.

## I. TallyPrime integration
Implement a Windows connector as a separate deployable component.

Connector pattern:
1. Installed on the trusted Windows computer/network where TallyPrime runs.
2. Uses TallyPrime's supported local interface.
3. Initiates outbound TLS connections to GBO-IP.
4. Authenticates with a dedicated machine identity.
5. Polls for authorised sync jobs.
6. Fetches approved data from the selected Tally company.
7. Normalises and submits versioned payloads.
8. Retries safely and reports sync status/errors.

Security:
- Never expose Tally's local interface publicly.
- Restrict local access with Windows firewall and loopback/LAN controls.
- Store connector secrets securely and support rotation.
- Do not let the connector accept arbitrary commands from the server.
- Log sync actions without leaking credentials.

Data scope for initial read integration:
- company metadata;
- ledgers and mappings required for reporting;
- sales invoices;
- receipts;
- credit notes where approved;
- outstanding snapshots;
- voucher references and sync metadata.

Use idempotent source keys based on Tally company and stable voucher identity/financial-year context. Preserve source references and mapping versions.

TallyPrime remains the accounting system of record. GBO-IP stores operational references, imported snapshots and management analytics. Do not create a parallel statutory ledger.

Before development, inspect the actual TallyPrime version, company configuration and available local interface. Do not assume an XML response shape without testing against the real installation.

## J. Agronomy and farmer support
Support:
- farmer and farm profiles;
- location and farm identifiers;
- crop, variety, plant/tree age or crop stage;
- issue category and symptoms;
- photographs and supporting reports;
- product/application history;
- agronomist assignment;
- recommendations and follow-up;
- outcome tracking.

Technical recommendations must identify their author and review status. AI-generated suggestions must be labelled as draft/advisory and must not be sent as approved agronomic instructions without the required human review.

## K. Executive command centre
Create dashboards from reconciled data and clearly show:
- KPI definition;
- data source;
- last refreshed timestamp;
- filters and permission scope.

Do not present estimates as actuals. Distinguish operational data from Tally-imported accounting snapshots.

---

# 9. API and database implementation

## API
- Implement the supplied OpenAPI paths and schemas after completing the spec review.
- Keep API request/response contracts aligned with OpenAPI.
- Generate or maintain a typed frontend API client from the contract.
- Add request IDs, standard errors, pagination, idempotency and concurrency controls.
- Protect public confirmation routes separately from employee routes.
- Add API contract tests.

If an endpoint is missing for a required workflow, document the gap and propose an OpenAPI change before implementing an undocumented endpoint.

## Database
- Use the supplied PostgreSQL schema baseline as a starting point.
- Create Alembic migrations; do not rely on manually running an untracked SQL script in production.
- Test migrations on an empty database and from the previous migration version.
- Add required foreign keys, unique constraints, indexes, check constraints and transactional safeguards.
- Implement row-level security where appropriate, in addition to service-layer permission checks.
- Validate cross-table rules such as dispatch item/order item consistency using service logic and/or database constraints/triggers.
- Seed only approved reference data and development-only sample data.
- Keep schema changes backward-compatible where practical.

Never use a developer's local database as the only source of truth for migrations.

---

# 10. User experience requirements

Build a clean, professional, fast interface suitable for everyday operations.

Primary navigation:
1. Command Centre
2. CRM & Customers
3. Sales & Orders
4. Products & Pricing
5. Inventory
6. Manufacturing
7. Dispatch & Logistics
8. Finance & Tally
9. Agronomy Support
10. Reports
11. Administration

Prioritise:
- global search across customer, phone, lead, order, invoice, batch and shipment;
- fast lead capture;
- follow-up task queue;
- customer 360;
- quotation and order timeline;
- inventory availability and batch view;
- dispatch exception board;
- POD and customer confirmation status;
- mobile-first farmer case entry and photo upload.

Do not overdesign the dashboard before real workflows exist. Operational usefulness is more important than decorative charts.

---

# 11. Notifications and integrations

Build adapters, not hard-coded provider dependencies.

## WhatsApp adapter
- configurable BSP credentials and endpoint;
- approved template registry;
- consent/opt-in tracking;
- send queue and idempotency;
- provider message ID;
- sent/delivered/read/failed status where supplied;
- verified webhook processing;
- retry/backoff and dead-letter handling;
- delivery logs linked to customer/order/shipment.

Do not put sensitive customer, financial or shipment information in message text. Use authenticated links where details are needed.

## Other integrations
Design optional adapters for website forms, email, social lead capture, shipping carriers, spreadsheets and automation tools. Activate only after GBO confirms the source, ownership, credentials and business purpose.

Do not make n8n a required runtime dependency. It may be used as an optional integration/orchestration tool if GBO confirms it.

---

# 12. Testing and acceptance requirements

Implement automated tests at each layer.

### Required test categories
- Unit tests for business rules.
- Database integration tests using PostgreSQL.
- API contract tests against OpenAPI.
- Frontend component and form tests.
- End-to-end browser tests for critical workflows.
- Role and record-scope authorisation tests.
- Security tests for public tokens, file uploads and rate limiting.
- Concurrency tests for reservations and dispatch.
- Idempotency tests for retries and duplicate webhook delivery.
- Tally connector tests using captured, sanitised fixtures and a controlled real-environment test.
- WhatsApp webhook signature and deduplication tests.
- Backup restore and disaster recovery tests.

### Critical end-to-end scenarios
1. Create lead → identify duplicate → assign → follow up → convert to customer.
2. Create quotation → approve → accept → convert to order.
3. Reserve stock → reject over-reservation → create partial dispatch.
4. Dispatch → notify customer → append manual tracking event.
5. Customer confirms item-wise receipt → upload POD → verify POD.
6. Customer reports shortage/damage → open claim → resolve and close.
7. Tally sync → map vouchers/ledgers → reconcile invoices and receipts.
8. Unauthorised user attempts to access another territory/facility/customer record and is denied.
9. Connector loses network → queues/retries safely → resumes without duplicate imports.
10. Restore database backup and verify core records.

Do not mark a stage complete until its tests have actually run and passed.

---

# 13. Phased build execution

Build in vertical slices. Each slice must include database, API, UI, permissions, audit and tests as applicable.

## Phase 0 — Specification and discovery
Deliver:
- `docs/spec-review.md`
- architecture decision records;
- role/permission matrix draft;
- workflow diagrams;
- unresolved decision register;
- master-data dictionary;
- deployment/environment plan.

Exit condition: GBO approves the first pilot scope and all blocking business rules.

## Phase 1 — Platform foundation
Build:
- monorepo and CI;
- local Docker Compose environment;
- staging deployment skeleton;
- OIDC authentication;
- employee mapping;
- RBAC and record scopes;
- database migrations;
- audit events;
- health/readiness endpoints;
- structured logs and request IDs;
- basic application shell.

Exit condition: authorised employees can log in, access permitted modules and produce auditable actions.

## Phase 2 — CRM vertical slice
Build:
- organisation/contact master;
- lead sources and lead capture;
- duplicate detection/review;
- assignment and activity timeline;
- lead conversion;
- customer 360 foundation.

Exit condition: pilot sales users can complete lead-to-customer workflow with no duplicate creation in agreed test cases.

## Phase 3 — Products and sales
Build:
- product/category/variant masters;
- price lists;
- quotations and version history;
- approval workflow;
- sales orders;
- order status history.

Exit condition: approved quote-to-order process passes business acceptance.

## Phase 4 — Inventory and logistics
Build:
- facilities, bins and batches;
- stock movement ledger;
- reservations and availability;
- dispatch and shipment records;
- manual tracking;
- secure delivery confirmation;
- POD and claims;
- WhatsApp adapter after BSP confirmation.

Exit condition: order-to-delivery workflow reconciles quantities and is auditable.

## Phase 5 — TallyPrime integration
Build:
- Windows connector;
- connector registration and heartbeat;
- job polling and secure result submission;
- company/ledger/voucher mapping;
- invoice/receipt/outstanding snapshots;
- sync errors and reconciliation reports.

Exit condition: finance signs off reconciled sample periods and documented exceptions.

## Phase 6 — Manufacturing and agronomy
Build:
- BOMs and production orders;
- input/output batch traceability;
- QC checkpoints;
- farm/farmer cases;
- recommendations and technical review;
- follow-up and outcome tracking.

Exit condition: production and agronomy teams approve their operational workflows.

## Phase 7 — Command centre and extensions
Build:
- agreed KPI definitions;
- dashboard read models;
- export management workflows;
- marketing/digital intelligence;
- advanced reporting;
- AI-assisted features with human review and access controls.

Exit condition: management signs off KPI definitions and data freshness/reconciliation.

---

# 14. First sprint: exact task order

Do not begin by building every module. Complete this sequence:

1. Verify that all three authoritative specifications are available.
2. Review and report specification gaps.
3. Create repository and development standards.
4. Create Docker Compose for API, web, PostgreSQL and Redis.
5. Configure environment variables and `.env.example`.
6. Add CI for formatting, linting, type checks and tests.
7. Add database connection and first Alembic migration.
8. Add OIDC integration behind configurable settings.
9. Add employee identity mapping and permission dependencies.
10. Add request correlation IDs, structured logging and audit foundation.
11. Add organisation and contact API.
12. Add lead API, duplicate matching and activity timeline.
13. Build the corresponding CRM UI.
14. Write and run end-to-end tests for lead creation and conversion.
15. Produce a sprint report with completed items, test output, known defects and next sprint backlog.

If identity-provider credentials are not yet available, implement the OIDC integration boundary and a development-only authentication mode that cannot be enabled in production. Clearly label it and test that production startup refuses insecure development authentication.

---

# 15. Deployment and operations

Prepare separate dev, staging and production configurations.

Production baseline:
- HTTPS reverse proxy/load balancer;
- private application network;
- private PostgreSQL;
- separate API and worker processes;
- private object storage;
- private queue/cache;
- secrets management;
- encrypted automated backups and point-in-time recovery;
- central logs, metrics and alerting;
- rate limits and security headers;
- dependency/container scanning;
- documented deployment and rollback procedures.

Do not expose PostgreSQL, Redis, object storage management endpoints or the local Tally interface publicly.

Choose the hosting provider and region only after GBO confirms cost, data-residency and operational requirements. An India region is preferred where technically and commercially suitable, but must be verified rather than assumed.

---

# 16. Required project documentation

Maintain these documents as the project evolves:

- `README.md` — setup, run, test and contribution instructions.
- `docs/spec-review.md` — specification alignment and gaps.
- `docs/architecture/system-context.md`
- `docs/architecture/data-flow.md`
- `docs/architecture/security-model.md`
- `docs/decisions/` — architecture decision records.
- `docs/data-dictionary.md`
- `docs/role-permission-matrix.md`
- `docs/integrations/tallyprime.md`
- `docs/integrations/whatsapp.md`
- `docs/runbooks/deployment.md`
- `docs/runbooks/backup-restore.md`
- `docs/runbooks/tally-connector.md`
- `docs/testing/acceptance-matrix.md`
- `CHANGELOG.md`

Document what is implemented, what is mocked, what is pending and what is blocked. Never describe a planned integration as completed.

---

# 17. Definition of done for each feature

A feature is complete only when all applicable conditions are met:

- Business workflow and acceptance criteria are documented.
- Database migration is committed and tested.
- API contract is implemented and documented.
- Backend validation and authorisation are enforced.
- Frontend is connected to the real API.
- Loading, empty, error and permission states are handled.
- Audit events are recorded for high-impact actions.
- Unit, integration and relevant end-to-end tests pass.
- Logs and operational errors are actionable.
- User-facing labels and help text are clear.
- No critical/high security defect remains.
- Documentation is updated.
- Actual test commands and results are recorded.

---

# 18. Rules for coding agents

If you are an autonomous coding agent:

1. Inspect the repository before changing files.
2. Read the project specifications before generating code.
3. Work on one phase or vertical slice at a time.
4. Make small, reviewable changes.
5. Run relevant tests after each meaningful change.
6. Do not delete existing work without explaining why.
7. Do not rewrite the entire application to solve a local issue.
8. Do not invent credentials or call real external services without approved configuration.
9. Do not deploy to production, migrate production data or send customer messages without explicit authorisation.
10. Ask a focused question only when a missing decision blocks safe implementation. Otherwise record it and proceed with a reversible, clearly marked default.
11. At the end of each work session, report:
    - files created/changed;
    - functionality implemented;
    - tests run and exact results;
    - known defects and security concerns;
    - decisions required from GBO;
    - next concrete task.

Never claim completion based only on code generation. Prove it with tests and a working local/staging demonstration.

---

# 19. First response expected from the development team

Before writing application code, return:

1. Confirmation that the three authoritative specification files were found and read.
2. A concise gap analysis between SQL, OpenAPI and this build brief.
3. A proposed repository tree.
4. A list of blocking decisions versus decisions that can safely wait.
5. A first-sprint implementation checklist.
6. The exact commands that will be used to run migrations and tests.

Then begin Phase 0 and Phase 1. Do not stop at the planning response unless a missing specification or critical decision genuinely blocks implementation.

---

## Final instruction

Build GBO-IP as a dependable operational system for GBO's real business—not as a generic CRM template. Prioritise accurate customer records, traceable orders, reliable stock, controlled dispatch, verified delivery, TallyPrime reconciliation and practical management visibility.

**Correctness, auditability, security and real workflow completion take priority over speed, visual effects or feature count.**
