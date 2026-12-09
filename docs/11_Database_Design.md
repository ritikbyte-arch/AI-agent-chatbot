# AI database design

**Enterprise HIS AI Platform | v0.1 | 2026-12-01 | Proposed for review**

**Accountable owner:** Database lead (role to be assigned).

## 1. PostgreSQL logical entities

PostgreSQL logical entities: tenants; features(id, tenant_scope, version, owner); documents(id, feature_id, source_hash, classification); chunks(id, document_id, text, metadata, embedding); tools(id, version, operation_id, policy); conversations(id, tenant_id, user_id); messages(id, conversation_id, redacted_content); runs(id, status, correlation_id); approvals(id, run_id, args_hash, expires_at, consumed_at); executions(id, run_id, idempotency_key, outcome); courses, lessons, progress; audit_events.

## 2. Use UUIDs, UTC timestamps, foreign keys, unique version constraints and composite ten

Use UUIDs, UTC timestamps, foreign keys, unique version constraints and composite tenant-aware indexes. Vector dimension must match selected embedding model. Index full text and vector search after benchmarking; enforce access filters independently of similarity.

## 3. Tenant-scoped tables require application policy and preferably row-level security as 

Tenant-scoped tables require application policy and preferably row-level security as defense in depth; use non-owner application role and test bypass paths. Separate audit write role and restricted read role.

## 4. Migration strategy

Migration strategy: versioned migrations, explicit target identity, fail-fast runner, staging rehearsal and backup. Never run HIS migrations from AI worker. SQL Server remains source of truth.

## 5. Retention jobs delete eligible data in batches, honor holds and backup policies

Retention jobs delete eligible data in batches, honor holds and backup policies. Restore tests validate consistency of documents, chunks and active versions.

## 6. Acceptance

Acceptance: schema review, migration rollback/forward recovery, duplicate idempotency rejection, tenant isolation and restore drill.

## Dependencies and approval

Read 00_README and the related architecture, security and test specifications. All examples and targets are proposed until verified against the actual HIS repository and approved by the accountable owner. Record approval and deviations in version control.
