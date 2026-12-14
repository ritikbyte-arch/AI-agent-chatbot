# How the HIS AI assistant works, A to Z, and an honest review

Written 2026-12-12 from the code as it is today (backend `HIS_AI_Agent/his_ai`, panel
`HIS_Frontend/src/screens/header/components`). Simple language first, code second.

---

## 1. The whole thing in one picture

```
 User types or speaks in the HIS AI panel
            │
            ▼
 ┌─────────────────────── FRONTEND (React panel) ───────────────────────┐
 │ 1. Voice? → local Whisper turns speech into text (port 18082/18083)   │
 │ 2. Quick checks in the browser (no server, no AI):                    │
 │      "Give me Vendor Master training"  → opens training directly      │
 │      "Open Vendor Master"              → navigates directly           │
 │ 3. Reads the open screen (field labels, buttons, errors; never values)│
 │ 4. Sends question + screen + chat id to /_his-ai/workspace/chat       │
 └───────────────────────────────┬───────────────────────────────────────┘
                                 │  (Vite proxy → Python service)
                                 ▼
 ┌─────────────────────── BACKEND (Python, FastAPI) ─────────────────────┐
 │ 5. Who is this? Asks HisWebApi for the user's role + menu (RBAC)      │
 │ 6. Hindi? → IndicTrans2 translates to English (port 18084)            │
 │ 7. LangGraph runs 6 steps:                                            │
 │      route → retrieve → guard ─┬─ answered by code → done             │
 │                                 └─ agent (LLM) ⇄ tools → done         │
 │                                     └─ LLM failed → fallback (code)   │
 │ 8. Re-checks access if the LLM took a while, saves the turn           │
 └───────────────────────────────┬───────────────────────────────────────┘
                                 ▼
 ┌─────────────────────── FRONTEND again ────────────────────────────────┐
 │ 9. Shows the streamed answer, speaks it (voice mode)                  │
 │10. Runs screen actions: open screen, search, click Edit, type values  │
 │11. Shows "Press Save" / approval card; the USER decides to save       │
 │12. Watches HIS's toast after Save and repeats exactly what HIS said   │
 └───────────────────────────────────────────────────────────────────────┘
```

The most important idea: **the LLM is only one of many workers.** Most common requests never reach it.
Code answers what code can answer exactly (fast, never wrong); the LLM handles what needs language
understanding; and nothing that changes data runs without a human click.

---

## 2. Step by step, with the real code

### Step 1–2: the panel decides what it can do alone

`HisAiAssistant.tsx → ask()`

```ts
const quickTraining = matchScreenTrainingRequest(question, pages);   // regex in screenTraining.ts
if (quickTraining) { startScreenTraining(quickTraining.route); return; }   // no server call at all

const reply = replyToNavigationQuestion(question, current, ...);      // "open X", "go to X"
if (reply.open) navigate(`/${reply.open.route}`);                     // menu pages only

const useEnterpriseAgent = dynamicWorkspaceAnswers && !reply.open && !reply.training ...;
const enterprise = useEnterpriseAgent ? await askEnterpriseAgent(...) : undefined;
```

So "open vendor master" is answered **in the browser, from the user's own HIS menu**, in milliseconds.

### Step 3–4: the request

`assistantIntegrations.ts → askEnterpriseAgent()` posts:

```json
{ "branchId": 1, "roleId": 1, "query": "change rrb pincode 221405",
  "contextRoute": "vendor-master", "conversationId": "…", "language": "en",
  "uiContext": { "screenTitle": "Vendor Master", "visibleFields": [{"label": "PinCode", "required": false}] },
  "stream": true }
```

The answer comes back as a stream (Server-Sent Events): `status`, `tool`, `delta` (answer text, word by word),
then the final result.

### Step 5: who is asking (security before anything else)

`his_adapter.py → resolve_scope()` asks HisWebApi with the user's own token:

```python
roles = await self._get(client, "/User/getUserRoles", token, {"branchId": branch_id})
menu  = await self._get(client, "/User/getUserTabAndSubMenuMapping", token, {"branchId": ..., "roleId": ...})
allowed = read_menu(data, data["subMenus"])          # the screens this role really has
```

The result (`ResolvedScope.authorized_routes`) decides **everything later**: which knowledge the search may
return, which tools the LLM may even see, which screens the panel may open. It is cached a short time
(`access_cache.py`) and checked again fresh for writes and for slow LLM answers:

```python
used_model = result.get("provider") == runtime.provider_label
confirmed = await access.get(branchId, roleId, credentials, fresh=used_model)
if confirmed.authorized_routes != scope.authorized_routes:
    return 403, {"code": "HIS_SCREEN_REQUIRED"}        # access changed while thinking: answer withheld
```

### Step 6: Hindi

Hindi text is translated to English locally (IndicTrans2), the agent works in English, and the reply is translated
back. Values a form is waiting for (a name, a phone number) are **not** translated, so they are never changed.

