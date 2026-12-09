# Implementation backlog and acceptance gates

**Baseline** | User-approved working sequence from [Roadmap 19](../19_Implementation_Roadmap.md) · Phase 6 local verification complete · HIS pilot release evidence pending

Use the gate at the end of each phase before authorizing the next phase. Ticket owners below are accountable roles awaiting assignment. Each ticket records its requirement or risk, failing test, minimal implementation, regression evidence and owner review. Keep build, sandbox and release results distinct in [Development status](../../DEVELOPMENT_STATUS.md).

## Dependencies

```mermaid
flowchart LR
  B01[Roadmap and pilot ownership] --> P0[Phase 0 acceptance]
  B02[Approved synthetic sandbox and effective contracts] --> P0
  B03[Security and privacy review] --> P0
  B04[Private model benchmark and runtime decision] --> P0
  P0 --> P1[Phase 1 foundation]
  P1 --> P2[Phase 2 knowledge and citations]
  P2 --> P3[Phase 3 authorized reads]
  P3 --> P4[Phase 4 interactive training]
  P4 --> P5[Phase 5 approved writes in sandbox]
  P5 --> P6[Phase 6 hardening and pilot release]
  P3 -.->|Reviewed authorization and deny tests| P5
  P2 -.->|Approved guides and stable versions| P4
```

An inability to approve writes keeps Phase 5 gated. A separate roadmap decision is required to change sequencing or release scope. Production writes require separate authorization by operation even after sandbox acceptance.

## Backlog

