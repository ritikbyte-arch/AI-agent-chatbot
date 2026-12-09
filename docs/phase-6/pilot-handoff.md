# HIS AI pilot release handoff

**Updated 7 December 2026.** The authorized target for this handoff is local testing against the checked-out HIS applications and disposable synthetic fixtures. The separate pilot deployment and its accountable approvals are pending. [Phase 6 acceptance criteria](../phase-0/implementation-plan.md#phase-16-acceptance-criteria)

## Candidate scope

| Module | Scope for review |
| --- | --- |
| Standalone AI agent | Loopback gateway, private synthetic runtime, English and Hinglish knowledge responses and separate React training. |
| Staff Chat | Synthetic training, an opt-in guide on the native Staff Chat screen and one candidate read of the capability boolean. The HIS API owns actor, role and branch authorization. Deployment approval is required to enable it in the pilot. |
| Stock Receiving and Patient Registration | Guidance and training with synthetic examples. Record access stays excluded. Stock Receiving has two unresolved branch and store permission test failures in the existing HIS build. |
| Expanded platform guidance | The local candidate bundles Procurement, Laboratory, OPD Appointment Confirmation and OT Booking Details. HIS menu grants govern retrieval. Each citation pins a frontend revision and the combined release digest. Module approval and evaluation on the intended target are pending. |
| Business operations | The local disposable rehearsal can advance the caller’s Staff Chat read position after confirmation. The standard launcher keeps business writes disabled. The pilot decision must name the approved operation and target. |

The local baseline is `HisWebApi` at `cc5d1e3` and `HIS_Frontend` at `2675cfb`. The standalone source archive includes dependency locks, synthetic fixtures and the test suite. The existing repositories and database remain under their normal ownership. [Verified HIS contracts and proposed pilot scope](../phase-0/pilot-review.md)

Both current services require synthetic configuration and bind to loopback for this rehearsal. Deploying beyond the workstation requires the approved target and its native identity and hosting contracts. The release decision below governs those changes. On this Windows workstation, the clean dependency install used `UV_LINK_MODE=copy` after the shared cache returned a hard-link error.

## Workstation verification

- The 7 December expanded candidate passed all 30 local Phase 6 checks, all 63 Python tests and all 35 HIS frontend tests. Chrome verified the expanded guide through normal HIS login and private inference. All 99 archived source hashes matched after the run. [Current candidate](../../HIS_AI_Agent/.verification/platform-expansion-20261207/HIS-AI-platform-candidate-final.zip) · [Phase 6 results](../../HIS_AI_Agent/.verification/platform-expansion-20261207/phase6-final/summary.json) · [Running local rehearsal](../../HIS_AI_Agent/.verification/platform-expansion-20261207/running-expanded-his.json)
- The 5 December candidate passed all 30 local Phase 6 checks and 61 Python tests. The corresponding HIS frontend passed 35 tests. The checks covered the synthetic approval browser flow, native sign-in, scoped Staff Chat and all seven walkthroughs, cache revocation and recovery. All 91 agent source hashes matched after the run. [Previous candidate](../../HIS_AI_Agent/.verification/phase6-local-rollout-mxacrfcb/HIS-AI-local-candidate.zip) · [Phase 6 results](../../HIS_AI_Agent/.verification/phase6-local-rollout-mxacrfcb/phase6-final/summary.json) · [Workstation status](../../DEVELOPMENT_STATUS.md#phase-6-workstation-release-candidate)
- The earlier 5 December candidate includes published-guide qualification. A fresh extraction passed 28 local Phase 6 checks against the sibling HIS projects and disposable SQL fixtures. [Published-guide evaluation](../../HIS_AI_Agent/.verification/workflow-rollout-mxa10sg6/published-quality.json)
- Both existing HIS builds passed. The frontend passed 17 tests. The legacy API reported 2,678 warnings and zero errors, including existing moderate dependency advisories.
- A clean extraction of the standalone archive passed all 26 Phase 6 checks, 38 pytest tests and 22 sandbox verifier tests. All 108 archived file hashes still matched after verification.
- Staff Chat capability, attachments, logout persistence, connection revocation and cache fallback passed. The wider HIS permission suite passed 22 of 24. The two Stock Receiving denials returned the synthetic receipt and remain release exclusions. Zero SQL fixture catalogs and Garnet processes remained. [Source archive](../../HIS_AI_Agent/.verification/pilot-handoff-mx8l36k5/HIS-AI-synthetic-candidate.zip) · [Release evidence](../../HIS_AI_Agent/.verification/pilot-handoff-mx8l36k5/release-evidence.json)
- The browser rehearsal used the native login form, loaded the fixture role and rights, opened Staff Chat from its launcher, submitted a Hinglish question and checked both the returned step and citation. UI logout revoked the same session. This sign-in fixture uses one hospital's rights catalog because the legacy access-rights procedure rejects duplicate right names. The two-hospital guide API rehearsal is separate. [Latest verification](../../DEVELOPMENT_STATUS.md#native-staff-chat-browser-navigation)

## Pilot entry and acceptance

The platform inventory distinguishes registered screens, built-in guidance and candidate guides. Eight routes have built-in guides and eleven have candidates. Eighty-seven registered routes still need workflow content. Source inventory and menu access establish where a workflow exists. Each pilot guide still needs its own review, and reads and writes need separate API and authorization evidence. [Per-route coverage and candidate sources](../../HIS_AI_Agent/.verification/staff-chat-write-20261207/route-coverage.json)

| Gate | Evidence required | Accountable role |
| --- | --- | --- |
| Target and lifecycle | Named nonproduction release and configuration owner, approved synthetic accounts and records, and supported runtime disposition. The backend baseline builds on .NET 8. Microsoft ended .NET 8 support on 10 November 2026. Review the backend dependency advisories before authorizing the target. | Platform and security |
| Identity and scope | Target Swagger, native sign-in and Staff Chat navigation with the target's rights catalog, effective role and branch grants, successful and denied requests, logout persistence, revocation of live Staff Chat connections, deployed Redis and DMS results, and approval of the capability response projection. | HIS API, QA and security |
| Knowledge | Module-approved guides and independent bilingual evaluation linked to the release and test suite digests. | Module owners, AI QA and privacy |
| Training | Staff rehearsal with synthetic workflows, keyboard and screen-reader participation, recorded results and training owner approval. | Training and module owners |
| Operations | Representative load, incident response, rollback, recovery objectives and a successful recovery rehearsal on the target. | Platform and operations |
| Release decision | Named approval of scope, target, test evidence and enabled flags. Business write activation requires a named workflow and separate security and business authorization. | Product, platform, security and privacy |

The local builds and tests cover the nominated source revisions. Review target evidence before enabling any pilot users, and keep training and guidance scoped to approved synthetic records. [Microsoft .NET support policy](https://dotnet.microsoft.com/en-us/platform/support/policy/dotnet-core) · [Operations runbook](../21_Operations_Runbook.md) · [Training rehearsal](../phase-4/training-verification.md)

### Pilot entry decision

The workstation candidate is verified. Platform and security still need to name the nonproduction deployment, pin its frontend, API and agent builds, and identify the manifest for approved synthetic accounts and records. `GWT_HIS_API` is the existing HIS database. The pilot evidence must come from the designated nonproduction target.

The separate workstation rehearsal uses port 5178, a disposable SQL catalog and private inference. It is available for review of the proposed scope with a synthetic learner. The fixture manifest pins the seed inputs, and the incident report records verified model failure and recovery. [Rehearsal runtime](../../HIS_AI_Agent/.verification/phase6-pilot-entry-mxafybec/local-pilot-runtime.json) · [Synthetic fixture manifest](../../HIS_AI_Agent/.verification/phase6-pilot-entry-mxafybec/synthetic-fixture-manifest.json) · [Incident evidence](../../HIS_AI_Agent/.verification/phase6-pilot-entry-mxafybec/retest/inference-outage.json)

Record each reviewer’s role, decision, tested build and evidence link in [Development Status](../../DEVELOPMENT_STATUS.md#pilot-entry-and-incident-rehearsal). The English-first development priority is recorded there. The pilot’s language scope and evaluation thresholds remain an accountable release decision. [Phase 2 approval record](../phase-0/pilot-review.md#phase-2-exit-review-for-purchase-order)
