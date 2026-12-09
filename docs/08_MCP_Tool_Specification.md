# MCP and tool registry specification

**Enterprise HIS AI Platform | v0.1 | 2026-12-01 | Proposed for review**

**Accountable owner:** Integration lead (role to be assigned).

## 1. Tool record

Tool record: tool_id, operation_id, description, input/output schema, required permissions, tenant scope, risk, timeout, idempotency support, approval policy, version, owner and enabled flag.

## 2. Example candidate get_expiring_medicines

Example candidate get_expiring_medicines: days integer 1–365, no additional fields; returns paginated authorized medicine summaries. Map to verified HIS endpoint only after discovery. Candidate create_appointment requires preview and approval.

## 3. Expose tools/list and tools/call via supported MCP transport; authenticate clients, v

Expose tools/list and tools/call via supported MCP transport; authenticate clients, validate audience and session; filter list by user context. Reauthorize every call, never trust model-supplied identity. Resources expose approved knowledge only.

## 4. Use fixed API base URL and operation allowlist; no arbitrary URL, SQL or shell

Use fixed API base URL and operation allowlist; no arbitrary URL, SQL or shell. Delegate short-lived scoped credentials through trusted gateway, never through prompt. Validate response schema and minimize fields.

## 5. Read retries only for transient errors with backoff; writes retry only with verified 

Read retries only for transient errors with backoff; writes retry only with verified idempotency support. Unknown outcome triggers reconciliation, not blind retry. Audit correlation ID, tool version, actor, scope and outcome.

## 6. Acceptance

Acceptance: invalid schema, revoked user, wrong tenant, disabled tool, replayed approval and timeout all tested.

## Dependencies and approval

Read 00_README and the related architecture, security and test specifications. All examples and targets are proposed until verified against the actual HIS repository and approved by the accountable owner. Record approval and deviations in version control.
