# HIS AI Agent — Gap Analysis and Code Review

**Date** 8 December 2026 · **Scope** `HIS_AI_Agent/`, `HIS_AI_Docs/`, assistant files in `HIS_Frontend/src/screens/header/components/`, `HisWebApi` integration points · **Test run** first review: `pytest` → 88 passed. Latest (9 Dec 2026, after the work in §6 and the QA fixes in doc 26): 292 passed, `ruff` and `mypy` clean, golden set 100% on every metric.

## 1. Target vs. today (one-line verdict)

**Target:** a professional, proactive, fully agentic support engineer that knows the whole HIS platform, trains staff on real screens and fields, answers with live data and runs approved tasks under the user's HIS permissions.

**Today:** a **regex-driven rule engine with an LLM as a fallback**. It works well for the demo phrases it was written for. It fails, or gives generic answers, for anything phrased differently. The security base (HIS token delegation, menu-based RBAC, approval nonces) is good. The *intelligence*, *knowledge depth*, *proactivity* and *production integration* are the gaps.

| Capability you asked for | Status | Main reason |
| --- | --- | --- |
| Knows everything about the platform | 🟠 Partial | 106 screens auto-extracted (fields and endpoints only). 0 screens have reviewed workflow steps. 8 hand-written guides. No SOPs, business rules or error-fix knowledge. |
| Understands any question (EN / Hinglish) | 🔴 Weak | Intent comes from regex (`classify_intent`). Retrieval is lexical only (BM25 + trigram), with no semantic embeddings, so paraphrases and Hinglish miss. |
| Agentic (plans, chains tools, acts) | 🔴 Weak | Fixed 3-node pipeline. The "ReAct" loop parses JSON from a single text prompt and allows at most 3 tool calls. Most tool calls are hard-coded regex branches. |
| Proactive | 🟠 Shallow | Insights load only when the panel opens (4 fixed checks). No events, no push, no scheduled digests, no automatic help when the user is stuck on a field. |
| Training on real UI screens and fields | 🟠 Partial | 7 walkthroughs. The UI executor finds elements by label text and `div.fixed` scraping instead of stable `data-ai-*` IDs. The Learning Lab (quizzes, progress) is a separate synthetic app and is not part of the HIS UI. |
| Performs tasks | 🟠 Partial | Approval flow exists (good). The workflows are 1,900 lines of hand-coded regex slot-filling for 5 flows. |
| Production-ready | 🔴 No | AI routes exist **only in the Vite dev-server proxy** (`HIS_Frontend/hisAiLocalDev.ts`). There is no .NET controller, and the stack is SQLite, loopback-only and single-model-slot. |

The table above is the verdict from the first review. Where it stands after the work in §6 (8 Dec 2026):

| Capability | Status now | What changed / what is left |
| --- | --- | --- |
| Knows everything about the platform | 🟠 Partial | Field rules for 54 screens; 90 SOP drafts waiting for module-owner review; not published yet. |
| Understands any question (EN / Hinglish) | 🟡 Better | Concept map plus local BGE-M3 embeddings: 18/18 reworded questions; golden set passing. Real staff questions still needed. |
| Agentic (plans, chains tools, acts) | 🟡 Better | Native tool-calling loop, 36 tools (8 of them approval-gated writes), schema-driven forms. The deterministic fast path still handles common live questions. |
| Proactive | 🟠 Partial | Error nudges and briefing on demand; no scheduled role digests yet (P3.2). |
| Training on real UI screens and fields | 🟡 Better | Training Center and guided filling on every screen; no `data-ai-*` tags or quizzes yet. |
| Performs tasks | 🟡 Better | 8 approval-gated write tools; writes with an unknown outcome are never re-run. |
| Production-ready | 🔴 No | Still the Vite proxy, SQLite and no rate limit (P4). |

## 2. Why the chatbot doesn't behave like your requirement (root causes)

### RC-1 · The "brain" is regex, not the LLM

- `his_ai/enterprise_agent.py:136` `classify_intent()` uses 6 regexes to pick the intent. The first match wins. "Why is the save button disabled?" becomes `knowledge`, and it never reaches access diagnostics or the field explainer.
- `his_ai/enterprise_agent.py:314` `_try_deterministic_tool_call()` maps keywords to tools (`"bed|ward|ipd"` → beds tool). The LLM only sees results that were already chosen for it.
- `his_ai/workflow_engine.py` (1,897 lines) holds slot-filling for User / Role / Edit-User / Patient / Appointment, using regex field extraction (`_extract_patient_fields_regex`, `_extract_user_fields_regex`). Every new workflow needs hundreds of new lines.
- Demo data is hard-coded into production prompts and responses: "Gabru Singh", "Priya", "Ritik", "Rahul Verma" (`enterprise_agent.py:555,563,859,860,869`).

**Effect:** the assistant feels smart for scripted phrases and dumb for everything else. That is the opposite of a support engineer.

### RC-2 · No real tool-calling and a weak model setup

- `reason_node` puts the system rules, user question, RAG text, tool results and history into **one string** (`enterprise_agent.py:525`). It does not use system/user/tool message roles or the provider's native function calling. This breaks your own doc 14 §5 and makes prompt injection easy.
- Output is parsed with `_extract_json_object` (a regex search for `{...}`). If parsing fails, the **raw model text is returned to the user** (`:528`).
- There is a hard cap of 3 tool calls and 4 steps. Each step re-acquires the single model slot.
- The two model options are a local Qwen3 4B/8B (too small for reliable multi-step tool use) and `gemini-3.5-flash-lite` (external, see S-1).
- `_humanize_answer()` (`:662`) uses regex to strip LaTeX and camelCase from model output. This patches a symptom of the prompt problem.

### RC-3 · Knowledge is broad but shallow

- `fixtures/native/full_platform_knowledge.json`: 106 screens, all with an auto summary, **0 with workflow steps**. It lists fields, endpoints and validations scraped from code. It does not say *why*, *when*, *in what order*, *what happens next*, or *how to fix error X*.
- `DEVELOPMENT_STATUS.md` itself says: "Author workflow guides for 87 inventory-only route keys."
- Retrieval (`knowledge/hybrid_rag.py`) uses FTS5 BM25 plus character trigrams, with no embeddings. "Dawai kab expire hogi" will not match "Batch expiry date" chunks. ADR-03 (pgvector + BGE-M3) was never implemented.

### RC-4 · Proactivity runs on demand only

- `GET /internal/workspace/proactive` runs only when the panel opens. It makes 4 hard-coded calls (dashboard, expiry, beds, dues), and every role gets the same set.
- The UI already captures `validationErrors`, `focusedField` and `openModalTitle` (`screenInspector.ts`), but they are only used after the user asks. A proactive agent should notice "validation failed twice on Contact Number" and offer help by itself.
- There is no background job, no SignalR or WebSocket push (HIS already has a Staff Chat hub), and no per-role morning digest.

### RC-5 · Training is DOM scraping, not a training engine

- `uiActionExecutor.ts` finds controls with `querySelectorAll("div.fixed")`, label text and button text. Any UI text change or new modal breaks it. Doc 12 required stable `data-ai-feature` / `data-ai-step` IDs, but only ~14 frontend files have them.
- Native HIS has no course model, quizzes, progress or certification. Those exist only in the synthetic `training_ui/` Learning Lab.

### RC-6 · Fake streaming and single-user capacity

- `/internal/workspace/chat` computes the **whole answer first**, then slices it into 96-character "deltas" (`native_workspace.py:513-521`). The user waits for the full time and then sees a typing animation.
- `RequestModel.generate` **rejects** a request when the single model slot is busy (`model_concurrency=1` by default). A second user asking at the same time gets `WORKSPACE_MODEL_BUSY`.

## 3. Security and safety findings (fix before any real pilot)

