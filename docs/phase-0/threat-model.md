# Security threat model

**Status** | Proposed controls · Source findings recorded · Security sign-off pending

## Assets and trust boundaries

```mermaid
flowchart LR
  UI[React browser] -->|HIS session| G[HIS .NET gateway]
  G -->|Scoped service request| A[Private Python agent]
  A -->|Approved sanitized context| M[Private model runtime]
  A -->|Tenant scoped| K[AI PostgreSQL and retrieval]
  I[Knowledge review and ingestion] -->|Approved versions| K
  A -->|Typed operation| T[Operation adapter]
  T -->|Delegated identity| H[Existing HIS API]
  H --> D[HIS SQL Server, Redis and DMS]
  A -->|Redacted outcomes| L[Restricted audit and telemetry]
```

Protected assets include patient records, staff content, credentials, role and record grants, approved knowledge, conversation state, training progress, approval evidence and HIS availability. The gateway derives identity. HIS remains authoritative for permissions and data. The model, browser-supplied context, files and retrieved text stay outside authorization decisions. The agent has no credentials or network routes to HIS SQL Server, Redis or DMS. Inference egress stays restricted to privately approved destinations and AI storage is isolated. The initial benchmark and training sandbox use synthetic inputs.

## Threat and verification register

Priority reflects impact and confidence in the risk. Controls and tests below are proposed. The pilot exposes no AI capabilities during Phase 0.

| ID | Threat and source evidence | Required mitigation | Release evidence and owner |
| --- | --- | --- | --- |
| SEC-01 | **Critical** · Cross-hospital, branch or object disclosure. Patient lookups lack explicit actor context in traced calls; GRN list/detail scope differs across procedures. | Require authoritative scope checks on each operation and object, strict field projections and tenant/user context binding. Exclude Patient Registration endpoints from AI tools. | T02/T03, two hospitals with overlapping local IDs, wrong branch/role/store/object, empty filters, denied or omitted policy, zero records returned. HIS API/DBA. |
| SEC-02 | **High** · Revoked, stale or impersonated session. Existing cache and session paths have different fallback behavior. Chat has separate ticket authentication. | Verify session freshness on tool authorization and execution, isolate AI cache state, terminate AI streams when revoked, and use short-lived audience-bound delegation. Any ambiguous or unavailable check denies the operation. | T01/T04, expired and revoked credentials, policy outage, role change, cache eviction/clear and active-stream disconnect in sandbox. Identity and security. |
| SEC-03 | **High** · User or retrieved content influences tool choice, navigation, or policy. SOPs, stored messages and model outputs are untrusted at runtime. | Server-side allowlists, strict schemas, trusted instruction boundaries, narrow UI actions with stable IDs, and state-specific tool filters. Retain only approved knowledge versions. | T05/T06/T10/T11, adversarial instructions in approved synthetic fixtures, blocked action, valid citation and safe abstention. AI/QA. |
| SEC-04 | **High** · PHI, staff personal information or credentials reach inference, indexes, audit, memory or external systems. Some existing patient logs contain patient values. | Restrict and classify sources, minimize DTO projections, redact logs/traces, govern storage/expiry and backups, and keep real patient, chat and credential material away from the model and ingestion. Default to private inference and restricted egress. | Data-flow and privacy approval, synthetic canary redaction and deletion checks, no unexpected egress or cross-user cache visibility. Privacy and operations. |
| SEC-05 | **High** · Arbitrary destination or command through tool inputs, attachments or provider settings. | Fixed destinations and operation IDs, network segmentation, no arbitrary URLs/SQL/shell, strict validation, DMS-mediated scoped reads, size/type checks, and quarantine/scan policy for any later approved file use. | Disallowed destination and content types rejected, model cannot produce an executable request outside the registry, attachment membership enforced. Integration/security. |
| SEC-06 | **Critical** · Unapproved or duplicate financial, clinical or administrative writes, stale approval, partial failure or uncertain result. GRN status changes affect inventory and finances. | AI writes default disabled. Bind preview approval to subject, hospital, operation version, normalized arguments, expiry and nonce. Reauthorize and consume atomically. Use verified HIS idempotency semantics and reconcile unknown outcomes. | T07/T08/T09/T12, concurrent confirmation and retries, network timeout, audit failure and rollback drill. Business and security. |
| SEC-07 | **High** · AI failure degrades existing HIS or training alters live data. | Separate deployment/storage, bounded concurrency and stream cancellation, gateway circuit breaker, synthetic training environment with its own identity, no live mutation capability and feature/tool kill switches. | Existing regressions, AI/model/storage outage, normal HIS latency baseline, affected scope disabled and rollback rehearsed. Operations and QA. |
| SEC-08 | **High** · Supply-chain risk, unsupported runtime, contaminated artifact or wrong database target. The backend baseline reports package advisories. | Pin dependencies and model revisions, review licenses and provenance, assess runtime upgrade, isolate environments, and require AI-only migration target verification before any write. | Reproducible builds, validated model digest, dependency review, zero unresolved critical/high findings at release and wrong-target guard proving zero schema changes. Platform engineering/security. |
| SEC-09 | **High** · Unapproved knowledge, wrong tenant/version retrieval, or inconsistent reindex and restore. | Role/tenant/version constraints before retrieval, reviewed immutable publication, rollback, tenant-aware storage and backups with restricted access and retention. | Superseded/mismatched/forbidden documents excluded, restore retains scope and audit, scheduled expiry validated. Knowledge/DBA. |

The disposable SQL-backed test confirmed a branch/store scope gap for Stock Receiving detail under SEC-01. The proposed pilot keeps Stock Receiving guidance-only. The Staff Chat capability, history membership and logged-out session checks passed in the disposable environment, which used a local session-store fallback. Chat messages remain outside the proposed AI scope because of their data classification. SEC-02 still needs evidence with the deployed Redis policy and active connections. [Redacted SQL-backed report](sandbox/disposable-report.json) · [Pilot proposal](pilot-review.md)

Source observations are detailed in [Identity and permission mappings](identity-and-permissions.md) and the [pilot module records](README.md#deliverables). Threat assumptions, evidence and owners must be reviewed before Phase 0 exit. The privacy owner must approve data classification, hosting, retention and incident response. Production release requires zero unresolved critical/high security defects, reviewed scans and security testing appropriate to the approved scope. Incident response starts by disabling affected capabilities and preserving redacted evidence. [Design-pack security](../10_Security_Architecture.md) · [Operations runbook](../21_Operations_Runbook.md)
