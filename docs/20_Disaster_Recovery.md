# Disaster recovery and continuity

**Enterprise HIS AI Platform | v0.1 | 2026-12-01 | Proposed for review**

**Accountable owner:** Operations / database owner (role to be assigned).

## 1. Proposed pilot objectives

Proposed pilot objectives: AI knowledge/state RPO 24 hours, RTO 4 hours; confirm with business owner. HIS availability is independent and existing HIS recovery policy remains authoritative.

## 2. Back up AI PostgreSQL, approved knowledge sources, registry versions, configuration m

Back up AI PostgreSQL, approved knowledge sources, registry versions, configuration manifests and audit according to retention policy. Encrypt backups, restrict access, store off-host and test restore.

## 3. Incident scenarios

Incident scenarios: model unavailable → disable inference and retain normal HIS; AI database unavailable → fail safely; corrupted index → switch to previous approved version; credential leak → revoke/rotate and investigate; unknown write outcome → reconcile via HIS API.

## 4. Restore sequence

Restore sequence: isolate incident, identify last good version, restore into clean environment, verify tenant isolation and integrity, replay only safe indexing jobs, validate pending actions and disable stale approvals, reopen pilot after approval.

## 5. Never replay write actions automatically after restore

Never replay write actions automatically after restore. Preserve evidence and audit trail. Conduct quarterly restore drill as proposed cadence; record actual RPO/RTO and remediation.

## Dependencies and approval

Read 00_README and the related architecture, security and test specifications. All examples and targets are proposed until verified against the actual HIS repository and approved by the accountable owner. Record approval and deviations in version control.
