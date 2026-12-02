# GBO-IP Developer Handoff Pack v1.0

This package contains the current proposed technical baseline for the Gujarat Bio Organics Integrated Business & Intelligence Platform (GBO-IP).

## Contents
1. `GBO_IP_PostgreSQL_Physical_Database_v1.sql` — proposed PostgreSQL physical schema baseline.
2. `GBO_IP_API_Specification_v1.0.yaml` — proposed OpenAPI 3.1 contract.
3. `GBO_IP_Backend_Implementation_Blueprint_v1.0.md` — backend architecture and implementation plan.
4. `GBO_IP_Developer_Master_Build_Prompt_v1.0.md` — master instructions for the development team or coding agent.

## Required first action
Read all four documents. Review the SQL, OpenAPI and blueprint for consistency. Record gaps and decisions in `docs/spec-review.md` before implementation.

## Important status and boundaries
- These are proposed specifications, not a deployed application.
- The SQL has not been confirmed as production-ready through a live migration, security review or restore test.
- The OpenAPI file has not been confirmed through a full independent OpenAPI validator or live server contract test.
- Replace example API hostnames before deployment.
- GBO-IP CRM is to be built in-house. Do not assume HubSpot, Neodove or Odoo dependencies.
- TallyPrime desktop remains the accounting system of record. GBO-IP integrates with it; it does not replace it.
- Do not expose the local TallyPrime interface to the public internet.
- Confirm cloud provider/region, identity provider, WhatsApp BSP, approval rules, master data and retention policy with GBO before production decisions.
- Do not deploy, migrate production data or message customers without explicit authorisation.

## Recommended implementation sequence
Specification review → platform foundation → CRM → products and sales → inventory → dispatch/POD → TallyPrime integration → manufacturing and agronomy → command centre.

## File integrity
The SHA-256 checksums are listed in `SHA256SUMS.txt`.
