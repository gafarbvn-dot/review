# ADR 0002: Apply the supplied SQL as a checksum-verified baseline; corrections in later migrations

Status: accepted (2026-12-02)

## Context
GBO supplied `GBO_IP_PostgreSQL_Physical_Database_v1.sql`. The spec review (`docs/spec-review.md`) found P0 gaps: no identity-provider link on employees, no optimistic concurrency, no idempotency or outbox tables, role grants without scope, mutable audit and stock-ledger tables, and unindexed foreign keys.

## Decision
- Migration `0001` runs the supplied SQL unchanged, after checking its SHA-256 against the handoff pack. Editing the file breaks the migration on purpose.
- Migration `0002` applies every P0 correction as ordinary, reversible DDL, so the difference from GBO's design is reviewable in one place.
- The concurrency column is named `row_version`, not `version`: `manufacturing.boms` already has a business column called `version` (the BOM revision).
- `security.audit_log` and `inventory.stock_movements` are append-only, enforced by a trigger, not only by permissions.
- Migration `0003` seeds the draft roles and permissions (no people).

## Consequences
Anyone can diff the live schema against GBO's original file. Later schema changes go in new migrations; `0001` is never edited.
