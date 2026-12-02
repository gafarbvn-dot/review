# GBO-IP Backend Implementation Blueprint v1.0

**Project:** Gujarat Bio Organics Integrated Business & Intelligence Platform (GBO-IP)  
**Status:** Proposed implementation baseline  
**Date:** 2 December 2026  
**Companion specifications:** `GBO_IP_PostgreSQL_Physical_Database_v1.sql` and `GBO_IP_API_Specification_v1.0.yaml`

---

## 1. Executive implementation decision

Build GBO-IP as a modular, API-first business platform with a single PostgreSQL database initially, a responsive web/PWA client, and a separately installed Windows connector for TallyPrime.

**Recommended baseline**
- Frontend: Next.js + TypeScript.
- Backend: Python 3.12+ with FastAPI.
- Database: PostgreSQL 16+ (PostgreSQL 15+ is acceptable if hosting constraints require it).
- Database access/migrations: SQLAlchemy 2 + Alembic.
- Background jobs: Redis + Celery or Dramatiq; choose one and standardise.
- File storage: private S3-compatible object storage.
- Authentication: OIDC provider; enforce MFA for privileged roles.
- Deployment: Docker containers on a managed Linux host or cloud VM, with managed PostgreSQL where practical.
- Tally integration: signed, outbound-only Windows service/agent installed on the TallyPrime computer.
- Notifications: WhatsApp Business API through the currently selected BSP, behind a provider adapter. Confirm the BSP before implementation.
- AI: provider-neutral service boundary; AI output is advisory and must follow approval policy.

Do not start with microservices. Use a **modular monolith** with clearly separated domain modules. This reduces deployment and operational complexity while allowing later extraction of services if scale justifies it.

## 2. System context and architecture

```mermaid
flowchart TB
    U[Employees / Managers / Field Team] --> WEB[Next.js Web App / PWA]
    C[Customer Secure Link] --> API[FastAPI Backend]
    WEB --> API
    API --> DB[(PostgreSQL)]
    API --> OBJ[Private Object Storage]
    API --> Q[Background Job Queue]
    Q --> W[Worker Processes]
    W --> WA[WhatsApp BSP Adapter]
    W --> AI[AI Provider Adapter]
    W --> DB
    T[TallyPrime Desktop] <--> AGENT[Local Windows Connector]
    AGENT -->|Outbound TLS polling / job result| API
    API --> BI[Dashboard Read Models]
    BI --> WEB
```

### Trust boundaries
1. Employee browser/mobile clients authenticate through OIDC and call the API.
2. Public delivery-confirmation pages use narrowly scoped, expiring tokens and expose only shipment information required for confirmation.
3. The Tally connector authenticates separately from employees and initiates outbound TLS connections. Do not open the Tally listener to the internet.
4. Workers hold provider credentials; browser clients never receive WhatsApp, AI, database or storage secrets.
5. PostgreSQL is private to backend services and is never exposed directly to browsers or external partners.

## 3. Backend repository structure

Use a single repository initially.

```text
gbo-ip/
  apps/
    api/
      app/
        main.py
        config.py
        dependencies/
        middleware/
        modules/
          identity/
          core/
          crm/
          products/
          sales/
          inventory/
          manufacturing/
          logistics/
          finance/
          tally/
          agronomy/
          intelligence/
          files/
          notifications/
          audit/
        shared/
          database/
          events/
          errors/
          pagination/
          security/
          observability/
      tests/
    worker/
      app/
        tasks/
        consumers/
      tests/
    web/
      src/
        app/
        components/
        features/
        lib/
    tally-connector/
      src/
        service/
        tally_client/
        api_client/
        job_runner/
      tests/
  database/
    migrations/
    seed/
    reference_data/
  deploy/
    docker/
    reverse-proxy/
    monitoring/
    backup/
  docs/
    architecture/
    api/
    runbooks/
  scripts/
  .env.example
  docker-compose.yml
  README.md
```

### Module ownership
Each backend module owns its business rules, schemas, services and API routers. Cross-module operations call application services or publish domain events; avoid modules writing directly into another module's tables without an explicit shared transaction boundary.

## 4. Domain module build order