### Step 7: the LangGraph brain (`enterprise_agent.py`)

```python
ENTERPRISE_GRAPH = (
    StateGraph(EnterpriseState, context_schema=EnterpriseRuntime)
    .add_node("route", route_node)        # what kind of question is this?
    .add_node("retrieve", retrieve_node)  # search knowledge + pick candidate tools
    .add_node("guard", guard_node)        # can code answer this exactly? then done
    .add_node("agent", agent_node)        # the LLM thinks / picks tools
    .add_node("tools", tools_node)        # run the tools the LLM picked
    .add_node("fallback", fallback_node)  # LLM failed → safe answer from code
    .add_edge(START, "route").add_edge("route", "retrieve").add_edge("retrieve", "guard")
    .add_conditional_edges("guard", _after_guard, ["agent", "fallback", END])
    .add_conditional_edges("agent", _after_agent, ["tools", "fallback", END])
    .add_conditional_edges("tools", _after_tools, ["agent", END])
    .add_edge("fallback", END)
    .compile()
)
```

**route** (regex, ~1 ms): sorts the question into an intent (`live_data`, `write_proposal`, `access_diagnostics`,
`training`, knowledge…), finds screens the user mentioned but may not open, and spots training requests.

**retrieve** (~10–50 ms): searches the platform knowledge (section 4) only inside the user's allowed screens, and
picks at most 6 tools that fit the question.

**guard** — the "code first" desk. In this order, the first one that matches answers and the graph ends:

| # | Handler | Example | How it decides |
|---|---|---|---|
| 1 | Memory command | "remember I work in pharmacy" | regex |
| 2 | Small talk / mic noise | "Thank you", "OPD OPD OPD…" | word lists (`conversation_guard.py`) |
| 3 | Resume a cancelled form | "continue the form" | stored workflow state |
| 4 | Vendor follow-up | "add pincode also 221405" after a vendor was shown | chat history + regex |
| 5 | Purchase Order desk | "create PO for vendor rrb: dolo 650 qty 50" | regex (`po_desk.py`) |
| 6 | Guided forms (workflows) | "register a patient", "create user" | `workflow_engine.py` |
| 7 | Navigation | "take me to GRN" | menu match |
| 8 | Vendor desk | "show vendor id 15", "change rrb gstin 09…" | regex + live HIS read (`vendor_desk.py`) |
| 9 | Field glossary | "what is credit days" | dictionary |
| 10 | Keyboard mash | "asdfgh" | pattern |
| 11 | Unclear message | "vendor may be around here" | asks back with choices |
| 12 | GST / age / date maths | "18% gst on 5000" | calculator, exact |
| 13 | **Otherwise → the LLM** | anything else | |

**agent** (the LLM, 1–6 rounds, `AGENT_MAX_MODEL_CALLS = 6`): gets a system prompt with rules, the last few chat
turns, and one JSON block of context:

```python
context = {
    "current_screen": current_route,
    "screen_state": ui_context,            # labels/required flags of the open form, never values
    "recent_activity": ...,                # what the user did recently
    "paused_task": paused_workflow,
    "remembered_for_this_user": memories,  # "remember …" notes
    "earlier_in_this_chat": earlier,       # older questions, summarised
    "current_task": current_task(history), # record in focus, question waiting, last screen steps
    "platform_knowledge": [top 3 search hits],
}
```

It is also given the **tool list** (only tools this role is allowed) and must answer through a tool called
`final_answer` or call other tools. Small models sometimes write a tool call as plain text; `text_tool_calls()`
catches that and runs it anyway.

**tools** (`agent_loop.py → execute_calls`): for each tool the LLM picked:
- *read / calc / diagnostic* tool → runs now against HisWebApi with the user's token, result goes back to the LLM;
- *write* tool → **does not run.** It becomes an approval card (stored with a one-time nonce):

```python
if spec.kind == "write" and mcp.is_permitted(spec, scope):
    step.approval_preview = store.create_approval_preview(...)   # user must click Confirm & Execute
```

**fallback**: if the LLM times out, errors or returns nothing, code still answers from the knowledge search and
any safe tool result. The user never gets a blank screen.

Also enforced after the LLM: a model sentence claiming "saved successfully" is removed, because the model can never
have saved anything (`_CHANGE_CLAIM_RE`).

### Step 8–12: back in the panel

```ts
const execResult = await executeUiActions(enterprise.uiActions, current, currentRoute, navigate, onStep);
```

`uiActionExecutor.ts` runs only these action types: `navigate`, `click_button`, `search_list`,
`click_row_action`, `fill_fields`, `fill_row`. Before that the backend already filtered them
(`workflow_engine.sanitize_ui_actions`: only allowed screens, max 12 actions, no password fields). Both sides block
Save/Update/Delete/Approve/Post/Pay buttons:

```ts
const BLOCKED_BUTTON_RE = /\b(?:save|submit|create new|update|delete|remove|post|approve|confirm|reject|cancel|pay)\b/i;
```