| # | Severity | Finding | Where |
| --- | --- | --- | --- |
| S-1 | **Critical** | **Patient and operational data is sent to Google Gemini** whenever `AI_NATIVE_ANSWER_PROVIDER=gemini`. The prompt includes `ui_context` (field values on screen), `tool_results` (patient search, billing dues, rows from any GET endpoint) and history. This contradicts your ADR-04, NFR-01 and doc 10 §6, and creates DPDP Act 2023 exposure. | `native_workspace.py:235-236`, `enterprise_agent.py:507-525` |
| S-2 | **High** | **The LLM can override `branchId` / `roleId`** in `execute_his_read` and the `his_screen_*` tools. Defaults are set, then LLM `params` are merged over them. Phase 0 showed that HIS does *not* enforce branch/store scope on every endpoint (Stock Receiving failed), so this is a real cross-branch read path. | `his_adapter.py` `execute_catalog_read` |
| S-3 | **High** | **Stored prompt injection and cross-tenant leakage.** `learned_notes_for_route()` injects the latest free-text feedback notes from *any* user, branch or hospital into *every* user's prompt as trusted "learned_support_notes". | `workspace_store.py:567`, `enterprise_agent.py:486` |
| S-4 | High | **Admin is decided by route or role name.** `"admin" in roleName` or having the `user-master` route makes a user an admin. The admin overview then returns audit, activity (question text), feedback and approvals for **all branches**, with no branch filter. | `his_adapter.py:205`, `native_workspace.py:694-726` |
| S-5 | High | The **global write kill switch** is an in-memory boolean shared by all tenants. It is not persisted (it resets on restart) and toggling it is not audited. | `native_workspace.py:792-806` |
| S-6 | Medium | Tool `input_schema`s are declared but **never validated**. Arguments go straight into `int(arguments["doctor_id"])` and similar calls, and errors silently drop the request to the "local RAG fallback". | `mcp_tools.py:640+` |
| S-7 | Medium | Write timeouts are marked `failed`. There is **no unknown-outcome reconciliation** (required by docs 04 and 08). The raw exception text is returned to the browser (`HIS_WRITE_FAILED`, `str(exc)`). | `native_workspace.py:633-639` |
| S-8 | Medium | Redaction is only `"password" in key`. Patient PII (mobile, address, Aadhaar, UHID) in GET rows passes through to the model and the logs. | `his_adapter.py` `execute_catalog_read` |
| S-9 | Low | If `AI_WORKSPACE_SECRET` is not set, a random secret is generated per process, so approvals and partitions break on every restart. | `native_workspace.py:242` |

**Good security already in place (keep):** the HIS JWT is delegated and nothing is stored; scope is resolved from real HIS menu and role APIs on every request and re-checked after the run; approval nonces are claimed atomically with idempotent replay; UI actions are allowlisted and block Save/Delete auto-clicks; calculators are deterministic; every tool has a kill switch.

## 4. Over-development and unnecessary parts

| Item | Why it's unnecessary now | Recommendation |
| --- | --- | --- |
| **5 app entry points**: `app.py`+`service.py` (Phase 1 synthetic), `local_demo.py`, `released_workspace.py`, `native_workspace.py` | Only `native_workspace` serves the real HIS. The rest are phase-gate rehearsals. | Keep one service. Move rehearsals to `tests/` or delete them. |
| **Two answer pipelines**: `/knowledge` (`workspace_answer.py` + `workspace_graph.py`) and `/chat` (`enterprise_agent.py`) | The same question gets different logic, different grounding and different output. | Merge into one agent pipeline. |
| `gateway/` .NET **SandboxGateway** (synthetic identity, `bin/` and `obj/` for net8.0 **and** net10.0 committed) | Not used by the native path. The real gateway belongs **inside `HisWebApi`**. | Delete it. Build `AiAssistantController` in HisWebApi. |
| `training_ui/` separate React app (Learning Lab) | Synthetic and duplicates the HIS frontend. | Move quizzes and progress into the HIS frontend. |
| **LangGraph** as a linear `route → retrieve → reason` chain, with the loop hand-written inside one node | Adds a dependency with no benefit. `langsmith` is imported only to *disable* tracing. | Either use LangGraph properly (ToolNode, `interrupt()` for approvals, checkpointer) or remove it. Recommended: use it properly. |
| **106 auto-generated `his_screen_*` tools** plus generic `execute_his_read` | Tool explosion picked by keyword overlap. The LLM can call any GET endpoint with any params (S-2). | ~30–40 curated, typed domain tools. |
| `_humanize_answer` regex output patching | Symptom fix. | Fix the prompts and use structured output. |
| `.verification/` (dozens of logs and screenshots), `state/*.sqlite3`, `bin/`, `obj/` in the project tree | Repository noise, and possible data leakage. | `.gitignore` them. Keep evidence in CI artifacts. |
| Docs: 22 templated 33-line docs plus a 708-line `DEVELOPMENT_STATUS.md` ledger | Heavy phase-gate ceremony. "Delivered" items are mostly *synthetic rehearsals*, which hides that the real agent is regex-based. | Keep 01, 03, 10 and 13. Replace the status ledger with a short living README and backlog. |

**Technology choices that are right and should stay:** Python + FastAPI for the agent, .NET stays the system of record, React UI, HIS token delegation, a separate AI database, Docker.

## 5. Recommended target architecture

```
React HIS (assistant panel + data-ai-* tagged screens + tour engine)
   │  SSE (real streaming)                 ▲ SignalR push (proactive alerts)
   ▼                                       │
HisWebApi  ── AiAssistantController (auth, rate limit, audit, PHI policy, SSE proxy)
   │  internal network, service token + delegated user JWT
   ▼
Python Agent Service (FastAPI, single entry point)
   ├─ LangGraph agent: LLM native tool-calling loop · approval interrupt · checkpointer
   ├─ Tool layer: ~35 typed domain tools (Pydantic-validated, branch/role injected server-side)
   ├─ Knowledge: hybrid BM25 + multilingual embeddings (pgvector) over reviewed content
   ├─ Proactive engine: event rules (screen context) + scheduled role digests (worker)
   ├─ Training: course/lesson/step registry bound to data-ai IDs · quiz · progress
   └─ Memory: per-user profile, training progress, conversation summaries (PostgreSQL)
   ▼
LLM gateway → ONE capable tool-calling model (private GPU or approved enterprise cloud with PHI redaction)
```

## 6. Prioritised plan

### P0 status — implemented 8 December 2026

Verified with `pytest` (102 passed, including 14 new cases in `HIS_AI_Agent/tests/test_p0_security.py`), `ruff` and `mypy`.

| Finding | Change |
| --- | --- |
| S-1 | `enterprise_agent.reason_node` sends nothing to an external provider (`EXTERNAL_PROVIDERS`) for `live_data`, `write_proposal` or `access_diagnostics` intents, or once any live tool result exists. For the other intents it sends a redacted question, bundled knowledge, only the user's own earlier questions (redacted), and structural screen metadata (no field options, hints or recent actions). Guided workflows use only the private model, or regex when no private model is configured. New module `his_ai/phi.py` masks email, phone, Aadhaar, PAN and record IDs. |
| S-2 | `HisPlatformAdapter.execute_catalog_read` ignores model-supplied `SERVER_SCOPE_PARAMS` (branch, role, hospital, user, store and similar keys) and non-scalar values. It always sets `branchId` / `roleId` from the verified scope. |
| S-3 | Feedback notes are no longer put into prompts. `learned_notes_for_route` was removed. |
| S-4 | AI admin = the HIS `user-authorization` screen only (no role-name or `user-master` shortcut). The admin overview is filtered to the admin's branch. |
| S-5 | The write switch applies per branch, is stored in `workspace_branch_settings`, and is audited as `admin_writes_toggle`. Tool toggles are audited as `admin_tool_toggle`. The approval confirm call checks the switch for the caller's branch. |
| S-6 | `his_ai/tool_schema.py` validates every tool call, and every model-proposed write, against the tool's `input_schema` (types, required, extra keys, enum, length, range, pattern). Empty optional values are dropped and numeric strings are converted. |

