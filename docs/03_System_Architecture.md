# System architecture and HLD

**Enterprise HIS AI Platform | v0.1 | 2026-12-01 | Proposed for review**

**Accountable owner:** Solution architect (role to be assigned).

## 1. Trust boundaries

Trust boundaries: browser → HIS .NET gateway → private Python agent → approved tool adapter/MCP → HIS API → SQL Server. Agent → retrieval service → AI PostgreSQL/pgvector. Agent → model gateway → approved local/private inference. Knowledge worker ingests sanitized artifacts separately.

## 2. HIS remains system of record and authorization authority

HIS remains system of record and authorization authority. Python owns orchestration, knowledge, training and AI state only. No direct agent access to transactional SQL or global HIS Redis changes.

## 3. Start as modular Python service plus worker, PostgreSQL and inference runtime

Start as modular Python service plus worker, PostgreSQL and inference runtime. MCP is a protocol boundary, not an authorization mechanism. Split services only when scaling or ownership requires it.

## 4. Read sequence

Read sequence: validate session, resolve tenant, route intent, filter tools, retrieve knowledge, invoke permitted API, sanitize result, generate cited answer. Write sequence adds preview, explicit approval, reauthorization, idempotency and audit.

## 5. Failure isolation

Failure isolation: circuit breaker around AI calls, bounded queues, timeouts, cancel propagation, no fallback that bypasses authorization. HIS normal workflows must remain available.

## 6. Deployment topology

Deployment topology: private service network, TLS, restricted egress, independent AI storage and backups. Separate dev/UAT/prod credentials and data.

## Dependencies and approval

Read 00_README and the related architecture, security and test specifications. All examples and targets are proposed until verified against the actual HIS repository and approved by the accountable owner. Record approval and deviations in version control.