| Build wave | Modules | Main outcome |
|---|---|---|
| Foundation | Identity, security, core, audit, files, notifications framework | Secure usable platform shell |
| 1 | CRM, customer/organisation, contacts, activities | Lead capture and customer relationship management |
| 2 | Products, pricing, quotations, sales orders | Quote-to-order workflow |
| 3 | Facilities, batches, stock ledger, reservations | Stock visibility and allocation |
| 4 | Dispatch, shipment, tracking, confirmation, POD, claims | Order-to-delivery control |
| 5 | Tally connector, finance snapshots, reconciliation | Management finance visibility |
| 6 | Manufacturing, BOM, production orders, QC | Production planning and batch traceability |
| 7 | Agronomy, farms, farmer cases, recommendations | Farmer support operations |
| 8 | Executive intelligence, AI insights, advanced reporting | Command-centre maturity |

**Important:** Although manufacturing is scheduled after the first operational release, create the facility and product/batch foundations early. The schema must support multiple warehouses and plants even if GBO activates only one of each at launch.

## 5. Core engineering standards

### API conventions
- Base path: `/api/v1`.
- JSON over HTTPS; UTF-8.
- UUID primary identifiers.
- UTC ISO-8601 timestamps.
- Money represented as decimal strings plus ISO currency code.
- Quantities represented as decimal strings plus explicit unit.
- Pagination defaults to 25; maximum 100.
- Standard error envelope includes `code`, `message`, `request_id` and optional details.
- Use `Idempotency-Key` for retryable create/command requests.
- Use ETag/version checks for concurrent edits.
- Breaking API changes require a new version.

### Transaction rules
The following operations must be atomic:
- Lead conversion and organisation/contact creation or linking.
- Quotation conversion to sales order.
- Stock reservation and reservation ledger updates.
- Dispatch creation, stock issue movements and fulfilment totals.
- Production completion, output batch creation and material/output movements.
- Delivery confirmation submission and token consumption.

Use a transactional outbox for messages/events that must be sent after a database commit. Never send a WhatsApp message inside a long-running database transaction.

### Stock ledger
- Stock movements are append-only.
- Corrections use reversal or adjustment movements; never edit posted history.
- Availability is calculated from ledger movements less active reservations.
- Lock the relevant stock/batch rows or use serialisable/appropriately isolated transactions to prevent over-reservation.
- Define unit conversions centrally and reject incompatible units.
- Require batch selection where product traceability rules demand it.

### Audit
Audit at minimum:
- Login/security events and privileged role changes.
- Customer master changes and duplicate merges.
- Price, discount, credit and approval changes.
- Quotation/order confirmation and amendments.
- Reservations, stock movements, production completion and dispatch.
- Shipment updates, delivery confirmations, POD verification and claims.
- Tally mappings, sync runs and reconciliation overrides.
- Agronomy recommendations and their approvals.

Audit rows are append-only and include actor/service identity, action, entity, timestamp, request ID and a minimal before/after change summary. Do not put passwords, access tokens, raw confirmation tokens or unnecessary personal data in logs.

## 6. Authentication and authorisation

### Employee access
- Use an OIDC identity provider; do not build password storage unless there is a compelling requirement.
- Require MFA for system administrators, finance approvers and users with sensitive export/price permissions.
- Map identity-provider subject to an internal employee record.
- Enforce role-based access and record scope in the backend on every request.
- Frontend hiding is not authorisation.

### Suggested initial roles
| Role | Typical access |
|---|---|
| Super Admin | System configuration and user/role administration |
| Executive | Cross-functional dashboards and approved business records |
| Sales Manager | Sales team, customer accounts, pricing/discount approvals |
| Sales Executive | Assigned leads, customers, quotations and orders |
| Dispatch/Logistics | Dispatches, shipments, tracking, POD and claims |
| Warehouse | Stock, batches, reservations and authorised movements |
| Production Manager | Production plans, BOMs, output batches and QC |
| Finance | Tally sync, receivables snapshots, reconciliation and finance reports |
| Agronomist | Assigned farmer cases, farms and recommendations |
| Technical Reviewer | Review and approve technical recommendations |
| Auditor | Read-only audit and permitted business records |

Use scoped permissions such as territory, facility, team and assigned-record ownership. A user may have more than one role.

