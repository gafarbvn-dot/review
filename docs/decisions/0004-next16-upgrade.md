# ADR 0004: Start the web app on Next.js 16 and Vitest 4

Status: accepted (2026-12-02)

## Context
The first scaffold used Next.js 14 and Vitest 2. `npm audit` reported critical advisories in both.

## Decision
Use Next.js 16.4.6, React 19.3.1, TypeScript 5.9.3, ESLint 9 (flat config with `eslint-config-next`) and Vitest 4.1.12. `next lint` no longer exists in Next 16, so `npm run lint` calls ESLint directly with `--max-warnings 0`.

## Consequences
`npm audit` is clean at the time of writing and CI fails on new high or critical advisories. The app uses React 19's stricter hook lint rules from the start.
