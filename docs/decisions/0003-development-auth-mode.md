# ADR 0003: Configuration-gated development sign-in

Status: accepted (2026-12-02)

## Context
Production sign-in is OIDC, but GBO has not chosen an identity provider. Developers still need to sign in as different roles locally and in tests.

## Decision
- `GBO_AUTH_MODE=oidc` (default) validates bearer tokens: issuer, audience, signature via JWKS, `alg: none` rejected, and MFA (`amr`) enforced for `super_admin` and `finance`. Each token subject must map to an active employee through `idp_issuer` + `idp_subject`; unmapped or inactive identities are refused and audited.
- `GBO_AUTH_MODE=dev` accepts an `X-Dev-Employee-Code` header naming an employee. The API refuses to start with dev mode when `GBO_ENV` is `staging` or `production`, and `GBO_ENV` defaults to `production`, so forgetting to set it fails safe. It logs a warning at start-up.
- Development seed data is fictional (`DEV-ADMIN`, `DEV-AUDITOR`, `DEV-SALES`) and the seed script refuses to run outside development and test.

## Consequences
Real employees and roles are never invented. When GBO picks an IdP, only the browser sign-in flow is new work; the API side is already tested with signed tokens.