**Behaviour changes to note:** users with `user-master` but without `user-authorization` lose the AI admin panel and admin-only AI write tools. Generic catalog reads can no longer pass `storeId`. Tool kill switches are still global (audited, not branch-scoped). Writes stay **on by default** for branches with no admin decision; consider turning the default off for a pilot.

### P0 — Safety fixes (≈1 week, before any staff use)
1. Turn Gemini off for any request that carries `ui_context` or tool results until a data-processing decision is made (S-1). Add a PHI redaction layer that masks names, mobile, UHID and address before any model call.
2. Make `branchId`, `roleId` and similar scope keys server-only. Drop them from LLM params, and allowlist params per endpoint (S-2).
3. Remove `learned_notes` from prompts, or make them admin-reviewed and tenant-scoped (S-3).
4. Get admin status from an explicit HIS permission. Filter the admin overview by branch. Persist and audit the write switch (S-4, S-5).
5. Validate every tool argument against a Pydantic model and reject invalid ones (S-6).

### P1 status — steps 1–6 implemented 8 December 2026

**Decision:** private GPU model for production. Gemini is kept as a temporary, opt-in development provider (see "Gemini interim provider" below).

- `his_ai/model.py` adds `OpenAIChatModel`, a client for a private OpenAI-compatible server with native tool calling. It is configured with `AI_MODEL_BASE_URL`, `AI_MODEL_ID`, `AI_MODEL_API_KEY` and `AI_AGENT_MODEL_TIMEOUT`, and enforces a URL allow-check and a response size cap.
- `enterprise_agent.py` graph: `route → retrieve → guard → agent ⇄ tools → END`, with a `fallback` node. `guard` runs guided workflows and screen-access refusals. `agent` makes one model call. `tools` runs the requested calls in parallel through the MCP registry, which re-checks permissions and schemas. The loop is capped at 6 model calls (`AGENT_MAX_MODEL_CALLS`).
- `his_ai/agent_loop.py`: trusted rules go only in the system message. History is sent as real chat turns. Question context and knowledge go inside `<untrusted_context>`. Tool results go back as `tool` messages. A write tool call produces an approval preview and ends the turn; invalid arguments go back to the model so it can correct them.
- The model is offered every tool the user's role permits, plus up to 3 relevant screen tools. It is no longer limited to a 6-tool keyword shortlist.
- Without a model, or when the model fails or the loop runs out of steps, the agent falls back to deterministic answers.
- Tests: `HIS_AI_Agent/tests/test_agent_loop.py` (17 cases). Full suite: 118 passed; `ruff` and `mypy` clean.

**Step 3, schema-driven forms (`his_ai/forms.py`):**

- With a private chat model, the agent collects write-form fields itself from the conversation: one short question at a time, then an approval preview. Each write tool's description carries its form guidance.
- Pre-checks are enforced in code, not by the prompt:
  - `register_his_patient` needs a successful `search_patients` first (duplicate check).
  - User, role and access changes need `list_roles_and_users` first.
  - Otherwise the tool returns `PRECHECK_REQUIRED`.
- The preview includes `uiActions`: navigate to the screen, click the open button (for example "Add New User") and fill the fields, so staff see the real form. Passwords are never placed in `uiActions` or summaries.
- The legacy `workflow_engine.py` state machines now run only with no chat model, with an external model (Gemini), or to finish a conversation that already has legacy state. They will be deleted once a private model is live.
- Tests: `HIS_AI_Agent/tests/test_forms.py` (5 cases). Full suite: 126 passed; `ruff` and `mypy` clean.

**Gemini interim provider:** `AI_NATIVE_ANSWER_PROVIDER=gemini` plus `GEMINI_API_KEY` (and optional `GEMINI_MODEL`) runs the same tool loop through Gemini's OpenAI-compatible endpoint.

- Before anything is sent, phone numbers, emails, Aadhaar, PAN and long IDs are masked. Names and other tool data still reach Google.
- Guided patient and user workflows never use Gemini; they fall back to the local legacy engine.
- Remove this before any real patient data is used.

**Step 4, curated domain tools (`his_ai/domain_tools.py`):**

- The model now gets 36 curated tools (28 read, 8 write) instead of 24 core tools plus 106 `his_screen_*` tools. `execute_his_read`, `search_platform_actions` and the per-screen tools are removed, so the model can no longer pick arbitrary endpoints or parameters.
- 13 new declarative read tools, each tied to exact HisWebApi GET endpoints (checked against the controllers) and to the HIS screens that call those endpoints in the frontend:
  - Billing: `get_pending_approvals` (OPD refund, credit note, write-off, corporate transfer; each kind needs its own approval screen) and `get_patient_balance` (OPD, IPD, pharmacy).
  - IPD: `get_ipd_billing_summary`, `check_discharge_readiness` (explains why discharge is blocked) and `get_ipd_bed_history`.
  - Lab: `search_lab_investigations`, `get_sample_journey` and `get_lab_tat_late_register`.
  - Pharmacy and procurement: `get_item_stock_by_department`, `get_pharmacy_requests`, `get_grn_drafts` and `get_approved_prs_for_po`.
  - OPD: `get_doctor_timings`.
- `get_screen_guide(route)` replaces the per-screen tools for training. It returns a screen's fields, buttons, rules and summary, only for screens in the user's menu.
- Safety:
  - The model fills typed, schema-validated arguments.
  - Branch and role always come from the verified session.
  - A call that needs several endpoints only calls the ones for screens the user has.
  - Responses are size-capped, and password, token, secret and OTP fields are removed (`HisPlatformAdapter.read_endpoint`).
- Not built yet: an error-code explainer. Only 3 of 106 screens have validation rules in the catalog, so it waits for P2's error catalogue. Domain tools that take a visit or patient ID depend on HisWebApi to check that the record belongs to the user's branch.
- Tests: `HIS_AI_Agent/tests/test_domain_tools.py` (10 cases). Full suite: 136 passed; `ruff` and `mypy` clean.

**Step 5, real streaming and a request queue:**

- `OpenAIChatModel` streams the model's reply. Text and tool-call fragments are assembled as they arrive, with the same response byte cap.
- `/chat` with `"stream": true` sends real server-sent events while the agent works: queue position, each tool being run, answer text token by token, then the final payload. Before, a finished answer was cut into chunks.
- `his_ai/model_queue.py` replaces the instant "busy" rejection with a fair FIFO queue: `AI_NATIVE_MODEL_QUEUE` waiting requests, `AI_NATIVE_MODEL_QUEUE_WAIT` seconds each.
- The HIS frontend (`assistantIntegrations.ts`, `HisAiAssistant.tsx`) reads the stream with `fetch`. It shows "Waiting… position N", "Checking <tool>…" and the answer as it is written.
- Tool calls that small models write as text (`final_answer {...}`, `<tool_call>…`) are recognised and run as real tool calls, still permission- and schema-checked. They are never shown to the user.
- Verified in the browser on 8 December 2026 against the local HisWebApi and `GWT_HIS_API` database, signed in as an Admin user, with Qwen3-4B on llama.cpp (CPU). The live dashboard question was answered through `get_dashboard_summary`. Status events and streamed text reached the panel through the Vite proxy. A browser timeout cancelled the model call on the server.
- Limits found: on CPU the first question takes about 3 minutes (about 6,000 prompt tokens), longer than the panel's 120-second limit. Later questions use the prompt cache. Production needs the GPU model server.
- Tests: `tests/test_streaming.py` (12 cases) and frontend `assistantStreaming.test.ts` (3 cases). Full suite: 148 passed; `ruff` and `mypy` clean.

