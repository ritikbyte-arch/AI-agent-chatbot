# Architecture decisions and roadmap reconciliation

**Decision status** | Phase 0 working decisions · Accountable-owner approval pending

`MASTER_PLAN.md` was not present in the workspace or indexed local Git history. Following the user's approval on 3 December 2026, `19_Implementation_Roadmap.md` is the working Phase 0–6 sequence. The user directed local execution and subsequently approved starting Phase 1. The Phase 1 foundation uses a separate synthetic runtime. The proposed HIS pilot covers Pharmacy Stock Receiving, Staff Chat and Patient Registration guidance, with individual module, permission and environment approvals pending for integration. [Roadmap](../19_Implementation_Roadmap.md) · [Implementation prompt](../22_Codex_Implementation_Prompt.md) · [Phase 1 foundation](../../HIS_AI_Agent/README.md)

| Decision | Selected interpretation | Evidence and approval needed |
| --- | --- | --- |
| ADR-01 Independent service | Keep Python orchestration, storage and model integration independent. The existing .NET boundary authenticates sessions and exposes approved HIS contracts. Add HIS-specific operation mappings in an adapter. Keep React integration compatible with HIS routing/navigation. | Confirm ownership, repository placement and gateway fault isolation in sandbox. [HLD](../03_System_Architecture.md) · [LLD](../04_Low_Level_Design.md) |
| ADR-02 Runtime authorization | Actual HIS server-side grants and object scope govern execution. Menu and `[Authorize]` evidence, proposed API names and MCP examples seed discovery only. Every call reauthorizes with trusted identity and fail-closed behavior. | Approve role and object matrices, effective OpenAPI, session/delegation and revoked-session tests. [Security](../10_Security_Architecture.md) · [Contracts](../13_API_Contracts.md) |
| ADR-03 Read/write separation | Phase 1 uses mock or synthetic adapters. Phase 3 permits only verified, approved, narrow reads. Scope approval for Phase 5 writes is independent, with preview, bound confirmation, reauthorization, idempotency and reconciliation. Keep Phase 5 writes gated during rollout. | Choose operations individually. Any production write is outside the current discovery authorization. [Tools](../08_MCP_Tool_Specification.md) · [TDD](../16_TDD_Test_Plan.md) |
| ADR-04 Private inference and storage | Default to a private model gateway with restricted egress, sanitized synthetic evaluation, isolated AI PostgreSQL/pgvector, and optional AI-only cache. Keep patient records out of training, retrieval and memory. Define expiry and retention through governance. | Confirm private hosting, model/artifact licensing, hardware, classification, approved data flow and retention controls. [Stack](../05_Technology_Stack.md) · [Memory](../09_Memory_Design.md) · [Database](../11_Database_Design.md) |
| ADR-05 Orchestration and MCP | Use deterministic functions for known workflows and an explicitly bounded graph for stateful workflows when needed. Keep the operation interface transport-independent. Add private authenticated MCP where clients need the protocol. | Confirm graph/runtime versions by compatibility spike and verify deadlines, retries, event cancellation and strict schemas. [Stack](../05_Technology_Stack.md) · [Tools](../08_MCP_Tool_Specification.md) |
| ADR-06 Release version and support | The checked-out API targets `net8.0`. Microsoft lists .NET 8 end of support as 10 November 2026. Capture the deployed runtime with the platform owner and assess a supported LTS upgrade and dependency remediation for the pilot. | Keep any HIS runtime upgrade under its existing regression and release process. [Microsoft support policy](https://dotnet.microsoft.com/en-us/platform/support/policy/dotnet-core) · [Project file](../../HisWebApi/HISWEBAPI.csproj#L4) |
| ADR-07 Timing and gates | Section 19 gives a 2+2+3+3+3+3+2–4 week sequence, or **18–20 weeks** before staffing and external waits. Treat the numbers as estimates. Use separate acceptance criteria and evidence for each phase. | Re-estimate after granting safe sandbox access, identifying the pilot scope and benchmarking approved private hardware. [Proposed roadmap](../19_Implementation_Roadmap.md) |

## Proposed module boundaries

| Module | Responsibilities | First phase |
| --- | --- | --- |
| API and orchestration | Authenticated request context, bounded intent routing, streaming, deadlines, cancellation and run state | 1 |
| Model gateway | Private provider interface, model and prompt version pinning, structured validation and time/token metrics | 1 |
| Policy and audit | Deny-by-default eligibility, current authorization, tenant scoping, policy outcome and correlation-only audit | 1 |
| Knowledge and ingestion worker | Sanitation, approved artifact import, permission-filtered hybrid retrieval, citations, atomic publication and rollback | 2 |
| Tool registry and executor | Versioned typed operations, fixed destinations, scoped credential handling and sanitized output | 3 |
| HIS adapters | Verified .NET API contracts, HIS RBAC and record-scope enforcement with separate Pharmacy, Chat and Patient module mappings | 3 |
| Training | Version-bound lessons, approved UI actions, sandbox mode, quizzes and progress | 4 |
| Action approvals | Preview, explicit confirmation, expiry, atomic consumption, idempotency and unknown-outcome reconciliation | 5 |
| Memory and storage | Independent AI state and migrations, per-tenant/user boundaries, expiry, versioned fixtures and recovery | 1 foundation; governed history and progress added by phase |

The dependency direction is API → application modules → interfaces → provider/storage/HIS adapters. Keep HIS identifiers and DTOs within adapters and approved feature metadata. Reuse the generic model, policy, retrieval, training and audit machinery with other platforms through adapters. All contracts in `13_API_Contracts.md` remain proposed until implementation and contract tests.
