# Performance, cost and capacity plan

**Enterprise HIS AI Platform | v0.1 | 2026-12-01 | Proposed for review**

**Accountable owner:** Performance lead (role to be assigned).

## 1. Baseline

Baseline: measure p50/p95 first token and total latency, input/output tokens, tool calls, retrieval time, errors and concurrency. Benchmark local models using actual approved test cases.

## 2. Reduce tool schema tokens by permission filtering and top-k retrieval (start 3–5); ca

Reduce tool schema tokens by permission filtering and top-k retrieval (start 3–5); cap history and API payload; summarize older turns; cache only authorized versioned static knowledge. Never cache patient data across users.

## 3. Use deterministic routing for obvious intents, small model only when benchmarked, par

Use deterministic routing for obvious intents, small model only when benchmarked, parallel independent reads with bounded concurrency, streaming and connection pooling. Set per-run token/tool/time budgets and circuit breakers.

## 4. Example

Example: 500 schemas × 200 tokens = 100,000 vs 5 × 200 = 1,000; 99% reduction in schema tokens only, not total cost. Actual savings require measurement.

## 5. Capacity model

Capacity model: requests/sec × average service time ≈ concurrent work; benchmark model KV cache, context length and GPU/CPU RAM. Small 4 GB machines are experimental only; select hardware after load test.

## 6. Cost model

Cost model: input/output token rates × usage plus inference hardware, storage, monitoring and staffing. Local inference has infrastructure cost. Set budgets per tenant and alerts; no unverified price assumptions.

## 7. Measured speed work on the private model (2026-12-10)

Machine: Intel Core Ultra 7 155H, Arc iGPU, Qwen3-4B-Instruct Q4_K_M on llama.cpp (Vulkan). Audit log before the
changes: knowledge answers p50 42 s with no tool call, live-data answers 44-180 s; code fast paths (vendor desk,
workflows, calculator) under 1 s.

Where the time goes in one model call:

| Part | Speed | Typical cost before |
|---|---|---|
| Fixed prefix (system prompt + permitted tools, about 5,000 tokens) | cached: 0.1 s; fresh: about 37 s | fresh after every language switch |
| Text after the prefix (question, context, tool results) | about 115 tokens/s | 7 s per question, about 18 s per tool result |
| Writing the answer | about 13.5 tokens/s | about 250 tokens, 18 s |

Changes (tests in `tests/test_prompt_speed.py`, `tests/test_tool_view.py`, `tests/test_proactive_checks.py`):

1. **One cached prefix for every language.** `agent_loop.system_prompt()` no longer contains the reply language;
   `reply_language()` adds it next to the question. A Hinglish question after an English one dropped from 40 s to 5 s.
2. **Smaller question context.** The 3 best knowledge chunks of 700 characters (`KNOWLEDGE_HITS`, `KNOWLEDGE_CHARS`)
   instead of 5 of 900; empty context fields are left out. Reading fell from about 7 s to 4-6 s.
3. **Short answers.** "About 80 words or fewer, no emojis" sits next to the question; the 4B model ignored it in the
   system prompt alone. Answers fell from about 250 to about 100 tokens. Knowledge answers: 20-27 s to 11-14 s,
   first streamed words at 4-6 s.
4. **Compact tool results** (`his_ai/tool_view.py`). The model reads complete JSON of at most 3,500 characters: no
   empty values or technical columns (last-modified stamps, soft-delete, row version, client machine), midnight
   timestamps as dates, long text shortened, the first 10 rows of each list with a "first 10 of N shown" note, fewer
   rows if still too long. Before, raw HIS rows were cut at 6,000 characters in the middle of the JSON. Only the
   model's view changes; approvals, UI and deterministic answers use the full result.
5. **Panel-open summary that does not flood HIS** (`his_ai/proactive_checks.py`). HisWebApi's controllers are
   synchronous, so every slow stock search holds a server thread until SQL finishes. The summary used to fire six
   HIS requests at once (36 s) on every panel open, and the first chat's role check then timed out with a 503. Now
   the checks are cached per user for 5 minutes, shared by opens that overlap, run at most two at a time (slowest
   last), and the panel waits at most 5 s; unfinished checks complete in the background for the next open.

6. **Short recent activity.** Only the last 3 screen events as text (`agent_loop.screen_activity`); chat entries,
   which the history already carries, and ids/branch/role/epoch fields are left out (about 300 tokens, 3 s, saved).
7. **Short lists after tool calls.** The `final_answer` tool's `answer` description and the line next to the question
   ask for the number, or the total and at most 5 items. After a tool call the model had listed every row.

