# ADR 0001: Modular monolith on FastAPI, PostgreSQL and Next.js

Status: accepted for phase 1 (2026-12-02)

## Context
The build prompt asks for one integrated platform covering CRM, sales, inventory, manufacturing, logistics, finance sync and agronomy, owned by a small team, with PostgreSQL 16 as the system of record and TallyPrime remaining the book of record for accounting.

## Decision
- One Python 3.12 API (`apps/api`, FastAPI, SQLAlchemy 2, Alembic) organised as modules under `gbo_api/modules/*`, each owning its routes, models and services. Modules talk through service functions and the transactional outbox, not shared tables they don't own.
- One Celery worker (`apps/worker`) with Redis as the broker, for the outbox relay and scheduled jobs.
- One Next.js web app (`apps/web`) that calls the API through a same-origin `/api/v1` proxy.
- A uv workspace for Python and npm for the web app; CI runs lint, type checks, tests, dependency audits and image scans.

## Consequences
- One deployable per tier, one database, one migration history: simple to run on GBO's scale.
- Module boundaries are a convention enforced by review, not by process isolation. A module can be split out later along the outbox seam if load requires it.