| ID | Priority · Owner role | Work item | Depends on | Status |
| --- | --- | --- | --- | --- |
| P0-01 | P0 · Engineering | Snapshot both repos, index source and verify evidence links | Source access | Done |
| P0-02 | P0 · Product / module owners | Confirm the master plan, select scope, and sign off on SOPs, owners, stable feature IDs and release versions | P0-01 | Working roadmap approved. Proposed guidance-only scope and draft walkthroughs are ready for review. [Pilot packet](pilot-review.md) |
| P0-03 | P0 · Platform / DBA / QA | Identify isolated synthetic sandbox, obtain runtime OpenAPI and sanitized SQL evidence, and validate grants, contracts and pilot fixtures | P0-01, P0-02 | Disposable SQL-backed checks passed for Chat capabilities, history membership and revocation. Two Stock Receiving scope checks failed. |
| P0-04 | P0 · Security / privacy | Close Phase 0 threat-model and data-flow decisions, agree delegation and fail-closed revocation strategy, and assign legacy runtime and security baseline ownership | P0-03 and threat model | Review pending |
| P0-05 | P0 · AI QA / infrastructure | Approve synthetic benchmark fixture, model licenses and hardware, run baseline, select private runtime for Phase 1 | Benchmark plan, owner and hardware | Best scoped development result was 22/23 with no observed synthetic security finding. Fixture adjudication and held-out screening pending. |
| P1-01 | P0 · Platform / AI | Set up reusable FastAPI modules, CI/lockfile, config and synthetic dev environment; isolate startup and model failure from HIS | Start approved for synthetic development. Phase 0 release evidence required for integration. | Foundation and shared verification runner implemented. Hosted workflow execution pending. Container validation deferred by the user. [Foundation](../../HIS_AI_Agent/README.md) |
| P1-02 | P0 · Identity | Implement .NET boundary, session/scope derivation, scoped delegation, deny by default, cancellation and redacted audit | P1-01; P0-04 for HIS integration | Synthetic gateway and isolation checks passed locally. Real HIS identity review pending. |
| P1-03 | P0 · AI / DBA | Implement private model interface and mock adapter, AI database target guard, independent state and minimal health/readiness | P1-01; P0-05 for deployment runtime | Mock and loopback provider tested. SQLite guard left wrong-target schema and bytes unchanged. Deployment store and runtime approval pending. |
| P2-01 | P1 · Knowledge / QA | Approve sanitized guides, ingest and index, implement access-filtered retrieval, citations, publication, rollback and evaluation | User directed synthetic development. Foundation sign-off and P0-02 remain release dependencies. | Synthetic catalog, retrieval, citations, rollback and local regression pass. The reviewed evaluator verifies exact input hashes and scores both languages separately. Module-owner guide approval and held-out evaluation pending. [Evaluation procedure](../../HIS_AI_Agent/README.md#run-a-reviewed-knowledge-evaluation) |
| P3-01 | P0 · Integration / security | Approve read contracts and narrow field projections, then build per-module adapters, tool registry and policy enforcement; verify runtime operation IDs and isolation | Delegated technical approval for the disposable sandbox. P0-03 and P0-04 remain release dependencies. | Passed local MCP and disposable SQL verification for Staff Chat capability only. [Tool record](../phase-3/staff-chat-capability.md) |
| P4-01 | P1 · Training / frontend | Version courses, add stable UI targets and accessible tours, sandbox exercises, quiz and resume progress | Phase 3 local technical exit and P2-01 synthetic scope; owner review for pilot content | Browser, API, migration and automated accessibility checks passed locally. Staff rehearsal and approval pending. [Training verification](../phase-4/training-verification.md) |
| P5-01 | P0 · Business / security | Choose an eligible workflow, verify native idempotency or implement authorized HIS support, implement preview and confirmation, audit and reconcile | User authorized synthetic Phase 5. An HIS write needs Phase 4 pilot acceptance, P3-01 and written operation approval. | Synthetic approval and reconciliation passed. Business writes are disabled and no deployed workflow has been selected. [Sandbox approvals](../../HIS_AI_Agent/README.md#phase-5-synthetic-approvals) |
| P6-01 | P0 · Operations / QA | Load test, audit, dependency review, recovery rehearsal, on-call readiness, rollback and feature-flagged pilot | Local Phase 5 verification; deployed pilot requires release approval | Passed local synthetic verification and recovered into fresh services on the .NET 10 gateway. Representative capacity, deployed recovery, legacy HIS lifecycle and rollout approval remain pending. [Readiness runbook](../phase-6/local-readiness.md) |

## Phase 0 exit checklist

| Gate | Acceptance evidence | Review authority | Status |
| --- | --- | --- | --- |
| G0.1 Source coverage | All provided design docs reviewed; frontend and backend revisions pinned; executable registry source checks pass; three candidate workflows traced and unknowns recorded | Engineering | Local checks passed |
| G0.2 Roadmap and scope | `MASTER_PLAN.md` reconciled, or user approval adopting Roadmap 19, and signed pilot shortlist, architecture decisions and version/owner for each feature | Product, architecture, engineering | Working roadmap approved. Module review pending. |
| G0.3 Pilot feature contract | For each accepted feature, approved workflow and UI anchors, effective route/permissions and scope, synthetic fixtures and release. Each proposed tool additionally has exact HIS path/verb, deployment OpenAPI ID or documented absence, input/output and error envelopes, scope, side effects, procedure mapping where applicable and positive/negative results. | Module owners, HIS API, DBA and QA | Pending. Stock Receiving detail is excluded from the proposed pilot after two scope failures. Staff Chat passed all covered local cases, including wrong role, expiry and revocation. Verify deployed grants and approve the [draft workflows](pilot-review.md#draft-walkthroughs-and-ui-references). |
| G0.4 Security and privacy | Threat-model review, isolation and data classification approved, revocation and RBAC dependencies assigned, signed approval for synthetic sandbox access, approved private hosting and PHI exclusions | Security and privacy | Pending |
| G0.5 Benchmark baseline | Authorized private model run, versioned results, reproducible settings, approved budget and selected development runtime direction | AI QA and infrastructure | Benchmark evidence recorded. Runtime direction and budget approval pending. The Phase 2 gate governs held-out knowledge quality. |
| G0.6 Preservation baseline | Existing build and tests recorded, regressions scoped, source changes and production data access absent during discovery | Engineering and QA | Local checks passed |

Recommended evidence packet for G0.3 includes a role/branch/hospital grant matrix, active script or stored procedure version record, signed SOP, sandbox release manifest, synthetic fixture IDs, evidence of denial, and owner approval. A module may be excluded from the signed pilot if its evidence remains insufficient, with its registry status and unavailable features recorded. The broad source catalog remains available for later module review.

## Phase 1–6 acceptance criteria

| Phase | Acceptance and test evidence | Approvers |
| --- | --- | --- |
| 1 · Foundation | Authenticated sandbox request succeeds end to end with mocked business tools. T01–T05 prove unauthorized, expired/revoked, cross-tenant and invalid inputs denied. Cancellation and timeouts release resources. Model/AI storage outage leaves normal HIS paths available. Wrong-target migration test reports zero schema changes. CI captures build, lint, type-check and actual test results. | Engineering, identity and QA |
| 2 · Knowledge | Approved, revisioned guides pass role/tenant/version isolation and rollback tests. T06/T10/T11 prove injection resistance, citation support and abstention. Held-out English and Hinglish quality clears approved thresholds and keeps restricted sources out of model context. | Module owners, AI QA and privacy |
| 3 · Read tools | Every allowlisted read matches captured deployment contract, projects only approved fields and is authorized for the current actor, branch, role and object. T01–T06 plus cancellation, pagination and retry tests pass. Authorized sandbox reads succeed; security cases show zero observed leakage or unauthorized execution. All mutation tools remain disabled. | HIS integration, QA and security |
| 4 · Training | Pilot staff complete sanctioned exercises in synthetic sandbox. T12 proves training cannot write live data. Verify progress scoping and resume, keyboard and screen-reader paths, revoked role, missing anchor and version mismatch. Owner signs workflow and pre/post metrics plan. | Training, module owners, QA and privacy |
| 5 · Restricted writes | For each approved workflow, show exact preview, bound confirmation, atomic expiry/consumption, fresh HIS authorization and durable audit. T07–T09 plus concurrent retries and ambiguous outcomes show no duplicate execution and safe reconciliation. A kill switch is exercised in the sandbox. Security/business signatures are required before enabling any write. | Business owner, HIS integration and security |
| 6 · Hardening and rollout | No unresolved critical/high security defects, approved runtime/lifecycle disposition, capacity and incident drills pass, RPO/RTO measured and approved, rollback rehearsed. Existing Doctor/Lab/Home/Admin/Staff Chat, envelope, DMS, auth and cache regressions run in sandbox. Release and flags reflect approved pilot scope and tools. | Platform, operations, product, security and privacy |

T01–T12 map to the [design-pack TDD plan](../16_TDD_Test_Plan.md). Detailed threat tests are in the [threat model](threat-model.md). For each feature record command, environment and outcome. Record skipped or blocked tests explicitly. Security and module-owner approvals use actual evidence from the target release.
