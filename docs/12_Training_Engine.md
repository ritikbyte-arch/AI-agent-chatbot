# Interactive training engine

**Enterprise HIS AI Platform | v0.1 | 2026-12-01 | Proposed for review**

**Accountable owner:** Frontend / training lead (role to be assigned).

## 1. Course model

Course model: module → role-scoped course → versioned lessons → steps → quiz → completion. Each step has route ID, stable element ID, instruction, expected event and fallback text.

## 2. React registers data-ai-feature and data-ai-step identifiers

React registers data-ai-feature and data-ai-step identifiers. Agent emits typed actions navigate, highlight, explain, start_lesson; client checks allowlist and current permission. Never execute generated JavaScript or arbitrary selectors.

## 3. Example GRN lesson

Example GRN lesson: open Pharmacy, choose receiving, select vendor, enter invoice, add batch/quantity/expiry, review calculations, save in sandbox. Actual steps require module owner validation.

## 4. Training mode uses synthetic data and isolated sandbox; live mode cannot silently cre

Training mode uses synthetic data and isolated sandbox; live mode cannot silently create records. Track progress only after verified UI events or quiz submission. Support keyboard focus, accessible instructions and skip/retry.

## 5. If UI version differs or element missing, stop walkthrough and provide approved fallb

If UI version differs or element missing, stop walkthrough and provide approved fallback guide. Do not guess navigation. Role changes invalidate access to restricted lessons.

## 6. Acceptance

Acceptance: new staff complete approved exercises, no live writes from training, resume progress, version mismatch and inaccessible element tests pass.

## Dependencies and approval

Read 00_README and the related architecture, security and test specifications. All examples and targets are proposed until verified against the actual HIS repository and approved by the accountable owner. Record approval and deviations in version control.
