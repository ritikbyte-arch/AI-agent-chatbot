# API and integration contracts

**Enterprise HIS AI Platform | v0.1 | 2026-12-01 | Proposed for review**

**Accountable owner:** API lead (role to be assigned).

## 1. Proposed gateway endpoints

Proposed gateway endpoints: POST /api/ai/conversations; POST /api/ai/conversations/{id}/messages; GET /api/ai/runs/{id}; POST /api/ai/runs/{id}/approve; POST /api/ai/runs/{id}/cancel; GET /api/ai/training/courses; PUT /api/ai/training/progress. Confirm naming with HIS conventions.

## 2. Message input

Message input: text, client_request_id, page_context(feature_id, route_id, ui_version), language. Identity and tenant derive from authenticated server context, not request body. Return run_id and stream events: delta, citation, action_preview, status, error, done.

Language (10 Dec 2026): `"en"`, `"hinglish"` or `"hi"` (Hindi, Devanagari). For `"hi"` the service translates the
question to English and the answer to Hindi at its edge; `answer` is Hindi, approval previews, tool results and
follow-ups keep their exact English/HIS values, and a streamed Hindi answer sends no `delta` events (the translated text
arrives in `done`). Stored history keeps English with the Hindi in `metadata.display`; the conversation endpoint returns
the Hindi. Details: [28_Voice_Chat.md](28_Voice_Chat.md), "Hindi".

## 3. Approval input

Approval input: approval_id, confirmation; server loads stored normalized arguments and validates actor, expiry and nonce. Never accept replacement arguments at approval time.

## 4. Use existing HIS envelope for non-stream errors, including MODEL_VALIDATION_FAILED an

Use existing HIS envelope for non-stream errors, including MODEL_VALIDATION_FAILED and field errors where applicable. 401 unauthenticated, 403 denied, 409 conflict, 429 rate limit, 503 unavailable; map actual HIS conventions.

## 5. Private adapter uses typed OpenAPI clients, correlation IDs, deadlines and paginated 

Private adapter uses typed OpenAPI clients, correlation IDs, deadlines and paginated results. SSE stream via authenticated fetch or existing approved transport; no bearer tokens in URLs.

## 6. Acceptance

Acceptance: contract tests, disconnect/cancel, malformed inputs, duplicate requests, error mapping and authorization checks.

## Dependencies and approval

Read 00_README and the related architecture, security and test specifications. All examples and targets are proposed until verified against the actual HIS repository and approved by the accountable owner. Record approval and deviations in version control.

## 7. Access warm-up and logout (2026-12-11)

* `POST /_his-ai/workspace/access/warm` (service: `/internal/workspace/access/warm`), `Authorization: Bearer <HIS
  token>`, body `{"branchId": int, "roleId": int}` (extra fields rejected). Checks the role and menu with HIS now and
  keeps it in the access cache (15_Optimization.md section 10). 200 `{"ready": true, "screens": <count>}`; HIS errors as
  for chat (401/403 with the HIS code, 503 `HIS_UNAVAILABLE`). Nothing from the browser is trusted: the screens come
  from HIS.
* `POST /_his-ai/workspace/access/forget`, `Authorization: Bearer <HIS token>`, no body. Drops the cached access of
  that token only. 200 `{"forgotten": true}`. Called on logout with `keepalive`.

## 8. Changes typed into the screen (2026-12-11)

Vendor edits and (de)activation reply with UI actions that open the record in the screen's own form and type the change:
`navigate vendor-master` -> `click_button "View Vendors"` -> `search_list <name>` -> `click_row_action {match: <name>,
label: "Edit"}` -> `fill_fields {"<screen label>": "<value>"}`. The user presses **Update**; the assistant never clicks
Save, Update, Submit, Delete, Confirm (block list in `workflow_engine.sanitize_ui_actions` and `uiActionExecutor`).

* `approvalPreview.deferred: true` (new, optional): the card is a fallback. The panel shows it only when the screen
  could not be filled (`settleDeferredCard`), e.g. the row's Edit did not open; then the fill is skipped too, so the add
  form is never filled for an edit.
* `executeUiActions(..., onStep)` reports `{status: "running"|"done"|"skipped", text}` per step: the panel's pending
  line shows it live and voice chat says the main ones ("Opened rrb for editing.", "Contact Number filled.").
* After a fill with nothing left to ask, `saveWatcher.watchSaveResult` waits up to 2 min for HIS's own toast or new field
  errors and adds a note quoting it ("**Saved.** HIS says: *...*" / "**Not saved.** HIS says: *...*").

## 9. Purchase Order rows: `fill_row` (2026-12-11)

New UI action `{"type": "fill_row", "item": "<item words>", "values": {"QTY": "100", "Rate": "18.5"}}` (sanitized in
`workflow_engine.sanitize_ui_actions`: item <= 80 chars, <= 6 values of <= 20 chars, no password keys; the action list
cap is now 12 so navigate + vendor + 8 rows fit). `po_desk.py` sends, for "create PO for vendor rrb: paracetamol 100,
dolo 650 qty 50": `navigate purchase-order` -> `fill_fields {"Type": "PO By Supplier", "Vendor": "rrb"}` (only with a
vendor) -> one `fill_row` per item (max 8). No HIS call, no write tool, no approval card; the user presses **Save**.

The panel (`uiActionExecutor.fillRow`) types the item into the screen's own `Search item` box, waits for HIS's results
and picks one only when its name is exact or it is the only result. Otherwise nothing is added and a `FillIssue` with
`item: {qty}` is returned: the reply says "Several items match ..." (or "HIS has no item matching ...") and offers
buttons "Add <item> qty <n> to the PO", which the PO reader understands. The row's cells are found by their labels
("QTY for <item>", "Rate for <item>") and highlighted. Role without Purchase Order: denied reply, no actions.

## 10. Context sent to the model (2026-12-11)

`<untrusted_context>` gains `current_task`: `{"record": "rrb (ID 15)", "waiting_for": "What's the new GSTIN for rrb
(ID 15)?", "last_screen_steps": ["Open Vendor Master", "Edit rrb", "Fill GSTIN Number"]}` (each key only when known).
Assistant messages store `metadata.screen` (action labels, never typed values). Providers added: `small_talk`, and
`guard` for noise / unclear messages.

## 11. Press Save from the chat (frontend only, 2026-12-11)

`HisAiTurn.screenSave = {route, label, hinglish}` is set after a successful fill when the screen shows a plain Save /
Update / Create button; `HisAiReply` renders "Press {label}" for the latest reply. No API change: the click presses the
screen's own button, which calls the screen's existing HIS endpoint. `VendorDesk.handle(..., current_route=...)`.