Then:
- "Press Update" in the chat (`saveWatcher.ts`) — only the user's click presses the screen's own button;
- the save watcher reads HIS's own toast and repeats it ("Saved. HIS says: …") — never invented;
- voice mode speaks each step ("Contact number entered.") but never confirms anything by voice.

---

## 3. Who does what (the question you asked)

| Part | Its job, in one line | Hinglish |
|---|---|---|
| **Frontend panel** | Ears, eyes and hands: takes the question, reads the screen, types into forms, shows answers | Sunta hai, screen dekhta hai, form bharta hai |
| **Regex / code desks** | Exact, instant answers for common jobs (vendors, PO, navigation, GST, small talk) | Jo pakka pata hai, turant code se |
| **LangGraph** | The traffic police: decides which step runs next (route → search → code → LLM → tools) | Kaunsa kaam kab hoga, yeh decide karta hai |
| **Local LLM (Qwen3-4B)** | Understands free language, writes explanations, picks tools when code can't decide | Samajhna aur likhna, jab code ke paas jawab na ho |
| **MCP tools (39)** | The only doors into HIS data: 27 read (incl. the screen guide), 10 write (approval only), 1 calculator, 1 access check | HIS se data lene/dene ke darwaze |
| **RAG** | Finds the right guide/SOP for the question, only from screens the user may open | Sahi guide dhoondhna |
| **HisWebApi** | The real system: RBAC, validation, saving, audit | Asli kaam aur permission yahin |
| **Whisper / IndicTrans2 / voices** | Speech to text, Hindi⇄English, speaking replies — all on this machine | Bolna-sunna, Hindi |

### What LangChain actually does here

Very little, and that is fine. Only `langchain_core.runnables.RunnableConfig` is imported, to pass a recursion
limit and turn tracing off. The real orchestration library is **LangGraph** (`StateGraph`), from the same family.
The LLM calls are plain OpenAI-compatible HTTP (`/chat/completions`) to llama.cpp, written by hand in `model.py`
and `providers.py` — no LangChain chains, agents or memory classes. That keeps control and security in our code.

### What the local LLM does — and does not do

Does: understand free-form questions, explain screens in plain words, choose read tools and fill their arguments,
summarise tool results, write the guided-form prompts.
Does **not**: decide permissions, save anything, do money/age/GST maths, pick ambiguous records, or answer the
common requests the guard handles. Model: `Qwen3-4B-Instruct Q4_K_M` on the laptop GPU via llama.cpp Vulkan
(port 18080), optional `Qwen3-8B`. Admins can switch to Gemini / OpenAI / Claude / Groq, but guided forms with
patient details always stay on the local model.

### What RAG does

Knowledge base: **552 sections covering 107 screens**, generated from the platform (`full_platform_knowledge.json`):
purpose, fields, rules, buttons, SOP drafts, English and Hinglish. Search (`knowledge/hybrid_rag.py`):

1. expand the question with HIS synonyms (`concepts.py`: "GRN" ↔ "stock receiving");
2. SQLite FTS5 **BM25** keyword ranking + trigram/token matching (catches typos);
3. optional **embeddings** from a small model on the NPU (port 18081) for meaning;
4. merge the rankings (reciprocal rank fusion), **drop every section of a screen the role can't open**;
5. top 5 go to the guard/LLM; the top 3 go into the LLM prompt.

---

## 4. How a request is decided — worked examples

| User says | Who answers | Time | Why |
|---|---|---|---|
| "open purchase order" | browser, menu match | ~0.1 s | exact menu name |
| "Thank you" | guard: small talk | ~1 s | word list; no LLM |
| "show vendor id 15" | guard: vendor desk + `get_vendors` | ~1 s | regex + live read |
| "change rrb pincode 221405" (on Vendor Master) | vendor desk → screen actions → **Press Update** | ~3 s | regex; screen filled; user saves |
| "create PO for rrb: paracetamol 100" | PO desk → `fill_row` | ~4 s | regex; ambiguous items asked back |
| "18% gst on 5000" | calculator | ~1 s | maths is never given to the LLM |
| "why is my GRN stuck in draft?" | **LLM** + knowledge | 3–10 s | needs language understanding |
| "how many beds are free in ICU?" | **LLM** picks `get_ipd_beds_and_admissions` | 4–12 s | free phrasing, live data |
| "create a user for Ravi as nurse" | guided form → approval card | form steps | write → human confirms |

---

## 5. Honest review

### What is genuinely good (better than most in-house assistants)

1. **Security is real, not a prompt.** RBAC comes from HIS, tools are filtered per role, writes always need a
   human click with a one-time nonce, access is re-checked after slow answers, the model can't click Save, PHI never
   leaves the machine by default. Many commercial copilots do less.
2. **Code first, LLM second.** Common jobs are instant and exact; the LLM can't hallucinate a vendor's GSTIN
   because it never answers that question.
