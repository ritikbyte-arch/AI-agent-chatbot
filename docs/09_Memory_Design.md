# AI memory and retention

**Enterprise HIS AI Platform | v0.1 | 2026-12-01 | Proposed for review**

**Accountable owner:** Data governance owner (role to be assigned).

## 1. Separate conversation state, approved preferences, training progress, procedural work

Separate conversation state, approved preferences, training progress, procedural workflows, knowledge and audit. Store durable state in PostgreSQL; optional short-lived Redis cache uses isolated keys.

## 2. Key all records by tenant and user where applicable; authorize retrieval and deletion

Key all records by tenant and user where applicable; authorize retrieval and deletion. Never treat remembered permissions as current authority. Recheck permissions on each operation.

## 3. Conversation history

Conversation history: bounded recent turns plus redacted summary; avoid persisting patient details by default. Preferences require user consent where appropriate; never infer sensitive traits. Training progress stores lesson IDs and scores, not clinical data.

## 4. Proposed pilot retention

Proposed pilot retention: ephemeral state 24 hours, chat history 30 days if approved, audit retention set by compliance owner. These are not legal requirements. Configure deletion, legal hold and backup expiry.

## 5. Checkpoint pending actions with argument hash, approval expiry and status; do not sto

Checkpoint pending actions with argument hash, approval expiry and status; do not store raw credentials. Clear pending approvals on logout or revocation where supported.

## 6. Acceptance

Acceptance: tenant isolation, deletion, expiry, stale authorization and restart recovery tested.

## Dependencies and approval

Read 00_README and the related architecture, security and test specifications. All examples and targets are proposed until verified against the actual HIS repository and approved by the accountable owner. Record approval and deviations in version control.