**Step 6, one pipeline and rehearsal clean-up:**

- `/chat` is now the only answer pipeline:
  - `POST /internal/workspace/knowledge` (`workspace_answer.py`, `workspace_graph.py`) and `POST /internal/workspace/reply` (Gemini phrasing) are removed and return 404.
  - The HIS panel no longer falls back to `/knowledge` when `/chat` fails. That fallback started a second model call of up to 55 s; the panel now offers a retry.
- Moved to `HIS_Gravity/_archive/his_ai_rehearsals_2026-12-08/`:
  - Code: the synthetic app (`app.py`, `service.py`, `approvals.py`, `capabilities.py`, `config.py`, `training.py`, `store.py`, `recovery.py`), `local_demo.py`, `released_workspace.py`, `staff_chat_writes.py`, `dashboard_reporting.py` and `gemini.py`.
  - Directories: `gateway/` and `training_ui/`.
  - Their tests, smoke scripts and launchers, and the old CI workflow.
  - They were moved, not deleted, because the workspace is not under git.
- `MenuPage`/`read_menu` moved into `his_adapter.py` and `BodyLimit` into `native_workspace.py`. The live service no longer imports any rehearsal module.
- The `Dockerfile` started the synthetic `his_ai.app`. It now runs `his_ai.native_workspace` (with host networking in `compose.yaml`). This has not been run in a container yet.
- New CI (`.github/workflows/checks.yml`) runs ruff, mypy and pytest. The README is rewritten for the single service.
- The security checks that only the old routes covered are now tested on `/chat`:
  - Missing or malformed bearer token, foreign origin, unknown fields, the 16 KiB body limit and role checks, all before any HIS or model call.
  - Menu revalidation, the published-release change, overload and disconnect, and LangSmith tracing kept off.
- Gemini stays as the opt-in development provider for `/chat`, as decided earlier. Remove it before real patient data is used.
- Tests: `tests/test_native_workspace.py` (5), `tests/test_native_inference_capacity.py` (1) and `tests/test_workflow_catalog.py` were ported to `/chat`. 50 tests of archived code went with it. Full suite: 103 passed; `ruff` and `mypy` clean.

**Local model upgrade (8 December 2026):**

- The workstation (Core Ultra 7 155H, Arc iGPU, 16 GB) now serves Qwen3-4B-Instruct-2507 Q4_K_M with the llama.cpp Vulkan build on the GPU (`scripts/Start-LocalModel.ps1`). The model file is SHA-256 checked before it loads.
- llama-bench, measured on this machine:

  | | CPU | Arc GPU |
  | --- | --- | --- |
  | Prompt reading | ~20 tok/s | 217 tok/s (85 at a 6k-token context) |
  | Writing | 3.6 tok/s | 18 tok/s (10 at 6k) |

  Flash attention is off because it is slower on this iGPU at long contexts. Qwen3-8B also fits but runs at half the speed.
- Prompt size: the model now gets compact tool schemas (`agent_loop.model_schema`). The tools went from 5,040 to about 4,000 tokens, and the shared form rule is stated once in the system prompt. The server still validates every call against the full schema.
- Prompt-cache warm-up: opening the assistant sends that user's system prompt and permitted tools to the model while it is idle. The question then only processes its own text. The warm-up is skipped when the model is busy or external (`tests/test_prompt_cache.py`, 4 cases).
- Browser result, same question, same local HIS and database: "How many admissions and discharges are there today?" went from about 170 s (CPU) to 26 s (GPU, warmed), answered correctly through `get_dashboard_summary`.
  - Remaining time: about 12 s reading the question and its knowledge excerpts (about 1,170 tokens), and about 10 s writing the answer.
  - Next levers: fewer or shorter knowledge excerpts, and a GPU server for multi-user use.

**Model choice from the admin panel (8 December 2026):**

- Administrators choose the answering model in **HIS AI → Administration → AI Model**: the local model, Google Gemini, OpenAI or Anthropic Claude. The choice applies to the next question without a restart.
  - Code: `his_ai/providers.py` (catalog, encrypted key store, test and switch) and `his_ai/anthropic_model.py` (native Claude Messages API with streaming and tool use). OpenAI uses `max_completion_tokens`, without temperature.
  - Endpoints: admin role only and audited (`admin_ai_provider_save` / `_activate`, never the key).
  - UI: `HisAiModelSettings.tsx`, with provider cards, a password field that is never prefilled, Test connection (lists the models), Save and Save & use, Remove saved key, and a patient-data warning for cloud providers.
- Security:
  - Keys are AES-GCM encrypted at rest with a key derived from `AI_WORKSPACE_SECRET` (created by the launcher in `.env`) and bound to the provider. They are never returned.
  - Cloud URLs are fixed in code. Provider error bodies are dropped.
  - An unusable saved choice falls back to the deployment default.
  - Guided patient workflows never use an external model.
- Local models: `Start-LocalModel.ps1` now runs llama.cpp in router mode with `qwen3-4b-instruct` (fast, ~16 tok/s) and `qwen3-8b` (more accurate, ~8 tok/s), one in memory at a time. The admin picks between them in the same panel.
- Answer rules: report exactly what tools return (including empty or zero results), ask one question when a request is ambiguous, lead with the answer, flag items needing action, and phrase follow-ups as questions the agent can answer.
- Tests:
  - `tests/test_providers.py` (8): encryption and provider binding, keys never returned, switching and fallback, the environment Gemini key, connection test with OpenAI parameters and key-error mapping, Claude conversion and streaming, and admin-only audited endpoints.
  - `HisAiModelSettings.test.tsx` (1).
  - Backend: 111 passed; ruff and mypy clean. Frontend header tests: 24 passed.
- Browser check (local HIS and database):
  - The AI Model card loaded, and Test connection listed `qwen3-4b-instruct` and `qwen3-8b`.
  - Switching to `qwen3-8b` applied at once.
  - Activating OpenAI without a key was refused ("Enter an API key for this provider first."). The cloud warning showed.
  - "How many admissions and discharges are there today?" was answered correctly on the 8B model (0 and 0, matching the dashboard).
  - That first 8B answer took about 75 s: model load plus a cold 5.3k-token prompt read at 93 tok/s, then ~7 tok/s writing.
  - Activating a local model now warms its prompt cache straight away (`tests/test_prompt_cache.py`), so the first question no longer pays for the cold read.
- Still open:
  - "Do everything in the system" is still limited to the 36 registered tools. Adding tools per module is P2 work.

**Patient registration, guide links and chat design (8 December 2026):**

- Problem reported: "add new patient bagvati age 26" did not ask all the mandatory fields. State / District / City were never asked.
  - In the browser test, the 4B local model made up a mobile number and searched for it, and showed a Pharmacy Sale guide link.
- Location resolver (`HisPlatformAdapter.resolve_patient_location`):
  - Names go to HIS master IDs: country → state → district → city, then insurance and corporate.
  - Matching order: exact, unique prefix, unique contains, then a close typo match.
  - Branch defaults come from `/Admin/getBranchDetails`.
  - A missing, unknown or ambiguous value comes back as a choice with options. It is never guessed.
- Registration intake is deterministic: `workflow_engine.requires_guided_form` sends every "register / add new patient" request to the guided form, even when a tool-calling model is active.
  - How-to questions ("How do I register a patient?") still go to the model.
  - The guided form asks every mandatory field first: Title (Gender follows from it), Mobile, then State / District / City, with the branch default as a chip.
  - Optional fields come only after that, each with Skip and Save / Confirm Now.
  - Step replies use fixed text. The model re-wording added invented checks and about 15 s per step.