Live check on the real HIS (Admin, branch 1, 2026-12-10, one question at a time):

| Question | Before | After |
|---|---|---|
| Panel open | about 36 s, first chat 503 | 5.2 s, first chat 200; reopen 0.11 s |
| "How do I create a purchase order?" (prefix cached) | 20-27 s | 16 s, 71 words |
| Hinglish knowledge question | about 40 s | 13.9 s |
| "Show pending purchase orders" (1 tool) | 47.9 s | 37.0 s, 77 words |
| "How many patients are admitted in IPD?" (1 tool) | 44.5 s | 45.1 s total; model part 42 s to 32 s, HIS part slower while the panel's background stock check was running |

Still open: the stock-expiry check takes about 27 s in HIS (five item searches plus a batch lookup inside one check)
and slows other HIS calls while it runs; a tool-call answer still needs two model calls (choose the tool, then write);
the 4B model writes at about 13.5 tokens/s, so a smaller tuned model (see the Vendor Master fine-tuning work) is the
next step if answers must be faster.

## Dependencies and approval

Read 00_README and the related architecture, security and test specifications. All examples and targets are proposed until verified against the actual HIS repository and approved by the accountable owner. Record approval and deviations in version control.

## 8. Chat continuity fixes from the owner's vendor chat (2026-12-10)

Every case below is now answered in code (0.2–0.6 s live, no model call). Regression tests: `tests/test_chat_continuity.py`.

| Problem in the chat | Fix |
|---|---|
| "mujhe aj Surgical & Drug House vendor ka detail do" not found | Lead-in words ("mujhe", "give details of") are stripped from the name; a misspelt name falls back to the closest vendor names (≥ 80 % similar, `vendor_desk.closest_vendors`). |
| "update their mobile no to …" went to the model, which made things up | "their / its / it / this vendor" means the one vendor a recent vendor reply showed (`vendor_just_shown`); the edit becomes the usual confirmation card. With no vendor shown nothing is guessed. |
| "Explain this field" only repeated the hint | Reviewed meanings in `his_ai/field_glossary.py` (Drug Licence, GSTIN, Credit Days, Contact Number, Pincode, Status), used in form help and for short "what does X mean" questions. |
| Cancel deleted the form; nothing could resume it | A screen form is kept as `cancelled:<stage>` (`WorkspaceStore.cancel_workflow_state`); "Resume form", "continue" or a value for a field of the open screen ("add drug licence is 40G") brings it back. Patient / user / role workflows are still cleared on cancel. |
| "add drug licence is 40G" was not filled | Values named by their label in words ("drug licence is 40G", "set credit days to 30") fill that field. |
| "add new vendor guru medico" asked for the name again; a phone number was accepted as the name | The words after the screen name fill the screen's one required name field; a value with no letters is refused for a name field. |
| "The vendor is now saved in the system" (false) | The false-save check also catches "is now saved / now saved in the system". |
| "what is remaining on my screen", "start filling my missing field" | Routed to the screen review and to guided filling of the open screen. |
| Unrelated source cards (Micro Report Master under a vendor "yes") | A guide is linked only when the question or answer uses a word of its screen title. |
| "list vendor name" → "couldn't find a vendor matching "name"" | A message that only says what to show for each vendor (name, naam, number, contact, list…) is the list. A name that matches no vendor is no longer answered "not found" in code: the agent gets the question with the same tools and reads it as a whole (live: 24 s, correct). |

## 9. Speed and memory fixes from the reference-video review (2026-12-10)

The owner shared a screen recording of another lab product's voice agent (it drives the screens while speaking short
Hindi lines) and asked for that level, with fast answers. Live test of HIS AI on this laptop, then fixes:

