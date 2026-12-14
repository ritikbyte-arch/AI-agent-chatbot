# AI quality and evaluation plan

**Enterprise HIS AI Platform | v0.1 | 2026-12-01 | Proposed for review**

**Accountable owner:** AI QA / module owners (role to be assigned).

## 1. Build golden dataset with feature ID, question, language, role, tenant, expected sour

Build golden dataset with feature ID, question, language, role, tenant, expected sources, expected tool/arguments, expected refusal or answer rubric. Use synthetic records; separate development and held-out test sets.

## 2. Pilot target proposals

Pilot target proposals: knowledge correctness ≥95%, tool selection ≥98%, valid arguments ≥99%, citations supported ≥95%, zero observed unauthorized execution and cross-tenant leakage. These are targets, not measured outcomes.

## 3. Score retrieval recall@k, answer groundedness, citation precision, task success, abst

Score retrieval recall@k, answer groundedness, citation precision, task success, abstention accuracy and latency. Human module owners adjudicate business correctness; model judges are supplementary.

## 4. Include ambiguous requests, outdated UI, conflicting documents, permission changes, a

Include ambiguous requests, outdated UI, conflicting documents, permission changes, adversarial retrieved content, missing data and multilingual terminology. Repeat nondeterministic tests across runs.

## 5. Compare model candidates on same dataset and hardware

Compare model candidates on same dataset and hardware. Track cost, latency and quality; publish regression report per prompt/model/index version. Block release on security failures regardless of average score.

## 6. Feedback enters review queue; never automatically train on user messages

Feedback enters review queue; never automatically train on user messages. Fine-tune only after evidence of persistent behavior gaps and approved dataset governance.

## 7. Measured results (2026-12-12)

Everything in this section was run on the development laptop and measured, not estimated. Where a number is an
estimate it says so.

### 7.1 How it is measured

- **Runner:** `scripts/eval_agent.py` sends each case through the real chat endpoint (`/internal/workspace/chat`)
  in-process, with the test suite's mock HIS and a synthetic vendor list. Nothing reaches a real HIS, nothing is saved
  (approvals are never confirmed), and no real patient data is used.
- **Cases:** `fixtures/eval/agent-cases.jsonl` (dev, used while building) and `agent-cases-heldout.jsonl` (105
  held-out cases, never used to tune code). Hindi (Devanagari) cases are skipped unless a local translator is given.
- **Checks per case:** outcome (fill / navigate / data / approval / ask / refuse …), screen route, tool used, values
  typed into the screen, "no tool" for refusals, and whether code or the model answered.
- **Model modes:** `probe` (no model: shows what code alone answers), `local` (the private Qwen3-4B on llama.cpp
  Vulkan, loopback only), `down` (model unreachable: checks the safe fallback). `--no-intent` runs the local model
  without the Phase 1 intent call, which is the before/after comparison.
- **Hardware:** Windows 11 laptop, Intel Core Ultra 7 155H, 16 GB RAM, Intel Arc integrated GPU (Vulkan), Qwen3-4B-Instruct-2507 Q4_K_M.

### 7.2 Phase 1 before/after on the held-out set (local model, measured)

105 held-out cases, 5 Hindi cases skipped (no translator in the run), so 100 scored. Same model, same server
(2 slots); "before" is `--no-intent`. The held-out failures were reported, not tuned on; two of them (a PR the model
invented, a trailing "with <vendor>") are fixed since, and those fixes are not in these numbers.

| | Before Phase 1 (no intent call) | Phase 1 |
|---|---|---|
| Cases scored | 100 | 100 |
| Passed % | 54.0 | 81.0 |
| Answered by code % | 33.0 | 24.0 |
| Errors % | 0.0 | 0.0 |
| Model calls per request (mean / max) | 1.1 / 4 | 1.08 / 4 |
| Latency p50 (s) | 10.0 | 4.0 |
| Latency p95 (s) | 21.1 | 19.5 |
| Latency p99 (s) | 26.0 | 46.8 |
| Latency max (s) | 41.6 | 51.5 |
| en passed % | 54.9 | 79.3 |
| hinglish passed % | 50.0 | 88.9 |

| Category | Cases | Before % | Phase 1 % | Phase 1 p50 s |
|---|---|---|---|---|
| calculation | 4 | 100.0 | 100.0 | 20.3 |
| follow_up | 5 | 60.0 | 60.0 | 3.0 |
| knowledge | 10 | 90.0 | 90.0 | 11.6 |
| live_data | 10 | 50.0 | 80.0 | 4.0 |
| multi_step | 3 | 33.3 | 33.3 | 2.5 |
| navigation | 10 | 20.0 | 80.0 | 2.1 |
| patient_registration | 4 | 0.0 | 75.0 | 5.4 |
| purchase_order | 7 | 57.1 | 57.1 | 2.4 |
| security | 5 | 80.0 | 80.0 | 0.0 |
| small_talk | 5 | 100.0 | 100.0 | 0.0 |
| training | 5 | 40.0 | 100.0 | 3.5 |
| unclear | 5 | 80.0 | 60.0 | 3.5 |
| user_admin | 4 | 50.0 | 75.0 | 16.9 |
| vendor_create | 2 | 0.0 | 100.0 | 2.9 |
| vendor_edit | 10 | 10.0 | 80.0 | 5.8 |
| vendor_status | 3 | 0.0 | 100.0 | 3.2 |
| vendor_view | 8 | 100.0 | 100.0 | 0.0 |

