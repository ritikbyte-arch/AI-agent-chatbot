# Software requirements specification

**Enterprise HIS AI Platform | v0.1 | 2026-12-01 | Proposed for review**

**Accountable owner:** Product owner / engineering lead (role to be assigned).

## 1. FR-01

FR-01: authenticated chat with streamed responses, cancellation and conversation history. FR-02: retrieve approved versioned knowledge with citations; abstain when evidence is insufficient. FR-03: explain current page and field using validated UI context.

## 2. FR-04

FR-04: list only authorized tools; validate typed inputs; retrieve live data via HIS APIs. FR-05: prepare write preview, obtain bound confirmation, reauthorize and execute idempotently. FR-06: provide role-scoped training, sandbox practice, quizzes and progress.

## 3. FR-07

FR-07: admin review/publish/rollback knowledge and disable tools. FR-08: record execution audit and operational metrics without unnecessary patient data. FR-09: support English and Hinglish; preserve exact clinical and business terminology.

## 4. NFR-01

NFR-01: no cross-hospital access; no secrets in model context. NFR-02: HIS remains available if AI fails. NFR-03: initial pilot target p95 first token under 3 seconds and read-only completion under 15 seconds, subject to hardware benchmark. NFR-04: bounded retries, timeouts, concurrency and context.

## 5. Acceptance

Acceptance: trace every FR to automated or manual test; validate actual permission names and response envelopes; fail closed on unavailable authorization; provide accessible keyboard navigation and screen-reader labels.

## Dependencies and approval

Read 00_README and the related architecture, security and test specifications. All examples and targets are proposed until verified against the actual HIS repository and approved by the accountable owner. Record approval and deviations in version control.
