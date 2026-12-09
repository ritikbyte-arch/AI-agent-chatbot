# Codex implementation instructions

**Enterprise HIS AI Platform | v0.1 | 2026-12-01 | Proposed for review**

**Accountable owner:** Engineering lead (role to be assigned).

## 1. Act as senior Python AI and ASP

Act as senior Python AI and ASP.NET Core integration engineer. Read all documents in this folder before coding. Inspect actual HIS repositories and project rules; produce a discovery report, verified API/permission inventory, ADR decisions and phased task plan before implementation.

## 2. Do not invent endpoints, roles, schemas or business rules

Do not invent endpoints, roles, schemas or business rules. Preserve existing HIS caching, authentication, stored procedures, DMS and response contracts. No direct SQL execution against HIS, no production migration, no secret commits, no patient data in training/indexes.

## 3. Implement Phase 1 only first

Implement Phase 1 only first: modular FastAPI service, typed model gateway, authenticated integration boundary, policy interfaces, audit, tests, Docker development configuration and README. Use synthetic fixtures and mock adapters until actual contracts approved.

## 4. For each phase write tests first, run them, record actual results, list changed files

For each phase write tests first, run them, record actual results, list changed files and risks. Stop on missing permissions, unclear data handling or destructive changes; request approval. Keep write tools disabled until approved preview/confirmation/idempotency and security tests pass.

## 5. Deliver working code, lockfile, configuration template, migrations for AI database on

Deliver working code, lockfile, configuration template, migrations for AI database only, CI checks, API contracts, evaluation dataset and runbook updates. Report deviations from documents as ADRs; do not silently change architecture.

## Dependencies and approval

Read 00_README and the related architecture, security and test specifications. All examples and targets are proposed until verified against the actual HIS repository and approved by the accountable owner. Record approval and deviations in version control.