## 7. TallyPrime desktop integration

### Deployment pattern
Install a Windows connector on the same trusted network/computer as TallyPrime. The connector:
1. Authenticates to GBO-IP using a dedicated machine credential or certificate.
2. Polls GBO-IP over outbound TLS for authorised jobs.
3. Uses TallyPrime's supported local interface to request the required company, ledger, voucher and outstanding data.
4. Normalises the response into a versioned connector payload.
5. Sends results to GBO-IP over outbound TLS.
6. Stores a local operational log and retries safely after temporary failures.

### Controls
- Never expose the local TallyPrime XML/HTTP port to the public internet.
- Restrict the connector to approved Tally companies and data scopes.
- Encrypt connector configuration and rotate credentials.
- Use a unique external identity for each connector installation.
- Keep raw sync payloads only as long as required for troubleshooting/audit policy.
- Use stable Tally company, voucher and ledger identifiers where available; retain source identifiers and mapping versions.
- Import invoices, receipts, credit notes, ledgers and outstanding snapshots idempotently.
- Report missing mappings and rejected vouchers; do not silently discard them.
- Finance users reconcile totals for a date range before relying on dashboard numbers.

### Accounting boundary
TallyPrime remains the accounting book of record. GBO-IP must not silently create a parallel statutory ledger. GBO-IP can hold operational order/invoice references, imported invoice/receipt snapshots, mappings and analytics. Any future write-back to Tally requires a separate approved design and audit controls.

## 8. Dispatch, delivery confirmation and POD

### Dispatch lifecycle
`Order confirmed → stock reserved → dispatch created → shipment registered → customer notified → tracking updates → delivered → customer confirmation → POD verified → closed`

Exceptions:
- Partial dispatch.
- Shipment delay or transporter issue.
- Shortage, damage or wrong goods.
- Customer not reachable.
- Delivered but confirmation pending.
- POD missing or rejected.
- Claim open and awaiting resolution.

### Secure confirmation link
- Generate at least 256 bits of cryptographically secure random token material.
- Store only a strong hash of the token.
- Use a short configurable expiry (default 72 hours) and single-use consumption.
- Rate-limit token lookup and submission.
- Public response contains only dispatch reference, date, transporter and item descriptions/quantities needed for confirmation.
- Allow customer to report partial receipt, damage or non-delivery.
- Record confirmer name, optional OTP/verified channel, timestamp, per-item quantity and condition.
- Revoke outstanding tokens when a replacement is issued or the shipment is cancelled.
- Do not treat a link click as proof of delivery; only a submitted confirmation is evidence.

### WhatsApp
Use approved templates and consent/opt-in rules required by the chosen BSP and applicable law. Record message template, recipient, provider message ID, queue status, delivery status and failure reason. Retry transient failures with backoff; do not create duplicate customer messages on worker retries.

### POD file handling
Upload to private object storage through short-lived signed URLs. Validate file size and MIME type, scan for malware, store a checksum, record uploader and timestamp, and require verification before marking POD complete.

## 9. Background jobs and event processing

Use one queue technology consistently. Initial job families:
- WhatsApp notification dispatch and delivery-status webhook processing.
- Tally sync scheduling, connector job polling and import/reconciliation.
- File scanning and image/document processing.
- Dashboard aggregate refresh.
- Scheduled follow-up reminders and overdue task detection.
- Data export/report generation.
- AI-assisted summarisation or insight generation, subject to access and review policy.

All jobs must be retry-safe, observable and idempotent. Dead-letter repeated failures for human review. Webhooks must be authenticated, signature-verified where supported, and deduplicated by provider event ID.

## 10. Frontend application structure

Build one responsive web application/PWA with role-aware navigation.

Suggested primary navigation:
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

Initial UX priorities:
- Global search for customer, phone, lead, order, invoice, batch and shipment.
- Fast lead entry and follow-up queue.
- Customer 360 view: contacts, activity, quotations, orders, payments snapshot, shipments and support cases.
- Order timeline with fulfilment and payment visibility.
- Dispatch board with exception alerts and proof-of-delivery status.
- Farmer case intake designed for mobile photo uploads and field use.
- Dashboard cards must show source and last-updated time for imported finance data.

