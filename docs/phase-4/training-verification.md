# HIS training verification

Phase 4 adds a separate React training workspace. The module registry contains versioned synthetic exercises for Staff Chat, Stock Receiving and Patient Registration. Each course has a practice action and a quiz. The gateway delegates the fixture tenant and role before the agent lists courses or records progress. [Training requirements](../12_Training_Engine.md) · [Development status](../../DEVELOPMENT_STATUS.md)

## In-app Patient Registration

Ask **Give Patient Registration training** in the signed-in HIS assistant. The workspace uses the authorized route before starting the eight-step walkthrough. The browser highlights versioned form anchors, scrolls to the relevant controls and can expand Other Details when requested. It explains Create and Update as review steps. The practice panel uses sample input and the existing validation rules without sending a patient request. Course progress stays in the current assistant session.

The browser test checks the unavailable-screen case, redacts the visible sample patient identifier, validates the walkthrough and confirms that practice leaves the actual registration form untouched. Native signup, patient lookup, document upload and registration submission are outside the training workflow. [Browser evidence](../../HIS_AI_Agent/.verification/registration-training-mx8wbcxj/stack.log)

## Staff Chat and Stock Receiving in HIS

Ask **Give me Staff Chat training** or **Give me Stock Receiving training** in the signed-in assistant. These courses reuse the same versioned walkthrough with route checks and scoped highlights. Staff Chat covers its conversation and staff search modes. Stock Receiving covers the New GRN view, vendor and invoice details, item entry, and the distinction between Save Draft and Post. The knowledge checks run in the assistant panel. The browser test confirmed that both courses completed without a message, receipt lookup or business write. [Pilot course browser verification](../../HIS_AI_Agent/.verification/pilot-training-acceptance-mx8xydzi/stack.log)

| Control | Implementation |
| --- | --- |
| Exercise isolation | Course listing and progress use the dedicated AI SQLite store. The workspace forwards the explicit training and guide conversation routes over loopback. Training has no dependency on the HIS adapter, MCP credentials or transactional database. |
| Versioned anchors | The client checks the course's feature, route, UI revision and expected step against its local allowlists. An unknown anchor or stale UI revision displays fallback text and prevents submission. |
| Resume and submission | Progress is scoped to tenant, actor, course and course revision. The API enforces event order and correct quiz responses. The request ID and fingerprint prevent duplicate progress on replay. |
| Accessibility | The workspace provides keyboard input, focus on the active course heading, a labelled progress indicator and a live region for status. The synthetic browser checks cover keyboard progression and an automated accessibility scan. |

## AI guide in the local workspace

The **AI guide** view offers questions in English and Hinglish for workflow contexts from the learner's eligible courses. The gateway verifies the fixture session and the agent resolves each question independently against its scoped knowledge catalog. The last 12 completed turns, including workflow, language and citations, are held in memory while the guide view stays open. Starting a new conversation, leaving the guide or ending the session clears the visible history. Leaving the guide or ending the session also cancels an in-flight request.

The browser verifier covers cited answers, workflow and language switches, the 12-turn limit, conversation reset, separation of previous questions from new requests, a restricted question, incomplete streams, stopping a request, revocation, and the mobile layout and accessibility scan. [Run the local demo](../../HIS_AI_Agent/README.md#try-the-local-demo)

## Pilot rehearsal pending

Have the training owner approve the exercises, fixture accounts and measures for the named pilot release. Start with an exercise the participant's HIS role already permits. Use only synthetic tasks and records. [Phase acceptance table](../phase-0/implementation-plan.md#phase-16-acceptance-criteria)

1. For Patient Registration, ask the learner to start the walkthrough, use **Show on page**, and complete the sample form in the practice panel. Record whether they can reach and explain a required field without submitting the registration form.
2. For Staff Chat, ask the learner to identify the search mode for an existing conversation and answer the walkthrough quiz. In the Learning Lab, pause after the practice step, reopen the course with the same synthetic learner, and confirm that the saved step resumes. In the native walkthrough, use **Resume walkthrough** after showing a control on the page.
3. Include a keyboard-only participant and a screen-reader session. Check that the active step, instructions and quiz feedback can be reached and understood. Record any control that loses focus, lacks a usable label, or fails to announce a status change.

Record the pilot build, synthetic participant and task labels, completion, first-answer accuracy, retries, help requests and elapsed time before and after standardized instruction. Attach the results and the training owner's decision to [Development Status](../../DEVELOPMENT_STATUS.md#phase-3-and-4-acceptance-recheck).