3. **It works the real screen** (open, search, Edit, fill, highlight, Press Save, read HIS's answer). This is the
   same pattern the newest enterprise copilots use (agent works inside the app, human approves the risky step).
4. **Private voice + Hindi** on a laptop, offline.
5. **Tested:** 571 backend + 150 panel tests, golden question sets, owner chats replayed live.

### Is it a useful platform assistant today? Honestly: partly.

For **Vendor Master, Purchase Order rows, patient registration, user/role tasks, navigation, training and
"how do I" questions** — yes, it makes work easier. For the **other ~100 screens** it can explain and navigate but
mostly cannot *do* the work, and free-form questions depend on a small 4B model that is right most of the time but
not reliably. A user who tries five different things will hit a "can't do that yet" or a weak answer fairly quickly.

### Where we are lacking (most important first)

1. **Only one user at a time on the local model.** llama.cpp runs with `parallel = 1` and a queue
   (`model_queue.py`). Fine for a demo laptop; in a hospital with 20 people asking at once, people wait or get
   "model busy". **Production blocker.** Needs a server GPU (or vLLM/llama.cpp with parallel slots), or the cloud
   provider for non-patient questions.

2. **Regex does too much of the understanding.** `workflow_engine.py` (2,236 lines), `enterprise_agent.py` (1,478),
   `vendor_desk.py` (711) are mostly patterns. Every new phrasing needs new code ("change rrb pincode" failed until
   yesterday). This does not scale to 100+ screens. Regex should guard and fast-path, not understand.

3. **Action coverage is narrow.** 39 tools for a 107-screen platform; on-screen doing exists for ~5 screens. No
   generic "read this list / find this record on any screen" ability.

4. **The decision logic is split between browser and server.** The panel has its own regex routing
   (navigation, training, patient-record detection) and the server has another. Two places to fix, two places to
   disagree.

5. **The small model limits quality.** Qwen3-4B Q4 picks wrong tools or invents form state under pressure — that is
   why so many guards exist. An 8B–14B model (or a good cloud model for non-PHI) would cut the guard code needed.

6. **No multi-screen jobs yet.** flabs goes registration → bill → results → report in one conversation. We stop
   after one screen.

7. **Memory is short.** Last ~6 turns + a "current task" note + explicit "remember" notes. No "continue what I was
   doing yesterday", no per-user habits.

8. **Not proactive enough.** There is a proactive brief (expiring stock etc.), but no "3 bills pending approval
   for you" nudges inside the work.

9. **Big files.** `HisAiAssistant.tsx` is 1,700 lines; hard for a team to change safely.

10. **Evaluation is offline only.** Golden sets and tests exist, but there is no live quality dashboard from real
    chats (thumbs, failure types, slow answers) that the team reviews weekly.

### What leading assistants do that we don't (yet)

- **Oracle Health / Epic**: voice-first, summarise a patient's chart, draft notes and orders, clinician approves —
  the assistant sits inside every screen, not just a side panel.
- **Microsoft Copilot in business apps**: an "agent feed" where users review agent work; low-risk actions run quietly,
  high-impact ones ask for approval — set per action by admins, not hard-coded.
- **ChatGPT / Claude / Gemini apps**: understand any phrasing (a big model), long memory, stream in under a second.
- **Siri / Gemini on phones**: apps declare *intents* ("create order", "find patient"); the assistant can call any of
  them. That is exactly the step we need: every HIS screen declares its actions once, and the agent uses them.

---

## 6. Next improvement plan (2026-12-12, merged with the external ChatGPT review)

### 6.1 What the external review got right, wrong, or already done

| Review point | Verdict after checking the code |
|---|---|
| Too much regex; let the LLM produce a structured intent, let code execute | **Right.** Keep regex only for instant exact matches and safety. Constrained JSON already works: `model.py` sends `response_format={"type": "json_object", "schema": …}` (used by guided forms). |
| Platform capability registry is the biggest upgrade | **Right.** Same as our "screen action registry". Part of it already exists: `knowledge/native_fields.py` + `full_platform_knowledge.json` (fields per screen) and `screenInspector.ts` (live fields). |
| Scalability 4.5/10 | **Right, maybe generous.** `parallel = 1` in `Start-LocalModel.ps1`; `model_queue.py` makes everyone else wait. |
| Don't run a bigger model on this 16 GB laptop | **Right.** Matches the measured RAM limit. Bigger models belong on a server GPU or an admin-approved cloud for non-patient questions. |
| Text-written tool calls must get the same checks | **Already done.** `text_tool_calls` only accepts permitted tool names; then `execute_read_or_calc` runs `is_permitted` + `validate_arguments`, and writes still become approval cards. |
| Backend must be the real security boundary, not the Save regex | **Already true.** Every read and write goes to HisWebApi with the user's own token; approvals are HMAC-signed one-time nonces with expiry; access is re-checked `fresh` for writes and slow answers. |
| Record / patient / branch-level authorization | **Partly ours, mostly HisWebApi's.** The AI never bypasses HIS, so it gets exactly what HIS allows that user. If HIS only checks the menu, the fix is in HisWebApi (needs owner approval for a .NET change). We should still test it. |
| Audit 100% of agent write attempts | **Mostly done, one gap.** Every chat turn, executed write, denied approval and admin change is recorded. **Gap:** a chat "Press Update" click is not logged in the AI audit log. |
| Persistent, resumable workflows with LangGraph checkpointing + PostgreSQL | **Half done; Postgres not needed now.** Approvals, paused forms and workflow state already persist in SQLite. Missing: a multi-step task plan. SQLite is enough for one hospital server; Postgres only when we run several AI servers. |
| Redis / PostgreSQL for memory | **Skip for now.** Same reason. |
| New 12-folder backend structure | **Don't do it as a big-bang refactor.** Add new packages (`capabilities/`, `intent/`) as we build; move old code only when we touch it. |
| Three modes (Chat / Assistant / Agent) without user choosing | **Right, but its own mock-up shows mode tabs.** Keep one box; the router picks the mode. |
| Rich answers: tables, task progress, approval cards | **Right.** Approval cards, live steps and choice buttons exist; tables and a task-progress card are missing. |
| Measure before claiming (intent ≥ 95 %, tool choice ≥ 98 %, zero unapproved writes…) | **Right, and the most important point.** We have knowledge golden sets, but no intent eval set, no latency benchmark, no load test. |
| Fine-tune later, not now | **Right.** Collect real failures first; LoRA later for Hinglish + tool calling. |

### 6.2 The plan

Order = what unblocks the most, safest first. Each phase ends with numbers, not opinions.

**Phase 0 — Measure (week 1).** Nothing else is credible without it.
- Intent eval set: ~300 synthetic messages built from the owner's real chat patterns (English, Hinglish, typos, voice slips), each labelled `{intent, screen, record, fields}`. Synthetic data only.
- Latency benchmark script: p50/p95 per request type (navigation, code desk, RAG answer, live data, LLM tool use).
- Load test: 1, 3, 5, 10 users at once against the local model.
- Output: a baseline table in `17_AI_Evaluation.md`. Every later phase is judged against it.

**Phase 1 — Understand any phrasing (weeks 2–4).**
- `his_ai/intent/`: tier 1 = today's exact regex fast paths (instant); tier 2 = local model returns constrained JSON `{intent, screen, record, fields, missing}` using the existing `response_format` schema support; tier 3 = ask back with choices.
- Code validates the JSON: screen must be in the user's menu, fields must exist on that screen, values must pass the field pattern (10-digit phone, 15-char GSTIN, 6-digit pincode). Invalid → ask, never guess.
- Done when: intent ≥ 95 % on the eval set, all current vendor/PO tests still pass, and the five pincode sentences from the review all work.

**Phase 2 — Capability registry (weeks 3–6).**
- `his_ai/capabilities/<screen>.json`: route, entity, aliases, search box, row actions, fields (label, type, pattern, required), actions (read tool, or "fill on screen + user presses Save", or write tool + approval card).
- Draft generated from `native_fields.py` and the knowledge fixture; a person checks each file before it is enabled.
- One generic set of actions driven by the registry: `open_screen`, `find_record`, `open_record`, `fill_form`, `read_list` → the existing UI actions and executor.
- Vendor Master moves from `vendor_desk.py` into a registry file first (its tests prove nothing broke); then Purchase Order, Patient Registration, User Master; then the next 5 high-use screens the owner picks.
- Done when: a new screen is added with a JSON file and tests, no new Python handler.

**Phase 3 — Many users at once (in parallel with Phase 1–2; different files).**
- llama.cpp parallel slots (2–4) and a matching `model_queue` capacity; measure what this laptop can hold, then size a hospital server GPU from the load test.
- Model routing: intent JSON and short answers → 4B; multi-step planning → 8B on the server, or an admin-approved cloud model for questions with no patient data. Patient data stays local (unchanged rule).
- Done when: p95 targets from Phase 0 hold at the hospital's expected number of users.

**Phase 4 — Multi-step tasks (weeks 6–9).**
- A task plan (steps with status: done / waiting for Save / waiting for approval / failed) saved in the existing SQLite store, resumable after a Save, an approval or the next day. On resume: re-check access and re-read the data.
- Task-progress card in the panel (reuses the live-steps UI).
- First chain: "find low-stock medicines and prepare a PO draft" (stock read tool + `fill_row` exist). Then "register patient → OPD bill".
- Decide then whether LangGraph's own checkpointer (`langgraph-checkpoint-sqlite`, a new dependency) is simpler than our store.

**Phase 5 — Feel like a real assistant (weeks 8–10).**
- Table answers for list results; source links to the screen; task-progress card.
- Role-based morning brief (the panel-open brief in `proactive_checks.py` exists; make it per role and clickable). Numbers from HIS, words from the model.
- Shortcut + push-to-talk on every screen; per-user preferences with a "forget" button.

**Phase 6 — Release gates (weeks 10–12, then every release).**
- Audit the chat "Press Save" click (the gap above).
- Prompt-injection and authorization test pack (other branch, other role, injected text in a vendor name).
- Quality dashboard from `/telemetry` and `/feedback`: unanswered questions, wrong tool, slow answers — reviewed weekly.
- Pilot in one department with the release targets: intent ≥ 95 %, tool choice ≥ 98 %, zero unapproved writes, zero false "saved" claims, zero data from screens the user can't open.

**Later:** LoRA fine-tune on collected real failures (Hinglish, tool calling); keep changing knowledge in RAG.

**Not doing (now):** PostgreSQL/Redis, big folder restructure, mode tabs, 107 separate agents.



### 6.3 Built and tested on 2026-12-12 (owner: "complete all phases, test yourself, live run")

Numbers come from section 6.4 and `17_AI_Evaluation.md`; everything here was run, not estimated.

| Phase | What was built | Where | Tests |
|---|---|---|---|
| 0 Measure | Eval runner over the real chat endpoint (in-process, mock HIS, synthetic vendors only): 376 dev + 105 held-out cases, outcome / route / tool / fields / code-vs-model checks, p50/p95/p99, cold vs warm, RAG timing, model benchmark (TTFT, prompt and generation tok/s), 1/3/5/10-user load test | `scripts/eval_agent.py`, `fixtures/eval/agent-cases*.jsonl` | `tests/test_eval_agent.py` |
| 1 Understand any phrasing | One short model call reads the request into JSON checked by a schema whose screen and tool lists hold only the user's own; code re-checks it and renders the plain command the vendor / PO / navigation / form desks already parse, so their value checks, RBAC and "you press Save" rules apply unchanged. Plain how/what questions skip it. Bad JSON → the agent as before; model busy → the panel's "HIS AI is busy" retry | `his_ai/intent.py`, `understand_node` in `enterprise_agent.py`, `extract_json` in `model.py` | `tests/test_intent.py` (34) |
| 2 Capability registry | What the assistant can do per screen (Vendor Master, Purchase Order, Patient Registration, User Master, Role Master), filtered by the user's menu: answers "what can you do?" in code and gives the intent reader a one-line hint per screen. Describes only; desks still enforce | `his_ai/capabilities.py` | `tests/test_capabilities.py` |
| 3 Many users | Model server: 2 prompt slots sharing one KV cache (`-Slots 2`, `kv-unified`), so the intent and agent prompts stay warm side by side. Intent generation limit (30 s) counts only time with the model, not time queued behind other users | `scripts/Start-LocalModel.ps1`, `RequestModel.extract_json` | load test (6.4) |
| 4 Multi-step | "Check low stock and prepare a PO" → opens Purchase Order and presses the screen's own **Get Item by ROL** (HIS picks items below reorder level); "PO from approved PRs" → Type **PO By PR** + **Check Purchase Request**. The user checks rows and presses Save. Live steps show in the panel | `parse_po_source` / `po_source_reply` in `po_desk.py` | `tests/test_po_chains.py` |
| 5 Assistant feel | **Ctrl+/** (Cmd+/) opens HIS AI with the cursor in the message box from any screen (no HIS screen uses the key); table answers already existed | `assistantShortcut.ts`, `HisAiAssistant.tsx` | `assistantShortcut.test.ts` |
| 6 Release gates | Chat "Press Save" click audited (screen, button label, outcome; never values) on press, refusal and HIS's answer. Security pack: another login can't confirm my approval even with the nonce, other role refused, stale approval never runs, double confirm writes once, injected "press Update" never reaches the screen. Admin page **Quality, last 7 days** card from the audit log (counts and timings only, no question text): answers by code vs model, fallbacks, busy, p50/p95, slower than 10 s, Save pressed / HIS saved / HIS refused, 👍/👎 | `/internal/workspace/audit/screen-save`, `WorkspaceStore.quality_summary`, `HisAiAdminPanel.tsx` | `tests/test_security_pack.py`, `HisAiAdminPanel.test.tsx` |

**Found by the new tests and live runs (and fixed):**
- The model could click a button labelled just **Create** (a new-record form's submit button): only "create new" was blocked.
  Now blocked in both the backend sanitizer and the browser executor.
- Live, under load: "please correct the postal code of rrb" was answered with an IPD Billing SOP. The intent call timed out, the
  agent timed out, and the fallback presented loosely matched guide text as the answer. Now: model busy → the panel's busy
  reply with retry; a failed agent answer never shows guide text for an action request (a how-to question gets at most the
  single closest section, labelled). Re-run live: the same sentence opened rrb and filled PinCode.
- One prompt slot thrashes: switching between the intent prompt and the agent prompt re-read ~5k tokens each time (33-60 s).
  Fixed with two slots sharing one cache (Phase 3 row).
- Held-out run: the model read "aur ors 15 bhi" (add ORS 15 to the PO) as "PO from purchase requests", and code pressed
  **Check Purchase Request**. A screen button press now needs the user's own words (low stock / reorder / khatam, or
  PR / request / indent); otherwise the model's source is dropped and the item is added as a row
  (`po_source_stated`).
- Held-out run: "create a PO for them with SRP Group" lost the supplier; a trailing "with / from <name>" now names it
  (never "from the approved PRs / low stock / store").
- Spec change, not tuning: three eval cases (ms-01, ms-14, h-ms-01) expected the AI to read stock with a tool and type rows;
  by design the PO screen's own ROL / PR buttons now pick the items, so those cases now check the screen actions.

Live run on the active provider (Groq `openai/gpt-oss-120b`), 2026-12-12 afternoon. Each item has a regression test:
- **Owner's chat 13:51-13:53**: after Kashi Medicos was shown, "update mobile number is 9305353353 and credit day is
  45 days", "update mobile number is 9305353353" and "and update mobile no also" each opened **User Master** ("I couldn't
  find user `that user`"). Cloud providers run the old guided workflows first, and "update mobile" matched the
  User Master edit. Fixed: vendor follow-ups accept "is / hai" and a leading "and", two follow-up changes are split, a
  change with no value asks for it, and after a vendor was shown the User Master edit needs the word "user"
  (`split_followup_changes`, `is_user_edit(vendor_context=)`). Re-run live: the number was filled on Kashi Medicos.
- "Take me to the list of users" with a navigate intent became "open User Master", which the guided user workflow
  read as "create a user". A navigate intent now opens the screen directly.
- Groq returned "AI is busy" for plain questions ("what is a GRN?", "explain the Dashboard"). Three causes, measured:
  (1) gpt-oss wrapped its answer in a made-up tool call, which Groq refuses with `tool_use_failed` (HTTP 400, or as an
  error event inside a stream); the prose is now taken as the answer, never for a real tool. (2) The stream sometimes
  ends with only hidden reasoning; it is asked once more, unstreamed, with `tool_choice: required` (final_answer is a
  tool). (3) Groq gpt-oss gets `reasoning_effort: low`. Re-run live: "what is a GRN?" answered.
- Limit, not a bug: the Groq account is on the on-demand tier, **8,000 tokens per minute**. One agent answer uses
  ~5,500, so a second model question within a minute gets HTTP 429 (shown as "busy"). Code desks (vendor, PO,
  navigation) use no tokens. Options: a paid Groq tier, a shorter agent prompt, or the private model.
- Load test (doc 17 section 7.4): concurrent chats crashed knowledge search (`sqlite3.InterfaceError`, one shared
  SQLite connection used by several threads). Locked; regression test added. Measured: the private model must answer
  one request at a time on this laptop (6.7 answers/min at 10 users vs 1.8 with two at once); it serves ~5 users well.

### 6.4 Measured results (2026-12-12)

Full tables in doc 17 section 7. Held-out set, local model, Phase 1 vs before: **81% vs 54% passed**, p50 4.0 s vs
10.0 s, p95 19.5 s vs 21.1 s, Hinglish 88.9% vs 50%. Values typed into the screen 69.6% vs 21.7%. Weak spots still:
purchase-order items from the model (57%), multi-step (33%), "unclear" requests (60%, down from 80%).
Raw model: ~14 tokens/s, first token 2.8-7.8 s with the prompt cached, 37.8 s without.

### 6.5 Voice test, all three languages (2026-12-12, live, in the browser)

Method: synthetic speech clips (Windows voices Zira/Heera/Kalpana) played into the panel's microphone input, so the
whole path ran for real: panel voice detection → local Whisper (18082 English/Hinglish, 18083 Hindi) → translation
(18084) → agent → screen actions → spoken reply. **Not a real microphone or a human voice**; real accents and room noise
will do worse. Nothing was saved (test edits on rrb and the PO screen were left unsaved).

| Said | Heard | Result |
|---|---|---|
| "Open vendor master" | exact | Vendor Master opened |
| "Show details of vendor RRB" | exact | details card |
| "Change the contact number of vendor RRB to 880-880-5046" | "…to 880-880-5046." | **Was** "needs a 10-digit number" (sentence full stop); fixed: rrb opened in edit, 8808805046 filled |
| "Which medicines are expiring soon?" | exact | Groq: expiry table. Local model **was** "1 item, 0 expiring"; fixed: expiry table (batch due in 39 days) |
| "What can you do?" / "Repeat" / "Stop" | exact / exact / "स्टॉप" | capability list / repeated / voice ended |
| Hinglish "RRB ka pincode 221010 kar do" | "…kadoo." | rrb in edit, PinCode 221010 filled |
| Hinglish "Low stock items ka PO banao, RRB ke saath" | "…R.R.B.K. sat." | PO opened, Get Item by ROL pressed; vendor name lost |
| Hindi "वेंडर की सूची दिखाओ" | exact | Hindi list reply (51 s) |
| Hindi "तुम क्या कर सकती हो?" | exact | Hindi capability list, feminine forms (42 s, local model) |
| Hindi "यूज़र मास्टर खोलो" | exact | **Was** create-user form started; fixed: only opens User Master (7.8 s) |
| Hindi "आर आर बी का कांटेक्ट नंबर <digits> करो" | digits garbled | **Was** translated to "Give the contact number of the RRB …" (lost); fixed: rewritten in code, desk replies "needs a 10-digit number" |

Fixes from this test (all with tests; full suite 721 passed, ruff and mypy clean):
- Spoken values ending in a full stop ("880-880-5046.") are accepted (`guided_form`, `vendor_desk`).
- Hindi transcripts: three or more spoken digit words become digits ("एट एट ज़ीरो…" → "880…", also mixed with
  digits Whisper already wrote) in `speech.clean_transcript`.
- Hindi "<vendor> का <field> <value> करो/बदलो" is rewritten in code to "change <field> of vendor <name> to <value>"
  (`translation.to_english`); spelled names ("आर आर बी") become "RRB". Only Hindi name words and a Hindi value go
  to the translator.
- Translated replies use the feminine first person ("कर सका/सकता/रहा हूँ/दूँगा" → "सकी/सकती/रही हूँ/दूँगी").
- "Open <screen>" is answered before the guided workflows, so it never starts the screen's create form.
- The expiry window is taken from the user's words only (`enterprise_agent.expiry_window`: "in 3 weeks" = 21,
  "2 mahine" = 60, "expiring soon" = 90, a plain stock question = no window). The local model had filled in its own
  number (30 days for "expiring soon", 7 for "show medicine stock"), which hid batches due in 31-90 days. Both the
  structured-intent path and the keyword path use the same helper. Full suite after this: 733 passed.
- Groq daily limit (200,000 tokens/day on the account) is shown as a limit message, not "busy" (section 6.3).

Still weak (not fixable in our code):
- **The Hindi speech model is poor at spoken digit strings**: it drops zeros ("एट एट ज़ीरो एट एट" → "888885") and
  once heard "एट सेवन सिक्स" as "आईपीडी". Advice for users: say phone numbers and pincodes in English voice mode,
  or type them. The desk always validates, so a wrong number is refused, never filled.
- Spelled vendor names in Hinglish ("RRB ke saath" → "R.R.B.K. sat") can be lost; the PO screen still opens.

After this test the owner switched the active model to the **local model** (qwen3-4b) in HIS AI Administration.

---

## 7. Where to look in the code

| Topic | File |
|---|---|
| Chat endpoint, auth, Hindi, re-check | `his_ai/native_workspace.py` (`/internal/workspace/chat`) |
| The graph, guard order | `his_ai/enterprise_agent.py` (`ENTERPRISE_GRAPH`, `guard_node`) |
| LLM prompt, context, tool loop | `his_ai/agent_loop.py` |
| Tools and permissions | `his_ai/mcp_tools.py`, `his_ai/his_adapter.py` |
| Knowledge search | `his_ai/knowledge/hybrid_rag.py`, `semantic.py`, `concepts.py` |
| Vendor / PO / small talk desks | `vendor_desk.py`, `po_desk.py`, `conversation_guard.py` |
| Guided forms | `guided_form.py`, `workflow_engine.py` |
| Model providers | `providers.py`, `model.py`, `anthropic_model.py`, `scripts/Start-LocalModel.ps1` |
| Panel | `HisAiAssistant.tsx`, `HisAiConversation.tsx`, `assistantIntegrations.ts` |
| Screen actions, Save | `uiActionExecutor.ts`, `saveWatcher.ts`, `screenInspector.ts` |
| Voice | `useVoiceConversation.ts`, `voiceSpeech.ts`, `his_ai/speech.py` |
| Training | `src/components/hisTraining/*` (`LiveTourCard.tsx`, `ScreenTrainingPlayer.tsx`) |

Sources for section 5: [Oracle Health AI Agents](https://www.oracle.com/health/clinical-suite/ai-agents/),
[Oracle clinical AI agent expansion, Aug 2026](https://www.oracle.com/news/announcement/oracle-health-expands-clinical-ai-agent-with-coding-dictation-chart-review-2026-08-19/),
[Epic agent platform (Fierce Healthcare)](https://fiercehealthcare.com/health-tech/epic-expands-ai-ambitions-agent-platform-cosmos-powered-predictions-and-deeper-workflow),
[Microsoft: AI copilot and agents in Power Apps, Apr 2026](https://microsoft.com/en-us/power-platform/blog/2026/04/15/making-business-apps-smarter-with-ai-copilot-and-agents-in-power-apps).