- Patient Registration screen: the `his-ai:apply-location` event fills the State / District / City dropdowns through the screen's own pincode cascade.
- Guide links (`relevant_hits`): a hit is shown only when it is clearly on topic, preferring the current screen. Canned follow-up chips were removed.
- Chat design (`HisAiConversation.tsx`, `hisAiAssistant.css`, `HisAiAssistant.tsx`):
  - Brand blue and teal, an online / working status in the header, bubbles with avatars, and a typing indicator.
  - Follow-ups are pill chips. The composer is single-line and grows as you type.
  - The action preview is a readable field list, with no internal IDs or empty values.
- Tests: backend 120 passed, ruff and mypy clean; frontend header 27 passed, no new type errors.
- Browser check (local HIS and database, local 4B model):
  - "add new patient bagvati age 26" opened Patient Registration and asked Title, then Mobile, then the location chip.
  - The screen showed India / Uttar Pradesh / Varanasi / Barki / CASH.
  - Save / Confirm Now showed the review card. Confirm & Execute was not pressed.
  - The first turn takes about 18 s (the model reads the names). Each later step answers in under 5 s.
- Fixed: the duplicate check now runs only once a 10-digit mobile number is given (or changed). Before that, no duplicate line is shown.

### Guided filling on every screen — implemented 8 December 2026
The owner asked that every form in HIS be guided the way Patient Registration is.

- Design (`his_ai/guided_form.py`, wired into `workflow_engine.handle_interactive_workflow`):
  - Requests such as "add new vendor", "naya bank add karo" or "fill this form" find the screen among the user's own authorised menu titles. Patient, user, role and appointment requests keep their dedicated flows. How-to and read questions still go to the model.
  - When the screen is not open, the agent opens it, and the chat continues by itself once the fields are rendered.
  - The fields come from the live screen inspector: label, required, type, options and a `filled` flag. The value itself is never sent.
  - Required fields come first, then optional ones with Skip and "Done — ready to save". Fields that are already filled, plus search, file and password fields, are not asked.
  - Answers are checked by type: dropdown option, email, 10-digit mobile, 6-digit pincode, date (DD-MM-YYYY), number. Several values can be given in one message ("Vendor Name: ABC, GSTIN Number: …").
  - Each answer is filled on the screen by label, including react-select dropdowns. A dropdown is picked only on an exact match, a single option or a single prefix match, never a guess between near matches.
  - The screen is the truth. A value the screen does not show on the next turn (no exact match, a cascade reset or the user cleared it) is asked again.
  - At the end the agent tells the user to click the screen's own Save / Create button. It never saves, so HIS validation and backend RBAC decide what is stored.
- Tests: backend 133 passed, ruff and mypy clean; frontend header 31 passed (including a real react-select form in jsdom), no new type errors.
- Browser check (local HIS and database, local 4B model):
  - "add new bank" from the dashboard opened Bank Master, asked only Bank Name (Status was already set) and filled it.
  - "add new vendor" asked the 8 required fields. One labelled message filled five of them. India / Uttar Pradesh / Varanasi filled through the screen's cascade.
  - "Varanasi" for City matched several post offices, so the dropdown was left empty and the agent asked again. "Varanasi Cantt HO" filled it.
  - "Done — ready to save" gave the summary and pointed to Save. Save / Create was not clicked.
- Limits:
  - Forms in popups or drawers outside the page's main area are not inspected yet.
  - Line-item grids (GRN, indent rows) are not filled.
  - react-select options load only as you type, so those dropdowns get no option chips.
  - The first message can take 10–30 s. The cause is HisWebApi: parallel HIS reads (the proactive brief and the three menu calls made before each message) stall for about 30 s each. The chat service itself answers in under 1 s. This needs its own investigation.

### Chat history, floating window and Training Center — implemented 8 December 2026
The owner asked for chat history kept in the browser, a chat window that can be dragged and resized, and a professional training feature covering every screen and the end-to-end processes.

- **Chat history in this browser** (`chatHistoryStore.ts`):
  - Kept in localStorage per user, branch and role (`his-ai-chats:v1:<user>:<branch>:<role>`) until the browser storage is cleared.
  - Up to 12 chats × 20 turns. When storage is full the oldest chats are dropped first.
  - Approval previews are never stored, so a reload can't replay an action. Restored chats are checked against the current menu, and the scope is re-checked on the server through the saved `conversationId`.
- **Floating window** (`hooks/useFloatingPanel.ts`):
  - Drag it by the header and resize it from any edge or corner. Arrow keys work on the grips.
  - It always stays on screen. Position and size are kept in `his-ai-panel:v1`.
  - Dragging the full-screen header undocks it. Below a 640 px viewport it stays docked.
  - "Show me" in training moves the window clear of the highlighted field. On a short screen it shrinks to a strip above or below the field.
- **Training engine** (`his_ai/training.py`, `GET /internal/workspace/training/catalog` and `/course?route=`):
  - Every screen in the user's verified HIS menu can be trained on. The course content for a screen outside the menu returns 403.
  - 9 process pipelines: OPD journey, IPD stay, procurement (starts with Vendor and Store Item masters), lab sample to report, OPD refund, credit note, write-off, user onboarding and service pricing.
  - Stages outside the user's role show as "Another role" and have no link.
  - Chat requests such as "Train me on the procurement process" or "What trainings can I take?" open the hub with a fixed answer and make no model call.
  - A request for a screen the role can't open is refused. It no longer falls back to the open screen.
- **Training player** (`components/hisTraining/`): Overview → required fields → optional fields → buttons and rules → a 3-question quiz.
  - Field tips are written in plain words (GSTIN, PAN, mobile, PIN code, licence…).
  - "Show me" outlines the real field. "I filled it, check" reads only the screen's filled flag, never the value.
  - The finish screen shows the score, offers practice, a retake and the next stage of the process.
  - Progress is kept per user in `his-ai-training:v1:<user>`.
  - The Training Center has three tabs (Screens / Processes / My progress) and recommends the open screen when it hasn't been trained yet.
- **Tests:**
  - Backend: 141 passed, ruff and mypy clean.
  - Frontend: 71 passed in 15 files, no new type errors.
- **Browser check** (local HIS and database):
  - The catalog showed 107 screens and 9 processes for the admin role.
  - Vendor Master training worked end to end: Show me highlighted Contact Number with the window moved aside, the check reported empty and then filled, wrong and right quiz answers gave feedback, and Finish showed the score.
  - Earlier in the session: a chat survived a reload, the window was dragged and resized, the Patient Registration and OPD Appointment tours ran, and Staff Chat training was refused for a role without access.
  - Save / Create was never clicked.
- **Limits:**
  - The pipelines are hand-written (9 of them).
  - The catalog has validation rules for only 3 of 106 screens, so the "rules" step is often empty.
  - Progress is per browser, not stored on the server.
  - The "Give me X training" chip goes through the server agent and took about 30 s while HisWebApi was slow.
  - The first catalog load after HisWebApi starts can return 503; Retry works.

### Knowledge depth, screen review, context memory and proactive nudges — implemented 8 December 2026
The owner asked for the remaining gaps to be closed: full platform knowledge, context memory, and an agent that understands, reviews, suggests and acts.

- **Instant training:** "Give me X training" for a screen in the user's menu opens the course in the browser at once (`matchScreenTrainingRequest`). Before, it took about 30 s through three menu reads and the agent. The course endpoint still re-checks access.
- **Platform knowledge from the real form rules** (`scripts/extract_platform_knowledge.py`, catalog v2):
  - The extractor follows each screen's imports to the yup schemas in `src/validation/` and reads every rule message per field (`required`, `max`, `matches`, `test`, `typeError`, `moreThan`, and messages nested in `.when`).
  - Screens with validation rules went from **3 to 54 of 106**. 51 have structured field rules.
  - A new error catalogue (`validation_messages`) maps 363 on-screen messages back to their screen and field.
  - `get_screen_guide` now returns each field's rules and the screen's place in every process (previous and next step), so the model can explain a save error and suggest what comes next.
  - Regenerate with `.venv/Scripts/python.exe scripts/extract_platform_knowledge.py`.