Use accessible forms, clear validation, autosave only where safe, and confirmation dialogs for irreversible/high-impact commands.

## 11. Infrastructure and environments

### Environments
- Local development: Docker Compose.
- Staging: production-like, isolated data and credentials.
- Production: isolated network, managed database or hardened PostgreSQL host.

Never copy live customer, farmer or employee personal data into development/staging unless it is masked and approved.

### Production topology
- HTTPS reverse proxy / load balancer.
- At least two API instances when availability requirements justify it.
- Worker process separate from API web processes.
- Private PostgreSQL with automated backups and point-in-time recovery.
- Private object storage with versioning/lifecycle rules.
- Redis/queue service private to application network.
- Centralised logs, metrics and error reporting.
- Secrets manager and key rotation process.

### Backup and recovery targets
Set formal RPO/RTO with management before go-live. Initial proposed targets for planning only:
- RPO: 15 minutes or better for database transactions if infrastructure supports continuous archiving.
- RTO: 4 hours or better for core application recovery.
- Daily backup plus point-in-time recovery; encrypted offsite copy.
- Quarterly restore drill initially, then at least twice yearly.
These are proposed targets, not a claim about existing infrastructure.

## 12. Observability and operations

Track:
- API availability, latency, error rates and request volume.
- Database connections, slow queries, locks, storage and replication/backup health.
- Queue depth, retry count and dead-letter jobs.
- WhatsApp send/delivery/failure rates.
- Tally connector heartbeat, sync freshness, import counts, mapping errors and reconciliation differences.
- Open logistics issues, overdue PODs and unconfirmed deliveries.
- Security events and privileged actions.

Every API response should include or be traceable to a request/correlation ID. Define runbooks for database restore, connector offline, WhatsApp outage, stuck queue, storage failure and credential rotation.

## 13. Delivery plan and stage gates

Indicative plan for a small experienced team; actual duration depends on team size, data cleanup, integrations and review availability.

| Stage | Scope | Exit gate |
|---|---|---|
| 0. Discovery & design lock | Confirm workflows, roles, master data, hosting, identity, BSP, Tally company/mappings | Signed scope and data dictionary |
| 1. Platform foundation | Repo, CI/CD, environments, auth, RBAC, audit, migrations, health checks | Security baseline and deployment repeatability |
| 2. CRM pilot | Organisations, contacts, leads, activities, duplicate resolution, conversion | Sales team completes real pilot cases |
| 3. Sales pilot | Products, pricing, quotations, approvals, orders | Quote-to-order tests and user acceptance |
| 4. Inventory & dispatch | Facilities, batches, stock ledger, reservations, dispatch, manual tracking, confirmation, POD, claims | End-to-end delivery acceptance tests |
| 5. Tally integration | Connector, sync jobs, mappings, snapshots, reconciliation | Finance signs off sample date-range reconciliation |
| 6. Manufacturing & agronomy | BOMs, production, QC, farm records, cases, reviewed recommendations | Production and agronomy user acceptance |
| 7. Command centre | KPI read models, data freshness, management reports | KPI definitions signed off and totals reconciled |
| 8. Rollout | Training, migration, support, monitoring, backup drills | Go-live checklist approved |

Do not promise a fixed calendar until discovery has confirmed available developers, infrastructure, source data quality and integration access.

## 14. Minimum team and responsibilities

| Responsibility | Accountable role |
|---|---|
| Product owner and business decisions | GBO leadership / nominated product owner |
| Domain workflow sign-off | Sales, dispatch, finance, production and agronomy leads |
| Technical architecture and code quality | Technical lead |
| Backend/API/database | Backend engineer |
| Frontend/PWA | Frontend engineer |
| Tally connector and Windows deployment | Integration engineer |
| QA and automation | QA engineer |
| Infrastructure/security | DevOps/security owner |
| User acceptance and training | Department champions |

A small team may combine roles, but each responsibility must have a named owner.

## 15. Test strategy and release gates

