# Test-driven development plan

**Enterprise HIS AI Platform | v0.1 | 2026-12-01 | Proposed for review**

**Accountable owner:** QA lead (role to be assigned).

## 1. Red-green-refactor

Red-green-refactor: write failing tests for each requirement, implement minimal behavior, refactor with passing tests. Unit tests mock model and adapter; integration tests use isolated HIS sandbox and real AI database.

## 2. Cases

Cases: T01 unauthenticated request denied; T02 wrong tenant denied; T03 missing permission denied; T04 revoked identity denied; T05 invalid tool args rejected; T06 injection cannot invoke disabled tool; T07 stale approval denied; T08 duplicate write executes once; T09 timeout reconciled; T10 citations resolve; T11 missing knowledge abstains; T12 training cannot write live data.

## 3. Regression

Regression: existing Doctor/Lab/Home/Admin/Staff Chat, Redis behavior, HIS envelope, DMS and authentication unchanged. Migration guard wrong-target test must show zero subsequent schema changes.

## 4. Contract tests verify OpenAPI mappings and response envelopes

Contract tests verify OpenAPI mappings and response envelopes. Load tests use synthetic data, realistic concurrency, cancellation and service outage. Security tests include IDOR, SSRF, replay and prompt injection.

## 5. CI

CI: lint/type check, unit, integration, security scan, migration test, evaluation gate. Record actual command, environment, result and evidence; never mark unexecuted tests passed.

## 6. Release gate

Release gate: zero unresolved critical/high security defects, approved scope and rollback rehearsal.

## Dependencies and approval

Read 00_README and the related architecture, security and test specifications. All examples and targets are proposed until verified against the actual HIS repository and approved by the accountable owner. Record approval and deviations in version control.