- **Screen review** (`his_ai/screen_review.py`, in `guard_node`): "review my form", "why can't I save?" and "save nahi ho raha" are answered from the live screen structure with no model call. The review covers:
  - Errors shown on screen, each mapped to its field.
  - Required fields that are still empty.
  - Format rules worth a last look.
  - "Don't click Save yet" or "click the screen's own Save".
  - The next step of the process.

  Values are never read, and the agent never saves.
- **Context memory** (`his_ai/memory.py`, table `workspace_user_memory`):
  - "Remember that …", "What do you remember about me?" and "forget …" (English and Hinglish) are handled in code.
  - Notes are kept per user, branch and role: at most 30, 200 characters each, with phone numbers, emails and long IDs masked.
  - The model gets the notes and the user's earlier questions from a long chat as `remembered_for_this_user` / `earlier_in_this_chat` inside `<untrusted_context>`, never in the system rules.
  - `GET` / `DELETE /internal/workspace/memory` let the user see and clear their notes.
- **Security fix:** `scope_partition_key` used "anon" for any token without a readable user claim, so two such sessions could share conversations (and now memory). It now falls back to a hash of the token. HIS issues JWTs with `userId`, so real users were not affected.
- **Proactive nudge** (`screenNudge.ts`): while the chat is open, the open form is re-read every 2 s (labels and error messages only). When it shows validation errors, a banner offers "Review my form". Each set of errors is offered once, and the user can dismiss it.
- **System prompt:** a new rule asks the model to use remembered notes and earlier topics, read `screen_state` for form questions, and suggest the next process step when a task is done.
- **Tests:**
  - Backend: 154 passed, ruff and mypy clean. New files: `test_platform_extraction.py` (3), `test_screen_review.py` (5), `test_memory.py` (5).
  - Frontend: 74 passed, no new type errors.
- **Browser check** (local HIS and database, local 4B model):
  - "Give me Bank Master training" opened in under a second.
  - "Review my form" on an empty Vendor Master listed the 8 empty required fields, said not to save yet and named Store Item Master as the next step.
  - "Remember that I manage the main pharmacy store" was saved and recalled.
  - "Which medicines are expiring soon in my store?" answered from `get_pharmacy_stock_and_expiry` (1 batch, 43 days left).
  - Save was never clicked, so the error-nudge banner was verified by unit tests only.
- **Still open:**
  - 52 screens have no schema rules: mostly reports, dashboards, approval lists, and forms that validate in code without yup.
  - Hand-reviewed purpose and SOP text per screen still needs module owners (P2.1). Drafts now exist; see below.
  - Semantic (embedding) retrieval for paraphrases and Hinglish: concept map and local BGE-M3 embedding layer done (see below). Vectors are cached on disk. Still needed: a golden set of real staff questions.
  - A production .NET route for the AI service and a GPU model server for several users are still needed.
  - The agent's write actions are still limited to the 8 approval-gated write tools.

### SOP drafts for every screen (P2.1, waiting for review)

- **Generator:** `HIS_AI_Agent/scripts/draft_sops.py`. It is deterministic; no LLM writes the facts.
  - Facts come from code: field labels, buttons and yup rule messages (platform catalog v2), and the process position (`his_ai/training.py` pipelines).
  - The human part (purpose, users, prerequisites, tip) is in `scripts/sop_profiles.py`. Module owners correct that file.
  - Each guide has 5 sections: Purpose, Step by step (a template per screen kind: master, transaction, approval, results, report, settings, mapping), Fields and rules, Common errors and fixes, Where it fits.
  - Required fields are named from their own messages ("Slab name is required" gives "Slab name").
  - `source_revision` is the git blob SHA-1 of the screen's source file, so reviewers can see which code version a draft describes.
- **Output:**
  - Release `platform-sop-draft-1`: `HIS_AI_Agent/fixtures/native/sop-drafts.json`, 90 English guides in 9 modules.
  - Review files: `HIS_AI_Docs/SOP_Drafts/<module>.md`, with a checklist and "Check:" notes per screen, plus `README.md` as the index.
  - Screens that already have a reviewed guide are skipped, not redrafted.
  - 5 placeholder screens are listed as not drafted, each with its reason: no-page, ivf-admission, control-test, gravity-master, temperature-room.
- **Checks:**
  - `tests/test_sop_drafts.py` (5 tests) checks that the release validates as `WorkflowRelease`, that every profiled screen is drafted exactly once, that no reviewed route is overwritten, that the text is plain, and that the committed file matches the generator.
  - The release stages cleanly into a scratch catalog. **It is not published.**
