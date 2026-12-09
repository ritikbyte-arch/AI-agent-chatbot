# Implementation roadmap and milestones

**Enterprise HIS AI Platform | v0.1 | 2026-12-01 | Proposed for review**

**Accountable owner:** Engineering manager (role to be assigned).

## 1. Phase 0 (2 weeks)

Phase 0 (2 weeks): discovery, threat model, API/permission inventory, model benchmark. Exit: approved pilot scope and architecture decisions.

## 2. Phase 1 (2 weeks)

Phase 1 (2 weeks): FastAPI foundation, gateway, identity, model adapter, audit and CI. Exit: authenticated sandbox request and failure isolation.

## 3. Phase 2 (3 weeks)

Phase 2 (3 weeks): knowledge ingestion, hybrid RAG, citations, evaluation. Exit: approved guides and held-out quality gate.

## 4. Phase 3 (3 weeks)

Phase 3 (3 weeks): read-only MCP tools, policy, adapter contracts and security tests. Exit: authorized live sandbox reads and zero observed leakage.

## 5. Phase 4 (3 weeks)

Phase 4 (3 weeks): training registry, React walkthrough, quizzes and progress. Exit: staff sandbox training acceptance.

## 6. Phase 5 (3 weeks)

Phase 5 (3 weeks): selected write workflows, approval, idempotency and reconciliation. Exit: separate security and business sign-off.

## 7. Phase 6 (2–4 weeks)

Phase 6 (2–4 weeks): production hardening, load, recovery, pilot rollout. Total indicative 18–20 weeks for experienced small team; revise after discovery. Dependencies: module owners, sandbox, API access, hardware and privacy approval.

## 8. Backlog priority

Backlog priority: P0 identity/isolation; P1 knowledge and read tools; P2 training and approved writes; defer multi-agent, fine-tuning and broad automation.

## Dependencies and approval

Read 00_README and the related architecture, security and test specifications. All examples and targets are proposed until verified against the actual HIS repository and approved by the accountable owner. Record approval and deviations in version control.