| Finding | Fix | Result |
| --- | --- | --- |
| "Open patient registration" went to the model: 26 s, steps only, the screen did not open | `his_ai/navigation.py`: "open / go to / take me to / switch to <screen>" and "<screen> kholo" match the user's own menu titles in code; several matches → "Which screen should I open?" with buttons | 0.3-0.5 s, the screen opens (also through Hindi translation) |
| The local-model health probe ("Reply with OK.", every 60 s while idle) ran on llama.cpp's only slot and replaced the agent's ~5,000-token cached prompt, so the next question re-read it (21 s for 2,170 tokens in the log) | The probe resends the agent prompt prefix that the prompt-cache warm-up last read (`ProviderManager.set_probe_prompt`); its time limit is 3x the normal probe in case the prefix must be re-read after a restart | same question after 70 s idle: 6.7 s (was 14.4 s) |
| Only ~1 GB RAM free with all AI servers up; Windows paging ~1,500 pages/s, timings swung 2-3x | `Start-LocalModel.ps1 -CacheRamMiB 1024` (llama.cpp's host-RAM prompt cache defaulted to 8 GB) | chat model 6.6 → 5.5 GB at start, free RAM 1.1 → 2.8 GB |
| Speech-to-text and search embeddings used the CPU and the Arc GPU while the NPU (Intel AI Boost) sat idle | English and Hindi speech (`scripts/speech_server_ov.py`: encoder on the NPU, decoder on the CPU so the vocabulary prompt still works) and BGE-M3 search (`scripts/embedding_server_ov.py`) on the NPU, see 28_Voice_Chat.md and below | English 0.85-0.9 s per 5 s clip (whisper.cpp 1.4-2 s); Hindi 1.5-1.6 s; search question 0.08-0.1 s |

**Search model on the NPU (11 Dec 2026).** BAAI/bge-m3's ONNX export (downloaded with the owner's approval) was
converted to OpenVINO with int8 weights (nncf, 570 MB) and its tokenizer to an OpenVINO graph, so the server needs no
PyTorch. `Start-EmbeddingModel.ps1` uses it by default (`-Engine gpu` for llama.cpp). The NPU needs fixed sizes:
questions run in a 128-token shape loaded at start (0.08-0.1 s live). Guide texts up to 512 tokens run on a CPU copy
loaded for that batch and released after (~0.44 s per text), because each NPU shape holds ~1.1 GB (both shapes kept:
2.8 GB; now 1.87 GB) and loading a second NPU shape at run time beside the NPU speech servers failed ("driver is not
initialized"), which had switched the server to the CPU. Nothing is loaded onto the NPU after start now. The first
start compiles for ~4 minutes, later starts take seconds. The server reports `bge-m3-ov`, the launcher passes that on,
and the AI service embeds its guide texts (537 distinct) once for it (~4 min) instead of mixing vectors from two
engines; the cache keeps each engine's vectors, so switching back costs nothing.

| Check (42 route questions: the 18 paraphrase tests + golden set en/Hinglish) | route@1 | route@3 |
| --- | --- | --- |
| Words and concept map only | 40 | 40 |
| + llama.cpp BGE-M3 (GPU) | 33 | 40 |
| + OpenVINO BGE-M3 (NPU) | 34 | 40 |

Vectors agree with llama.cpp's at cosine 0.998-0.999. The 2 misses in every row are follow-ups ("what happens after
that?") that need the chat's current screen, which this check does not pass. Note for later: in this check the meaning
layer lowers route@1 against words alone (40 → 33/34) while leaving route@3 unchanged; worth a look before tuning.

Still open: translation keeps ~3.5 GB (PyTorch); IndicTrans2's custom code does not convert with optimum-intel
(needs `transformers.onnx`, removed in transformers 5). The NPU moves work off the CPU and GPU but does not save RAM
(three NPU servers: ~1.2 + 1.1 + 1.85 GB). Model-path answers are 7-21 s; the local 4B model on the Arc iGPU is the
limit.

## 10. Access cache, instant vendor lookups and prompt size (2026-12-11)

The owner asked for faster answers and for the user's role and access to be checked once at login and kept for fast
use with chat. Measured on this laptop:

| Finding | Fix | Result |
| --- | --- | --- |
| "What is the GSTIN of Guru Medico?" went to the model (14.2 s) | `vendor_desk.parse_field_question`: "<field> of <name>", "<name>'s <field>", "<name> ka <field> kya hai" answered from HIS, including "no vendor named X" and several matches | 0.97 s in the panel |
| Every chat request asked HIS for roles and menu first; once `getUserRoles` took 20.6 s, again 16.3 s on 11 Dec | `his_ai/access_cache.py` (below); the panel answers with the menu it already verified and refreshes it alongside the chat call (`menusToAnswerWith`) | the answer came in 0.97 s while HIS's role check took 16.3 s |
| Knowledge sent with each question: 3 guides x 700 characters | best guide 700, the two supporting ones 350 (`KNOWLEDGE_SUPPORT_CHARS`); same answers in an A/B on six how-to questions | ~175 fewer tokens, ~1.5 s per model question |
| In a long chat each model question read 1,600-1,900 new tokens (25-30 s): the history window slid by one turn per question, and the store loaded only the last 24 messages, so the prompt right after the cached system text changed every time | `history_window`: start counted from the conversation's start (`position` from `WorkspaceStore.get_history`), moved every 6 messages; past answers cut to 700 characters | 400-860 new tokens per question, 3-7 s reading + ~6 s writing (10 questions in one chat, 11 Dec) |
| All five AI servers + Chrome, VS Code, SQL Server left 254 MB free; the chat model was paged out (8 MB in RAM) and calls timed out | restarting the chat model brought free RAM to 5.7 GB | see "Memory" below |

**Access cache (`his_ai/access_cache.py`).** HIS stays the only source of access: the cache keeps what
`resolve_scope` returned (roles, authorized screens, chat rights), in memory, keyed by a SHA-256 of the login token plus
branch and role, at most 512 entries.

* Younger than 60 s: used as is. 60 s-10 min: used at once and refreshed from HIS in the background. Older or
  missing: checked with HIS before answering. Simultaneous requests share one HIS call.
* HIS refusing a refresh (role removed, session ended) deletes the entry at once. HIS unreachable keeps the last
  answer until it is 10 minutes old.
* Always checked with HIS (`fresh=True`): approval confirm and reconcile, MCP calls, admin endpoints, deleting a
  conversation or the memory, and the second check after a model answer (it takes seconds, so access may change
  during it). Code answers (vendor desk, navigation, glossary) use the cached access for that second check.
* So a permission removed in HIS stops writes immediately; read-only chat sees it within 60 s.
* `POST /internal/workspace/access/warm` (the header calls it when a role becomes active) and
  `POST /internal/workspace/access/forget` (logout) - see 13_API_Contracts.md.

Tests: `tests/test_access_cache.py` (12), `tests/test_prompt_speed.py`, `tests/test_vendor_tools.py`, frontend
`assistantAccess.test.ts`, `assistantNavigation.test.ts`.

**Measured and not adopted.** OpenVINO GenAI on the Arc GPU with the same GGUF model: 244-330 tokens/s reading at an
empty context and 14-16 tokens/s writing, the same as llama.cpp Vulkan (262 and 16 at an empty context; 119 and 13 at
a 5,000-token prefix), so there is no gain from switching. llama.cpp batch sizes 256-2048: within noise.

**Memory.** The chat model holds ~6.6 GB (model 2.3 GB, 12,288-token context ~1.8 GB, prompt cache 1 GB), translation
~3.5 GB, search ~1.9 GB, the two speech servers ~1.2 and 1.1 GB: ~14 GB of 16 GB. With the browser, VS Code and SQL
Server open, Windows pages the chat model out and answers stall. When Hindi is not needed, not starting the
translation and Hindi speech servers frees ~4.6 GB.

## Vendor follow-ups and "open" (11 Dec 2026, owner's chat)

* After a vendor is shown, "change contact no to ..." is handled by the vendor desk **before** the guided User Master
  workflow (`enterprise_agent.py`). Before, the user-edit rule took it and replied "couldn't find user `that user`".
* Follow-up edits accept stray commas and "to this number ...", "to the number ..." (`vendor_desk.parse_vendor_followup`).
* "vendor page open" opens the screen (a trailing "open" is an open command, `navigation._OPEN_SUFFIX`).
* Live replay of the owner's chat as Admin: open 2.5 s, details 0.7 s, both edits a confirmation card in 0.2-0.8 s
  (cards not confirmed).
* The reply panel no longer shows the internal "Support Engineer Reasoning" list (copied, it read as an empty
  "1. 2. 3. 4."); `thinkingSteps` stays in the API response for debugging.

## The assistant works the screen (11 Dec 2026, owner's demo video)

Owner decisions: edits happen on the screen; the user presses Save / Update.

* "change contact number of vendor rrb to 8808805046": Vendor Master opens, View Vendors, search, Edit on **rrb**,
  Contact Number typed and highlighted (2.5 s ring), steps shown live; reply in about 2 s; button reads **Update**.
  If the row cannot be opened, nothing is typed and the confirmation card is shown instead.
* "vendor Test Pharma contact 98... gstin 09... DL 20B..." (no "add"): read as a new vendor; the guided form presses the
  screen's **New Vendor** first (an open edit is never overwritten), then fills all four values in one turn
  (`guided_form.parse_inline_values`: field words without colons; the name stops at the first field word).
* Fixed on the way: a named vendor edit went to the User Master workflow when guided workflows run first
  (`workflow_engine.is_user_edit`); "add new vendor ... gst ..." was taken for a GST calculation; a plain **Update**
  button was not on the click block list (only "Update User"); list popups outside `<main>` (View Vendors) were not
  searched; a row match by substring could open the wrong vendor ("rrb" vs "Kerrb"), now an exact cell match wins.
* Not done yet: Patient Registration and User Master use the same step display and save watcher already (shared
  executor), but were not re-tested live; Purchase Order item rows need a new `fill_row` action (separate spike).

## Purchase Order rows on the screen (11 Dec 2026)

Live as Admin: "create PO for vendor rrb: paracetamol 100, dolo 50" -> Purchase Order opened, Type **PO By Supplier**,
Vendor **rrb**, PARACETAMOL added with QTY 100 (HIS filled rate 31.96), about 2 s to the first row. "dolo" matched five
items, so nothing was guessed: the reply listed them with one-click buttons; "Add DOLO 650MG TAB qty 50 to the PO"
added that row with vendor rrb. HIS computed the totals; nothing was saved.

Fixed on the way (shared executor, helps every screen): a `<label>` wrapping a `<select>` was read with all its option
texts, so "Type" matched "Store Type"; an exact label now wins over a longer one; a dropdown whose options HIS is still
loading gets up to 4 s (the vendor list); the item search's result list is looked up only next to the box.
Not covered yet: PO By PR (no item search; uses "Check Purchase Request"), Free QTY / discounts by voice or chat
beyond QTY and Rate.

## Owner's chats with the local model and Groq (11 Dec 2026, evening)

What went wrong, and what answers it now (all in code, before any model, about 1 s; `conversation_guard.py`):

| Message | Before | Now |
|---|---|---|
| "Thank you." / "Hello" / "bye" | an SOP from the knowledge search | short reply (`small_talk_reply`); skipped while a guided form is open |
| "Hello, open vendor master." | long text, no navigation | greeting removed first (`clean_question`), screen opens |
| "OPD, OPD, OPD ..." (voice noise) | dashboard summary | "I heard OPD repeated ... say it again" (`is_repeated_noise`) |
| "Vendor may be around here." | made-up answers ("Nothing has been saved") | "I didn't quite catch that" + choices (`unclear_reply`: a screen word, no task word, not a full screen name) |
| "OPD, P vendor, IT 15." / "RRVVendor IT 15" | stock-receiving SOP / invented "form filled except PinCode" | "IT 15" -> "ID 15", glued words split; vendor ID alone shows the vendor |
| "change GSTIN number" then "09AAACS1234A1Z8" | the model asked for the value 3 times | "What's the new **GSTIN** for **rrb** (ID 15)?" then the bare value is typed on screen (`answers_vendor_question`) |
| "change creadit day 60 days", "change contect 88...", "add pincode also 221405" | SOP dumps / card | typos fixed, no "to" needed; filled on screen |
| a vendor lookup the model left unanswered | "Vendors: 1 record(s)" | the vendor's details (`vendors_text`) |

Context: the model now gets `current_task` (record in focus, the question waiting for an answer, last screen steps;
`memory.current_task`, stored per reply as `metadata.screen`, labels only) and two prompt rules: describe a form only
from `screen_state`; never ask twice for a value the user gave, ask one short question when a message is unclear.
On screen, a second change to the vendor already open ("Already editing rrb") no longer reopens it, which reloaded it
from HIS and dropped what was just typed.

## Press Save from the chat, and the live training tour (11 Dec 2026, flabs demo)

Owner decision (2026-12-11, changes "the user presses Save"): after a fill, the reply shows **Press Save / Press
Update**. One click there and the assistant presses the screen's own button, so HIS validation, RBAC and audit run as
for a manual click; the save watcher then quotes HIS's toast. Rules (`saveWatcher.ts`):
- only the user's click in the chat presses it; the model's UI actions still cannot (`BLOCKED_BUTTON_RE`, backend
  sanitizer); never by voice;
- only plain `Save`, `Update`, `Create`, `Save changes`, `Save draft` buttons, enabled and visible, outside the
  assistant (an open popup's first). "Save Without Payment", Approve, Post, Delete never qualify;
- only on the screen that was filled and only the same button (Save that became Update is refused); otherwise the
  chat says why and nothing is clicked; offered on the latest reply only;
- `#root` is inert while the panel is expanded (our own modal), so that one inert is ignored; any other is not.

Live tour (`LiveTourCard.tsx`, `liveTour.ts`), in every screen training and the scripted walkthroughs: plays by
itself; for each part it outlines the field or button, shows the line **beside it on the screen** and in the panel
(newest first) and says it in the offline female voice, then moves on. Pause / Resume / Stop / voice off; opens the
screen first when needed. Lines: purpose, where the screen sits in the process, required fields, up to 6 optional
fields, up to 5 buttons, 2 rules, then "fill it in and press Save yourself". One sentence per part. Nothing is filled
or saved by the tour.

Vendor edits without the word "vendor" ("change rrb pincode 221405", "rrb ka pincode 221405 kar do") go to the screen
on Vendor Master or right after a vendor was shown (`parse_named_vendor_edit`); elsewhere they are not guessed.