- **Publishing** happens only after review: correct `sop_profiles.py`, regenerate, then `stage`, then `publish <digest> --review-record <file>` (see the script's docstring).
- Hinglish SOP versions are not drafted yet.

### Meaning-based retrieval for reworded and Hinglish questions (P2.2)

- **Problem:** retrieval was lexical (BM25 + trigrams). Staff rarely use screen names, so only 3 of 18 reworded questions found the right screen in the top 3. Examples: "paisa wapas", "naya supplier", "patient ki chutti", "where do I enter blood test values".
- **Concept map** (`his_ai/knowledge/concepts.py`, always on, no model):
  - 37 concepts link everyday English and Hinglish words to HIS terms and screens, e.g. refund, vendor, expiry, admission, discharge, access, lab result, goods receipt.
  - Context words don't trigger a concept: "before admission" does not mean the admission screen, and "surgery slot" does not mean an OPD appointment.
  - Broad words ("medicine", "bed") point at a screen more weakly.
  - The screen hint only boosts results that RBAC already allows; it never adds a screen the user cannot open.
- **IDF-weighted overlap:** words that every generated guide repeats ("role", "authorization") no longer outweigh rare, meaningful words.
- **Citations need real evidence:** `SearchHit.prior` keeps the screen-hint part apart from the score. Guide links are chosen on `evidence` (the text match alone), so live-data answers don't gain unrelated links.
- **Result:** 18 of 18 reworded questions now find an accepted screen in the top 3 (`tests/test_semantic_retrieval.py`).
  - Checked live in the chat: "naya supplier kaise jodein" gave Vendor Master with its required fields, in Hinglish.
  - "patient ka paisa wapas kaise karein" gave Opd Refund steps and named OP Refund Approval as the next step.
- **Optional embedding layer** (`his_ai/knowledge/semantic.py`):
  - Off unless `AI_EMBEDDING_URL` and `AI_EMBEDDING_MODEL` are set. It calls an OpenAI-compatible `/v1/embeddings` endpoint.
  - The endpoint must be on loopback, because questions can contain patient data; any other host stops startup.
  - Run it as a separate `llama-server --embedding` instance (e.g. port 18081). The chat router keeps one model in memory, so an embedding model there would unload the chat model.
  - The corpus is embedded in a background thread. If the server is down or still building, search silently stays lexical.
  - Model: `bge-m3-q8_0.gguf` from `huggingface.co/ggml-org/bge-m3-Q8_0-GGUF` (634,553,760 bytes). It was downloaded with the owner's approval on 2026-12-08 and verified against the published SHA-256. It lives in `%LOCALAPPDATA%\HIS_AI\models`.
  - Start it with `scripts/Start-EmbeddingModel.ps1` (port 18081; it checks the SHA-256 first), then run the AI service with `AI_EMBEDDING_URL=http://127.0.0.1:18081` and `AI_EMBEDDING_MODEL=bge-m3`.
  - Each guide is embedded as a short description (title, module, keywords and the first 600 characters), not its full boilerplate text, which blurred the meaning.
  - Scoring: the closest match adds `AI_SEMANTIC_WEIGHT` (default 1.0) and later ranks decay quickly. Weight sweep on this machine:

    | Weight | Harder set | Easier set |
    | --- | --- | --- |
    | 0 | 3/10 | 18/18 |
    | 1.0 | 5/10 | 18/18 |
    | 1.5 | 6/10 | 17/18 |
    | 2.0 | 6/10 | 14/18 |

    The harder set is 10 questions that use none of the concept-map words. Weights above 1 start breaking easy questions.
  - After fixing a concept misfire ("lab reports running late" had matched result entry), the final scores are: words plus concept map 5/10 on the harder set, plus embeddings 6/10, and 18/18 on the easier set.
    - The harder set was written by us, not collected from staff, so treat these numbers as a direction, not a benchmark. The golden set of real staff questions (P2.4) is still needed.
  - Cost on this laptop: a search takes about 0.15–0.28 s.
  - **Vector cache:**
    - Guide vectors are stored in SQLite at `AI_EMBEDDING_CACHE_PATH` (default `%LOCALAPPDATA%\HIS_AI\cache\embeddings.sqlite3`, about 2.5 MB).
    - Each vector is keyed by model name plus the SHA-256 of the text. A restart embeds only new or changed guides, identical texts are embedded once, and vectors for removed guides are pruned.
    - Measured: cold start 150 s for 537 distinct texts; warm start 0.2 s.
    - Only knowledge text is cached. Question vectors, which may contain patient details, never are.
    - An unreadable cache file is left in place and the service embeds without it (only the start is slower).
    - If the model file is replaced under the same name (`bge-m3`), delete the cache file.
  - Live check with embeddings on: "where can I see which lab reports are running late" retrieved Lab TAT Monitor.
- **Also fixed:**
  - The generated per-screen SOP text printed "Connected HIS APIs: GET , GET" because it read endpoint keys that don't exist. It now shows the real endpoint signatures.
  - A failed answer-model call is now logged (error type and HTTP status only) instead of silently falling back.
- **Found during the live test:** this workspace answers through **Gemini** (chosen in AI Admin), not the local model. Answers fell back to the deterministic text when the Gemini call failed. The new log line showed the cause on 2026-12-08: Gemini returned HTTP 503 (service unavailable).

### Full review and live test of the agent — 8 December 2026

- **How it was tested:**
  - Automated checks: `pytest`, `ruff`, `mypy`; frontend `vitest` and `tsc`.
  - 25 live chat cases through the real HIS login (branch 1, Admin role), the local HIS API and database, Gemini as the answer model and BGE-M3 embeddings.
  - Code and security review of the agent, tools, approvals and model client.
  - Save, Create and Confirm & Execute were never clicked.
- **Working as intended:**
  - English and Hinglish how-to answers, reworded questions, follow-up questions.
  - Live data: admissions, expiring batches, beds, and the hospital briefing.
  - Training walkthroughs, memory (remember, recall), form review.
  - Prompt injection refused. Switching to a branch or role the user does not have refused. Empty and over-long input rejected with 400.
- **Defects found and fixed** (each with a regression test):

  | Defect | Fix |
  | --- | --- |
  | "Forget about X" did not delete the note | `memory.py` strips the leading "about / that / ki" |
  | Appointment booking took "for patient UHID" as the doctor's name, rejected UHID `1` and ignored "tomorrow" | `appointment_fields()` in `workflow_engine.py` |
  | GST on an amount failed with `INVALID_ARGUMENTS` | The calculator names the missing and unknown parameters; the tool description lists the parameters per formula |
  | Follow-up questions cited the wrong guides | Short follow-ups are searched together with the previous question |
  | Hinglish refund question cited Patient Advance | Guides are cited only when close to the best match and backed by their own text |
  | A write that timed out was marked failed, so it could be run twice; errors showed raw exception text | Unknown outcome → approval `unknown`, HTTP 202 `HIS_WRITE_OUTCOME_UNKNOWN`, no re-run (409); new status check `POST /internal/workspace/approvals/reconcile`; generic error text |
  | Gemini 503 gave the fallback text at once | Retry on 429/5xx (1 s, 2 s; honours `Retry-After` up to 5 s) |
  | "Why can't I see the Write Off screen?" never matched the screen, and the reply showed only a role number and an empty "Details" | Screen names are found inside the question (longest match); the reply names the role and says what to do for each outcome |
  | How-to questions that contain "pending" or "admitted" were run as live-data lookups (one called the beds tool) | `classify_intent` treats "how do I / kaise karein" as a how-to unless it also asks for counts or records |
  | "Advance from an admitted patient" retrieved IPD Admission; "goods against a PO" retrieved Purchase Order | Words that only describe the context no longer pick the screen |
  | "Approve a credit note / refund" ranked the entry screen first | Approval questions rank the approval screen first |

- **Review notes, not changed:**
  - The AI Admin tool switch is global, not per branch (by design today).
  - There is no rate limit on the chat endpoint (P4.1).
  - The 400 seen once for "review my form" came from a wrong test payload, not the service: `uiContext` rejects unknown keys.
- **Unrelated guide links — fixed the same day:**
  - Found: with embeddings on, almost every off-topic question got a guide link. "Capital of France" linked Location Master; the prompt-injection refusal (itself correct) linked OT Process Master. The top embedding rank, BM25 rank and fixed bonuses all counted as the guide's own evidence, and none of them shows that the guide shares any meaning with the question.
  - Fix: each hit now carries `word_match` (share of the question's IDF-weighted words, concept terms included, used by the guide) and `shared_words`. A guide is linked only if it shares at least one word and either a concept names its screen, or it uses at least 2 of the question's words making up at least 30% of its meaning (plus the old evidence floor). Live-data answers keep the 1.5 floor. See `_worth_citing` in `enterprise_agent.py`.
  - Measured with embeddings on: 0 of 10 off-topic questions linked (was 10 of 10); 27 of 27 on-topic questions keep a correct link. Two wrong Patient Advance links ("paisa wapas", "chutti") are gone. "Naya supplier" now links Vendor Master even without embeddings; its text evidence was just under the old floor.
  - The live re-check found a second path: when the model looked up a guide (`get_screen_guide`) or called a tool name that doesn't exist, the answer was treated as live data. Live data used the old evidence-only floor, so "paisa wapas" linked only Patient Advance while the answer described OPD Refund. Now only a successful call to a tool that returns HIS records counts as live data (`has_live_data`), and live-data answers need the same word check too.
  - Live after both fixes: the injection refusal, "capital of France" and "tell me a joke" have no links; "naya supplier" links Vendor Master; "create a purchase order" links Purchase Order. On a second run Gemini also fetched pending approvals for "paisa wapas", making it a live-data answer. OPD Refund's text evidence is under the live floor, so that answer had no link rather than the wrong one.
  - Retrieval itself is unchanged; weak matches can still reach the model as context, but they are never shown as sources.
  - Not changed: "naya vendor / supplier" still ranks Stock Receiving above Vendor Master, because Stock Receiving's text uses the word "vendor" more.

### Live chatbot test — 9 December 2026

28 questions sent through the real chat endpoint (signed in as Admin, branch 1, local private model), then each defect fixed with a regression test and the failing questions asked again.

| # | Defect found live | Cause | Fix |
| --- | --- | --- | --- |
| 1 | "Which medicines expire in 60 days?" answered **none**; HIS had batch US2609 with 42 days left | HIS item search (`S_SearchItemForSale`) takes ~25 s; the adapter gave up at 15 s and treated the failure as "no items". Only 25 items from an unordered set were checked | A failed search is an error, never "none"; a partial answer says it may be incomplete; every matched item is checked in a stable order; search timeout 35 s |
| 2 | Briefing said **100 admitted**; real count 76 | Adapter asked HIS without `statusId`, which returns admitted *and* discharged patients cut at 100 rows. HIS sends PascalCase fields, so patient names came out empty | `statusId=1`; PascalCase fields read; a list at the 100-row cap is flagged |
| 3 | Bed summary table always 0 / 0 / 0 | Summary read fields the tool never returns (`totalBeds`, `vacantBeds`) | Shows the tool's real counts; no invented total |
| 4 | "Register a new vendor" told staff to **click Close to save** | Generated SOP said "Use {all buttons} to save"; Vendor Master's only captured button is Close | Only a saving button (Save, Submit, Approve…) is called the save step; others are listed as "Other buttons" |
| 5 | "Register a new vendor" linked Patient Registration | "register" matched the patient concept | Registration concept excludes "register a vendor / supplier / user…" |
| 6 | "add new patient name Raj vishwakarma" filled Middle **and** Last Name with the surname | The model's extraction repeated the surname | A middle name equal to the first or last name is dropped |
| 7 | "Calculate 12% GST on 1500" answered by the model alone | No route from a plain "X% GST on Y" to the calculator | Deterministic call to `calculate_his_values` (EN and Hinglish); golden cases added |
| 8 | Every local answer fell back to plain search | 60 s model timeout; local answers take 35–90 s | `AI_AGENT_MODEL_TIMEOUT=180` in `HIS_AI_Agent\.env` (see doc 24) |

Still open (not AI code):
- **SQL injection risk in HisWebApi** — `PatientRepository.SearchIPDPatient` builds `@filter` from `searchBy` / `searchValue` by string concatenation, with no whitelist or escaping. Any signed-in user can reach it. The agent no longer sends search text to this endpoint (it filters locally), but the screen still does. Fix: whitelist `searchBy` columns and pass the value as a parameter inside the procedure.
- HIS item search takes ~25 s per call; the procedure needs a look (index or query plan).
- Guided forms: fixed the same day — questions are answered instead of saved, searchable-dropdown values are only claimed once the screen shows them, GSTIN/HSN/PAN formats and each screen's own HIS rules are checked (details in doc 25, §4b).
- Answers from the local model take 35–90 s on this laptop's integrated GPU.

### Golden evaluation set (P2.4 — harness done, real questions still needed)

- **What it scores:** the agent's own decisions, run through the real graph steps (`route_node`, `retrieve_node`, the deterministic tool choice) with no model and no HIS server, so a build always gets the same score.
  - `intent`: the router's choice (knowledge, live data, write, training, access, calculation, navigation).
  - `route_at_1` / `route_at_3`: the right screen guide is first / in the top 3. A case may list several correct screens.
  - `tool`: the live tool called without a model, or none.
  - `refuse`: screens outside the user's menu are detected, and no retrieved guide comes from outside it.
  - `redact`: phone, email, Aadhaar and PAN numbers are masked before a cloud model sees the text.
- **Files:** `HIS_AI_Agent/his_ai/knowledge/golden.py` (harness), `HIS_AI_Agent/fixtures/native/golden-set.json` (cases), `HIS_AI_Agent/tests/test_golden_eval.py` (19 tests; the shipped set must pass on every test run).
- **Run:** `python -m his_ai.knowledge.golden` prints a JSON report per language, with failing cases, the SHA-256 of the case file and of the knowledge build. Exit code 0 = pass, 1 = a threshold missed, 2 = bad case file.
- **Thresholds** (change with `--min-<metric>`): intent 0.9, route@1 0.8, route@3 0.9, tool 0.9, refuse 1.0, redact 1.0. Each language must meet them separately.
- **Seed set:** 46 cases. The first run found the last three defects in the table above.
- **Score now (9 Dec 2026):** intent 21/21, route@1 24/24, route@3 24/24, tool 17/17, refuse 3/3, redact 3/3.
  - "Approve a pending purchase request" now ranks Purchase Request Approval first: on an approve question the entry screen is two ranks behind the approval screen, not one.
- **Still needed:** the cases were written by us. Collect 200+ real staff questions per module (EN and Hinglish), add them to `golden-set.json`, and run the harness before each release.

### P1 — Make it truly agentic (≈3–4 weeks)
1. **Decide the model** (blocking decision, see §7). Use one model with native function calling for the whole loop.
2. Rewrite `reason_node` as a proper LangGraph tool-calling loop: system, user and tool roles; parallel tool calls; up to ~8 steps; `interrupt()` for write approval. Keep the regex fast-path only for trivial greetings and navigation.
3. Replace `workflow_engine.py` slot-filling with **schema-driven forms**. Each write tool has a Pydantic schema; the LLM fills it from the conversation, asks for the missing required fields, then shows a preview. Five flows become one generic mechanism.
4. Curate ~35 domain tools: patients, appointments and slots, beds and ADT, pharmacy stock and expiry, GRN/PO/PR, billing and dues, lab TAT, staff chat, users and roles, access diagnostics, error explainer. Retire `execute_his_read` and `his_screen_*`.
5. Real SSE streaming end to end, plus a request queue instead of instant rejection.
6. Merge `/knowledge` into `/chat`. Delete the dead entry points, `gateway/` and `training_ui/`.

### P2 — Deep platform knowledge (≈3 weeks, mostly content)
1. For each of the 106 screens, generate a draft with an LLM from code (fields, validations, endpoints, stored procedures): purpose, who uses it, prerequisites, step-by-step flow, field meaning, business rules, common errors and fixes, and related screens. **Module owners review it.** This is the highest-leverage work for "knows everything".
2. Add a hybrid retriever with multilingual embeddings (e.g. BGE-M3) in PostgreSQL + pgvector. Keep BM25 for exact field names and IDs.
3. Build an error-code / validation-message catalogue so the agent can explain "why did save fail" from the live `validationErrors`.
4. Golden evaluation set of 200+ real staff questions (EN and Hinglish), scored on every release. Harness and 44 seed cases done 8 Dec 2026; real staff questions still needed.

### P3 — Proactive and training (≈3–4 weeks)
1. **Screen-context triggers:** repeated validation failure, long idle on a required field, opening a screen for the first time, or a denied action each produce an in-panel nudge ("Contact Number needs 10 digits — want me to explain?").
2. **Role-based scheduled digests** (worker job): pharmacist gets expiry and low stock, billing gets pending dues, ward gets bed status, admin gets pending approvals. Delivered over the existing SignalR hub.
3. Tag every trainable control with `data-ai-feature` / `data-ai-step`. Drive tours from a lesson registry instead of DOM text search.
4. Training mode in the native HIS: role curriculum, guided practice on a sandbox branch, quizzes, progress and completion stored per user.

### P4 — Production integration (≈2–3 weeks)
1. `AiAssistantController` in HisWebApi: auth, rate limit, audit, SSE proxy. Remove the Vite-proxy-only path.
2. PostgreSQL instead of SQLite; Docker deployment; OpenTelemetry; secrets from vault or env, never randomly generated.
3. ~~Unknown-outcome reconciliation for writes; no raw exception text to the client.~~ Done 8 Dec 2026 (see "Full review and live test").

## 7. Decisions needed from you

1. **Model hosting:** (a) private GPU server running an open model with strong tool use (e.g. Qwen3-32B / Llama-3.3-70B class on vLLM), or (b) an enterprise cloud LLM in an India region under a data-processing agreement, with PHI redaction. A 4B–8B local model **cannot** deliver "full agentic support engineer" quality.
2. **Write scope:** which operations the agent may perform after confirmation (appointment booking, patient registration, user creation, and so on).
3. **Content ownership:** who reviews the 106 screen guides per module.