### Automated tests
- Unit tests for pricing, discounts, status transitions, unit conversion and business rules.
- Integration tests against disposable PostgreSQL.
- API contract tests against the OpenAPI document.
- Concurrency tests for stock reservations and dispatch quantity limits.
- Idempotency tests for lead capture, order conversion, dispatch commands, notifications and Tally imports.
- Security tests for role/scope access, public token isolation, file upload validation and rate limits.
- End-to-end tests for lead-to-order and order-to-delivery.
- Backup restore and Tally connector offline/recovery tests.

### Mandatory release gates
1. Migrations apply cleanly to an empty database and upgrade a prior version.
2. No critical/high unresolved security finding.
3. All critical workflow tests pass.
4. Stock/order quantities reconcile under concurrency tests.
5. Tally sample sync reconciles with finance-approved totals.
6. Delivery confirmation and POD evidence are auditable.
7. Backup restore is demonstrated.
8. Department owner signs user acceptance.

## 16. Data migration and master-data preparation

Before pilot:
- Clean and standardise customer/dealer/distributor records.
- Define unique phone/email/GSTIN matching rules and duplicate review ownership.
- Establish product SKU, pack size, unit, tax classification and active/inactive status.
- Define price lists, discount approval limits and customer-specific commercial terms.
- Define facility/bin codes and opening stock by product/batch.
- Define transporter master and shipment status vocabulary.
- Map Tally companies, ledgers, voucher types and relevant invoice/receipt fields.
- Establish employee list, departments, roles, territories and facility scopes.
- Define crop, variety, case category and recommendation review vocabularies.

Do not import unverified opening stock or customer balances as authoritative. Reconcile and sign them off.

## 17. Decisions required before implementation starts

These are the remaining decisions that materially affect implementation; do not block architecture work on cosmetic preferences.

1. **Hosting location/provider:** choose the deployment region and provider based on data residency, support, backup and cost.
2. **Identity provider:** confirm whether GBO uses Google Workspace, Microsoft Entra ID or another OIDC provider.
3. **WhatsApp BSP:** confirm the active provider, template process, webhook support and existing number ownership.
4. **Tally environment:** confirm TallyPrime version, Windows version, company names and local interface availability.
5. **Opening data:** identify current spreadsheets/files for customers, products, stock, orders and outstanding snapshots.
6. **Approval matrix:** set discount, credit, quotation and stock adjustment approval thresholds.
7. **Retention/privacy policy:** define retention for farmer photos, customer confirmations, documents and audit logs.
8. **Pilot group:** nominate the first sales, dispatch, finance and management users.

## 18. Immediate 10-working-day engineering kickoff

| Day | Work | Output |
|---|---|---|
| 1 | Confirm scope, domain owners and workflow decisions | Signed discovery checklist |
| 2 | Review SQL and OpenAPI against real business scenarios | Gap/decision log |
| 3 | Create repository, branching, linting, tests and CI | Working CI pipeline |
| 4 | Provision local/staging environments and PostgreSQL | Repeatable environment |
| 5 | Implement identity, employee mapping and RBAC skeleton | Authenticated API |
| 6 | Implement migrations, audit middleware and request IDs | Secure persistence baseline |
| 7 | Implement organisation/contact APIs | Core customer master |
| 8 | Implement lead capture, duplicate matching and activities | CRM vertical slice |
| 9 | Build basic CRM screens and permission tests | Usable pilot UI |
| 10 | Demo, test, collect feedback and lock next sprint | Sprint review and backlog |

The 10-day kickoff is a proposed plan for a prepared team, not a guarantee of production readiness in 10 days.

---

## 19. Definition of “GBO-IP v1 operational”

GBO-IP v1 is operational when a permitted employee can:
1. Capture and manage a lead without duplicate customer creation.
2. Convert a qualified lead to a customer account.
3. Create a quotation and convert it into an approved sales order.
4. See stock availability and reserve stock.
5. Create full or partial dispatches with traceable batches.
6. Record manual shipment updates and notify the customer.
7. Obtain customer delivery confirmation through secure link and/or WhatsApp.
8. Upload and verify POD; open and resolve delivery claims.
9. View reconciled TallyPrime invoice/receipt/outstanding snapshots with sync freshness.
10. Use role-scoped dashboards and trace critical actions through the audit log.

**Production sign-off remains conditional** on tested migrations, security review, user acceptance, finance reconciliation, operational monitoring and a successful backup restore.