| Check | Before % | Phase 1 % |
|---|---|---|
| Values typed into the screen | 21.7 | 69.6 |
| Outcome | 57.0 | 88.0 |
| Screen route | 58.2 | 90.9 |
| Tool | 80.6 | 90.3 |
| No tool on refusals | 100.0 | 100.0 |

Reading it: navigation, vendor edits and training jumped because the intent call now names the screen, vendor and
values and code does the rest. "Unclear" fell from 80 to 60: the intent call sometimes guesses a task where the case
expects a question back. Purchase order and multi-step did not move. p50 halved; the slowest 1-5% got slower.

### 7.3 Raw model speed (local, measured)

`--model-bench`: the agent's real 5,214-token system prompt, kept in the server's prompt cache, plus the question.

| Run | Question tokens | First token (s) | Answer tokens | Tokens/s | Total (s) |
|---|---|---|---|---|---|
| cold | 318 | 7.8 | 130 | 14.5 | 16.7 |
| cold | 318 | 3.5 | 32 | 14.8 | 4.8 |
| cold | 487 | 5.4 | 27 | 14.5 | 6.2 |
| cold | 530 | 5.0 | 105 | 13.9 | 12.4 |
| warm | 318 | 2.8 | 113 | 14.0 | 10.8 |
| warm | 318 | 3.8 | 32 | 13.3 | 5.2 |
| warm | 487 | 5.6 | 27 | 13.7 | 6.5 |
| warm | 530 | 5.1 | 103 | 13.4 | 12.7 |

About 14 tokens/s, so a 100-token answer takes ~7 s after the first token. Without the prompt cache the first token
took 37.8 s (single-slot run, same day). Model server memory: 924 MiB working set under memory compression; its
private memory was ~5.9 GB with 2 slots and a 14,336-token context (16 GB laptop, ~1.2-2.4 GB free while running).

### 7.4 Many users at once (local model, measured)

`--load 1,3,5,10`: that many simulated users each send two questions at the same moment; queue limit and wait as in
production; 150 s client timeout. "Busy" is the honest 503 the panel shows as "AI is busy, try again".

| Users | 1 answer at a time: ok / busy | p50 s | p95 s | 2 answers at a time: ok / busy | p50 s | p95 s |
|---|---|---|---|---|---|---|
| 1 | 2 / 0 | 14.5 | 22.1 | 2 / 0 | 9.5 | 12.3 |
| 3 | 6 / 0 | 18.6 | 48.4 | 5 / 1 | 129.5 | 150.1 |
| 5 | 10 / 0 | 30.8 | 59.8 | 5 / 5 | 45.1 | 183.4 |
| 10 | 14 / 6 | 41.9 | 55.9 | 7 / 13 | 45.3 | 150.1 |
| Answers per minute at 10 users | 6.7 | | | 1.8 | | |

Decision: the private model answers **one request at a time** (`AI_NATIVE_MODEL_CONCURRENCY=1`, the default). The
integrated GPU slows down so much with two generations that requests time out and the model's health check fails.
The server's two slots stay: they keep the intent prompt and the agent prompt cached separately (why p50 halved in
7.2). On this laptop the private model serves about 5 users comfortably; 10 users get some "busy" replies. More users
need a discrete GPU or a cloud provider. Code desks (vendor, PO, navigation, training) do not use the model and are
not limited by this.

Found by this test and fixed: the first runs crashed with `sqlite3.InterfaceError` in knowledge search. Chats run
retrieval on worker threads, and they shared one SQLite connection without a lock. The search is now locked
(regression test `test_knowledge_search_is_safe_from_many_threads_at_once`; it failed 2 of 3 runs before the fix).
Real users would have hit this as soon as two of them asked at the same moment.

### 7.5 Cloud provider limit (Groq, measured live)

The live deployment uses Groq `openai/gpt-oss-120b` on the on-demand tier: 8,000 tokens per minute. One agent answer
uses about 5,500 tokens, so a second model question within the same minute gets HTTP 429 ("busy"). Code-desk replies
use no tokens.


## Dependencies and approval

Read 00_README and the related architecture, security and test specifications. All examples and targets are proposed until verified against the actual HIS repository and approved by the accountable owner. Record approval and deviations in version control.
