# Phase 0 Platform Discovery

**Snapshot** | 3 December 2026 · Source discovery delivered · Phase exit pending

The discovery covered the checked-out `feat-ai` branches of both HIS repositories. The backend revision is `cc5d1e3b5a3ad7e49a53c203fbc0b89b8f365337` and the frontend revision is `2675cfbb8c77a1f635b6430540648bc6cdb22aac`. Both working trees were clean when inspected. The inventory is internal engineering evidence for those revisions. It requires owner and sandbox validation before publication, training, or AI tool registration.

## Deliverables

| Document | Contents |
| --- | --- |
| [Registry guide](registry/README.md) | Frontend routes, HTTP actions, DTOs, repositories, stored procedure call sites, checked-in SQL definitions, and coverage limitations |
| [Local API and SQL catalog verification](sandbox/README.md) | Runtime Swagger, unauthenticated denial evidence and local procedure/function signatures |
| [Pharmacy Stock Receiving](modules/pharmacy-stock-receiving.md) | GRN lookup, draft and lifecycle operations, and Branch/Store authorization questions |
| [Staff Chat](modules/staff-chat.md) | HTTP and SignalR operations, branch and role policy, membership, and attachments |
| [Patient Registration](modules/patient-registration.md) | Patient search, save, document handling, and unresolved record scope |
| [Identity and permission mappings](identity-and-permissions.md) | Common menu, session and server authorization paths |
| [Architecture decisions](architecture-decisions.md) | Roadmap reconciliation, reusable module boundaries and open decisions |
| [Threat model](threat-model.md) | Trust boundaries, observed concerns, controls and test evidence required |
| [Benchmark plan](model-benchmark.md) and [offline benchmark](benchmark/README.md) | Private inference comparison, executable synthetic development baseline, prediction scoring and selection criteria |
| [Backlog and phase gates](implementation-plan.md) | Dependencies, ownership, TDD coverage and acceptance criteria for Phases 0–6 |
| [Pilot scope and approval packet](pilot-review.md) | Proposed guidance-only boundaries, source-checked walkthroughs, Staff Chat capability contract and owner decisions |
| [Development status](../../DEVELOPMENT_STATUS.md) | Actual results, blockers, decisions and next steps |

## Platform coverage

The React/Vite application combines a component route registry with server-returned menus and explicit routes. Its API client typically uses shared endpoint constants. The ASP.NET Core API uses controllers, repository interfaces and implementations, and SQL Server through `ICustomSqlHelper`. Redis supports caching and session-related behavior. File workflows use DMS, and Staff Chat has a separate SignalR transport.

| Area | Source surfaces indexed | Business review |
| --- | --- | --- |
| Platform and administration | Home, User, Admin, PageConfig | Shared identity and navigation traced. Deployment grants and administrative policy need owner verification. |
| Patient access, OPD and billing | Patient, related Admin and Home actions, patient and OPD screens | Registration traced. Billing, appointment, advance, approval and refund workflows await domain review. |
| Doctor, EMR and IPD | Doctor, EMR, IPD and related screens | Source catalog available. Clinical workflows and record-level access await domain review. |
| Laboratory and reporting | Lab, LabReport, `PatientLabReport` repository, laboratory and report screens | Source catalog available. Operational procedures and lab authorization await domain review. |
| Pharmacy and stores | Store, related Admin lookups, stock receiving, purchasing and medicine sales screens | Stock Receiving traced. Other store workflows await domain review. |
| Staff Chat | Chat controller, ChatHub, DMS and Chat/User Authorization screens | Capability and message membership passed covered cases in a disposable SQL fixture. Effective deployment grants and active connections await review. |

The registry contains **106 component route keys, 10 Navbar path declarations, 633 frontend endpoint constants, and 628 HTTP actions across 12 controllers**. Three of three proposed pilot feature groups have source traces. Zero have confirmed owners, signed workflow evidence, approved synthetic fixtures or deployed release mappings. Zero operations are approved for AI execution and zero lessons are approved for publication. Source cardinality does not establish tool eligibility, training coverage or entitlement.

### Discovery boundaries

Discovery used checked-out source, repository guidance and checked-in SQL definitions. A temporary loopback HIS process provided local Swagger and authentication evidence without a database. A separate read-only catalog check confirmed selected object signatures and definition hashes in the user-specified local database. Deployed procedure semantics and grants, actual user permissions, DMS policy, module-owner interviews and sanctioned SOPs remain missing. The registry contains no patient records, database business rows, credentials, production logs or seed data.
