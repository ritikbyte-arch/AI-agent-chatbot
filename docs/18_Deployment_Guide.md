# Deployment and environment guide

**Enterprise HIS AI Platform | v0.1 | 2026-12-01 | Proposed for review**

**Accountable owner:** DevOps lead (role to be assigned).

## 1. Environments

Environments: local synthetic sandbox, UAT isolated HIS copy, production approved network. Deploy agent API, worker, PostgreSQL/pgvector and model runtime privately; expose only HIS gateway to browser.

## 2. Configuration keys

Configuration keys: HIS_BASE_URL, MODEL_BASE_URL, MODEL_ID, DATABASE_URL, KNOWLEDGE_VERSION, AUTH_ISSUER, AUTH_AUDIENCE, REQUEST_TIMEOUT, MAX_TOOL_CALLS. Store actual secrets outside Git; use .NET User Secrets for local HIS overrides.

## 3. Build pinned images, non-root containers, health/readiness checks, resource limits, T

Build pinned images, non-root containers, health/readiness checks, resource limits, TLS, restricted egress and separate service identities. Use dedicated inference hardware when benchmark requires it.

## 4. Release sequence

Release sequence: backup → validate target → migrate AI DB fail-fast → deploy worker/API → load approved knowledge → smoke test → enable feature flag for pilot users → monitor. No production HIS schema changes without separate approval.

## 5. Rollback

Rollback: disable AI feature flag/tools, revert image and active knowledge version; use compatible schema or approved recovery migration. Never blindly restore transactional HIS data.

## 6. Acceptance

Acceptance: clean install, restart, secret rotation, readiness, load, rollback and backup restore verified. Exact commands depend on chosen hosting and repository.

## Dependencies and approval

Read 00_README and the related architecture, security and test specifications. All examples and targets are proposed until verified against the actual HIS repository and approved by the accountable owner. Record approval and deviations in version control.
