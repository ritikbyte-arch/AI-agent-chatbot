# Phase 0 pilot scope and approval packet

**Status** | Proposed scope · Owner approvals pending · 3 December 2026

Review the [pinned frontend and backend revisions](README.md) and the [Phase 0 exit checklist](implementation-plan.md#phase-0-exit-checklist). Each guide below is a source-checked draft for a synthetic walkthrough. Reviewers should confirm the workflow on the named pilot release and approve it before publication. No live HIS operation is approved for AI execution.

## Proposed scope

| Feature | Pilot scope | Evidence and limits |
| --- | --- | --- |
| Pharmacy Stock Receiving | Guidance and synthetic training only | A read-only SQL fixture returned the requested synthetic receipt in two same-hospital branch/store denials. Keep all receipt lookups and actions outside this pilot. The HIS owner can review the intended permission rule separately. [Pharmacy evidence](modules/pharmacy-stock-receiving.md) · [SQL-backed report](sandbox/disposable-report.json) |
| Staff Chat | Guidance and synthetic training. Capability status is the only candidate read for later contract approval. | The disposable fixture denied the wrong role in the correct branch, expired tokens and logged-out sessions. The history checks enforced conversation membership. Project only the capability boolean in any later adapter. Keep messages, attachments, presence, DMS and SignalR operations outside the AI pilot. [Staff Chat evidence](modules/staff-chat.md) · [SQL-backed report](sandbox/disposable-report.json) |
| Patient Registration | Guidance and synthetic training only | The search and detail procedures accept branch information without an explicit hospital or actor parameter on the traced path. Effective record-level access is unresolved. Keep patient data, lookups, documents and mutations outside the AI pilot. [Registration evidence](modules/patient-registration.md) |

## Draft walkthroughs and UI references

The references identify observed route keys, labels and components in the pinned sources. Interactive walkthrough anchors and accessibility checks belong to Phase 4. Review all exercises with synthetic inputs.

| Workflow | Draft for reviewer confirmation | Source references |
| --- | --- | --- |
| Invoice-based Stock Receiving | Open `stock-receiving` through the authorized menu. Choose a vendor and select **Invoice** in **Receiving Against**. Enter **Invoice No** and **Invoice Date**. Review the item lines and draft before any posting step. Use synthetic inventory to demonstrate **Save Draft** in a dedicated training environment. | [Registered screen](../../HIS_Frontend/src/screens/routes/index.tsx#L214) · [Invoice options](../../HIS_Frontend/src/screens/stockReceiving/types.ts#L9) · [Invoice fields](../../HIS_Frontend/src/screens/stockReceiving/index.tsx#L1323) · [Draft action](../../HIS_Frontend/src/screens/stockReceiving/index.tsx#L825) |
| Opening Staff Chat and finding a conversation | Open **Staff chat** from the authenticated shell with a synthetic account. When the current branch and role are eligible, use **Search conversations** or open **New chat** to view the **Staff directory** and **Search staff**. Demonstrate a permitted synthetic conversation and a denied synthetic role. | [Routed page](../../HIS_Frontend/src/screens/navbar/index.tsx#L62) · [Chat heading](../../HIS_Frontend/src/screens/staffChat/index.tsx#L20) · [Capability gate](../../HIS_Frontend/src/components/staffChat/index.tsx#L138) · [Directory and search controls](../../HIS_Frontend/src/components/staffChat/index.tsx#L434) |
| Finding an existing registration | Open **Patient Registration**. Demonstrate searching with the UHID field or **Search Old Patient** using synthetic fixtures. Confirm the selected fixture before proceeding with the form walkthrough. Keep exercises in a dedicated synthetic environment. | [Registered screen](../../HIS_Frontend/src/screens/routes/index.tsx#L155) · [Search and selection UI](../../HIS_Frontend/src/screens/patientRegistration/index.tsx#L46) · [UHID search control](../../HIS_Frontend/src/components/SingledrawerAndPopup/components/UhidGlobalSearch.tsx#L29) |

## Staff Chat capability read candidate

| Contract item | Verified evidence or proposed constraint |
| --- | --- |
| Route and request | `[Authorize] GET /api/Chat/getChatCapabilities` with `ChatScopeQuery` fields `branchId` and `roleId`. These values request a scope for server validation. [Controller](../../HisWebApi/Controllers/ChatController.cs#L15) · [DTO](../../HisWebApi/DTO/ChatDTO.cs#L4) |
| Response, projection and OpenAPI | The controller formats `result`, `messageType`, `message`, `data` and `errorCode`. The success projection proposed for an eventual AI adapter is the boolean `data.canUseChat`. The local OpenAPI snapshot declares the path and query parameters and omits an operation ID and response schema. [Controller formatting](../../HisWebApi/Controllers/ChatController.cs#L235) · [Response DTO](../../HisWebApi/DTO/ChatDTO.cs#L73) · [Local Swagger report](sandbox/local-report.json) |
| Authorization and effect | `ChatActor.From` derives hospital, user and session from authenticated context. `S_ChatResolveScope` resolves the requested branch and role under the current session and staff rights. The tested operation reads capability status. Verify grants and a deployed policy retest before authorizing an adapter. [Actor construction](../../HisWebApi/Models/ChatModel.cs#L11) · [Repository](../../HisWebApi/Repositories/Implementations/ChatRepository.cs#L135) · [Session cases](sandbox/disposable-report.json) |

## Acceptance decisions

| Gate | Decision to record | Accountable review role | Status |
| --- | --- | --- | --- |
| G0.2 Scope and architecture | Approve the proposal above, assign module owners and identify the pilot release. Confirm the separate Python service and HIS-controlled identity boundary. | Product, module owners and architecture | Pending |
| G0.3 Workflow and contract | Approve the three walkthrough drafts after a synthetic rehearsal. Confirm effective permissions for the capability read on the named pilot release and keep the excluded operations disabled. | Module owners, HIS API and QA | Pending |
| G0.4 Security and privacy | Approve data classification and synthetic-only access, threat dispositions and deployment isolation. Assign the Stock Receiving authorization gap and define the revocation and Redis checks required for the pilot. | Security, privacy and identity | Pending |
| G0.5 Development runtime | Approve the deterministic mock and pinned offline model runtime for development evaluation on the local host. Record the budget and confirm model provenance and licensing. Model qualification remains a Phase 2 gate. | AI QA and infrastructure | Pending |

For each decision, record the approver, role, date, release, decision and any conditions in [Development Status](../../DEVELOPMENT_STATUS.md). The staged [private benchmark evidence](model-benchmark.md) supports review of the development runtime. [Phase 0 exit checklist](implementation-plan.md#phase-0-exit-checklist) governs the transition to Phase 1.

## Phase 2 exit review for Purchase Order

The local Purchase Order candidate contains English and Hinglish versions of Order Details and Date Validation. It identifies frontend revision `2675cfbb8c77a1f635b6430540648bc6cdb22aac` and the validation that requires the Store, Vendor for supplier-based orders, and at least one Purchase Request for a new order of that type. The same source requires PO Date and checks that optional Delivery Date and Valid Date are on or after it. [Candidate manifest](../../HIS_AI_Agent/fixtures/native/purchase-order.json) · [Source validation](../../HIS_Frontend/src/screens/purchaseOrder/index.tsx#L305)

| Evidence | Status |
| --- | --- |
| Candidate release SHA-256 | `4b18219d83986bf8738f753c75710e572078528e83bbfc8be1da5f4f072e13e5` |
| Local qualification | 9 of 9 fixture cases passed. The demo confirmed an English answer and a Hinglish follow-up with citations, and denied the same question outside the granted fixture branch. [Qualification report](../../HIS_AI_Agent/.verification/phase2-demo-mxa5v78h/native-review-results.json) · [Browser transcript](../../HIS_AI_Agent/.verification/phase2-demo-mxa5v78h/phase2-demo.json) |
| Guide and privacy acceptance | Pending. The Procurement module owner and privacy reviewer verify both languages, the source revision, and the intended pilot scope. Record the decision against the release digest. |
| Independent held-out QA | Pending. AI QA supplies its own English and Hinglish questions, expected citations and denials, and approved thresholds. Record the evaluation against the exact approved release and held-out suite digests. |

Use the native evaluator’s `--review-record` option with the approved release and independently reviewed question file. It verifies both digests before inference, scores the languages separately, and reports scope failures and citation mismatches. Record the evaluation report and the accountable acceptance decision in Development Status. [Evaluator usage](../../HIS_AI_Agent/README.md#test-the-native-chatbot-with-the-private-model) · [Phase 2 and 3 acceptance criteria](implementation-plan.md#phase-16-acceptance-criteria)

## Phase 3 and 4 approval record

On 5 December 2026 the project requester approved continuing Phase 3 and the next phase, staff training. The local scope uses the checked-out HIS applications and disposable synthetic fixtures. The [development status](../../DEVELOPMENT_STATUS.md#phase-3-and-4-acceptance-recheck) records the test evidence and release decisions.

| Release decision | Accountable reviewers | Evidence to attach |
| --- | --- | --- |
| Phase 2 knowledge exit | Procurement owner, privacy and independent AI QA | Guide acceptance for the candidate digest above and the independent English and Hinglish report with its case file digest and approved thresholds. |
| Phase 3 pilot read exit | HIS integration, QA and security | Named nonproduction HIS deployment and build, Staff Chat capability API contract and approved projection, effective grants, allowed and denied responses, and role and session revocation results from that deployment. |
| Phase 4 staff training exit | Training and module owners, QA and privacy | Approved exercises and metrics, staff rehearsal results with synthetic tasks, progress and resume results, and keyboard and screen-reader evidence from the accepted pilot build. |

For each release decision, add the approver’s name and role, date, release identifier, evidence link and any conditions to [Development Status](../../DEVELOPMENT_STATUS.md). [Phase acceptance criteria](implementation-plan.md#phase-16-acceptance-criteria)

## Phase 5 candidate for review

The proposed first HIS write for review is **mark a visible Staff Chat conversation as read**. The client already sends an authenticated `POST /api/Chat/updateChatReadPosition` with the selected branch, role, conversation and observed `throughSequence`. The effect can clear unread indicators and notify the other participant. A business owner must approve the exact preview wording and permitted use. [Native client](../../HIS_Frontend/src/components/staffChat/chatApi.ts#L235) · [Controller](../../HisWebApi/Controllers/ChatController.cs#L198)

| Contract | Evidence and remaining verification |
| --- | --- |
| Authorization | The checked-in procedure checks current session and Chat rights, then locks the active conversation in the caller’s hospital and branch and resolves membership. Repeat the allowed and denied cases on the selected pilot build and use the current native actor at confirmation. [Procedure](../../HisWebApi/Database/2026-11-30_StaffChat.sql#L482) |
| Replay | A lower or equal sequence leaves the stored position unchanged. The controller publishes `ReadUpdated` when the write advances it. Verify concurrent replay and an interrupted response against the deployed procedure, including notification behavior. [Repository](../../HisWebApi/Repositories/Implementations/ChatRepository.cs#L220) · [Controller](../../HisWebApi/Controllers/ChatController.cs#L208) |
| Reconciliation | The disposable rehearsal has a scoped endpoint that returns the viewer position and latest sequence. Recovery after a simulated lost response and service restart checks the position without a second mutation. Approve this projection and verify interrupted requests and notification behavior again on the intended pilot. [Sequence projection](../../HisWebApi/Database/2026-12-07_StaffChatAiReadPosition.sql) · [Recovery test](../../HIS_AI_Agent/tests/test_staff_chat_write.py) |

The Learning Lab rehearsal uses a synthetic training acknowledgment. The Staff Chat candidate awaits Phase 4 pilot acceptance and separate business owner, HIS integration and security decisions. [Phase 5 acceptance criteria](implementation-plan.md#phase-16-acceptance-criteria)
