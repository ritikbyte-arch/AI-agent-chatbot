# HIS AI Agent

The HIS AI assistant service. Staff open **HIS AI** in the signed-in HIS header and ask in English or Hinglish. The agent explains screens and workflows, looks up live data with the user's own HIS permissions, and prepares changes that the user must approve. [Gap analysis and roadmap](../HIS_AI_Docs/23_Gap_Analysis_Review.md)

There is one service (`his_ai.native_workspace`) and one answer pipeline (`POST /internal/workspace/chat`). The rehearsal apps from phases 0–6 (synthetic gateway, Learning Lab, `/knowledge` and `/reply` routes) were moved to `../_archive/his_ai_rehearsals_2026-12-08/` on 2026-12-08.

| Module | Responsibility |
| --- | --- |
| `his_ai/native_workspace.py` | FastAPI service: HIS session and origin checks, chat (JSON or SSE), conversations, approvals, admin, model queue |
| `his_ai/enterprise_agent.py` | LangGraph graph: route → retrieve → guard → agent ⇄ tools, with a deterministic fallback |
| `his_ai/agent_loop.py` | System prompt, tool definitions shown to the model, tool execution, text-tool-call recovery |
| `his_ai/mcp_tools.py`, `domain_tools.py` | 36 curated tools. RBAC uses HIS menu routes. Read tools call fixed HisWebApi GET endpoints |
| `his_ai/forms.py` | Schema-driven write forms: required fields, pre-checks, approval preview, screen auto-fill |
| `his_ai/his_adapter.py` | HisWebApi client: scope resolution, sensitive-field stripping, row limits |
| `his_ai/model.py`, `model_queue.py` | OpenAI-compatible chat client (streaming, prompt-cache warm-up) and the fair request queue |
| `his_ai/knowledge/` | Platform knowledge, hybrid RAG, calculators, the reviewed workflow catalog |
| `his_ai/workspace_store.py` | SQLite store for conversations, approvals, audit log and admin switches |

## Run it locally

You need HisWebApi on port 5257 (Development profile, local SQL Express), Python 3.13 with the `.venv` in this folder, and `HIS_Frontend` with its dependencies installed.

1. Start the private models on the GPU (fast `qwen3-4b-instruct` and accurate `qwen3-8b`, loaded on demand):

   ```powershell
   .\scripts\Start-LocalModel.ps1
   ```

2. In another terminal, start the embedding model for meaning-based search (optional):

   ```powershell
   .\scripts\Start-EmbeddingModel.ps1
   ```

3. In a third terminal, start the HIS API, the AI service and the HIS frontend in `his-ai` mode. It turns on the local model and the embedding search when it finds them on ports 18080 and 18081:

   ```powershell
   .\scripts\Start-HisEnterpriseAi.ps1
   ```

4. Open `http://localhost:5173/GWSNHIS/`, sign in, and select **HIS AI**.

The full guide (manual start of each part, checks, troubleshooting) is [HIS_AI_Docs/24_Local_Run_Guide.md](../HIS_AI_Docs/24_Local_Run_Guide.md).

On first run the launcher creates `AI_WORKSPACE_SECRET` in the gitignored `.env`. It encrypts the API keys saved in the admin panel. Keep `.env` private and backed up: if the secret changes, saved keys must be entered again.

## Choosing the AI model (admin panel)

Administrators open **HIS AI → Administration → AI Model** and choose who answers:

| Provider | Needs | Notes |
| --- | --- | --- |
| Local model | the model server above | Private. Pick `qwen3-4b-instruct` (fast, ~16 tok/s here) or `qwen3-8b` (more accurate, ~8 tok/s). |
| Google Gemini | API key | Or `GEMINI_API_KEY` in the environment. Default model `gemini-3.5-flash-lite`. |
| OpenAI (ChatGPT) | API key | Pick a model after **Test connection** lists them. |
| Anthropic Claude | API key | Native Messages API with streaming. Default model `claude-sonnet-5-5`. |

- **Test connection** checks the key, lists the chat models and asks the chosen model for a one-word reply. **Save & use this model** switches the next question to it, with no restart.
- If a saved choice becomes unusable (key removed, secret changed), the service falls back to the deployment default instead of failing.
- Endpoints (administrator role only, audited, `Cache-Control: no-store`): `GET /internal/workspace/admin/ai-provider`, `POST .../ai-provider/test`, `POST .../ai-provider`.
- Security:
  - Keys are AES-GCM encrypted at rest (HKDF from `AI_WORKSPACE_SECRET`, bound to the provider name) and never returned. The UI shows only the last four characters.
  - Cloud base URLs are fixed in code, so a key can only go to its provider. The local server URL comes from deployment configuration, never the browser.
  - Provider error text is never relayed (it can echo the key); failures map to codes such as `INVALID_API_KEY`.
- Cloud providers are external: phone numbers, emails, Aadhaar, PAN and long IDs are masked before sending, but names and other tool results are not. Guided patient and user workflows always stay on the local model. Use a cloud provider only where hospital policy allows it.
- Patient registration always uses the guided form, with any provider. It asks every mandatory field first, then the optional ones:
  - Title (Gender follows from it), then Mobile.
  - State / District / City, matched to HIS masters with the branch default offered as a chip.
  - The model never fills or guesses these values.

## Private model

The agent calls an OpenAI-compatible chat-completions server with native tool calling. Patient data stays on the hospital network.

| Variable | Purpose |
| --- | --- |
| `AI_MODEL_BASE_URL` | Model server, for example `http://gpu-node.internal:8000/v1`. If unset, `http://127.0.0.1:$AI_MODEL_PORT/v1`. |
| `AI_MODEL_ID` | Served model name (`qwen3-4b-instruct` for the local setup below). |
| `AI_MODEL_API_KEY` | Optional bearer token configured on the model server. |
| `AI_AGENT_MODEL_TIMEOUT` | Per-call deadline in seconds (default 60). |
| `AI_WORKSPACE_SECRET` | Encrypts saved provider API keys (32+ characters; created by the launcher). |

**Workstation setup (Intel Core Ultra 7 155H, Arc iGPU, 16 GB).** `Start-LocalModel.ps1` runs the llama.cpp Vulkan build (b12939) in router mode with two models: Qwen3-4B-Instruct-2507 Q4_K_M (`qwen3-4b-instruct`) and Qwen3-8B Q4_K_M (`qwen3-8b`). Only one is kept in memory (`--models-max 1`); switching loads the other in a few seconds. Use `-FastOnly` to serve just the 4B model. Everything is kept in `%LOCALAPPDATA%\HIS_AI`, and each model file is SHA-256 checked before the server starts. Measured on 2026-12-08:

| | CPU build (before) | Arc GPU (now) |
| --- | --- | --- |
| Prompt reading | ~20 tok/s | 217 tok/s short, ~85 at a 6k-token context |
| Writing | ~3.6 tok/s | ~18 tok/s short, ~10 at a 6k-token context |
| "How many admissions and discharges are there today?" in the browser | ~170 s | 26 s |

- Flash attention stays off because it is slower on this iGPU at long contexts.
- Qwen3-8B writes at ~8 tok/s against ~16 for the 4B (short answers, through the router). Choose it for harder multi-step questions.
- For a hospital deployment, serve a larger model (30B class) on a GPU server with vLLM (`--enable-auto-tool-choice` and the model family's tool parser), and point `AI_MODEL_BASE_URL` at it.

**What keeps answers fast:**
- **Compact tool schemas.** The model sees tool names, types, enums and hints. Validation limits and API paths are left out, because every call is re-validated against the full schema on the server. This took the tools from 5,040 to about 4,000 tokens.
- **Prompt-cache warm-up.** When a user opens the assistant (`GET /internal/workspace/proactive`), the service sends the model that user's system prompt and permitted tools while the model is idle. The question then only processes its own text. The warm-up is skipped when the model is busy or external.
- **Stable prefix.** Tools are offered in registry order, and the system prompt comes first, so llama.cpp and vLLM reuse the cached prefix on later turns.

**Deployment default.** Until an administrator chooses a provider, the model from the environment answers: the local model, or Gemini with `AI_NATIVE_ANSWER_PROVIDER=gemini` and `GEMINI_API_KEY`.

## How the chat works

- **Permissions:** the model sees only the tools the user's HIS role permits. Branch and role come from the verified HIS session, never from the model. Every tool call is re-checked against its schema and the user's permissions.
- **Writes:** writes (register patient, create user or role, change access) only create an approval preview. The agent collects the required fields one at a time, runs the required pre-check (duplicate patient search, or the role and user list), and the preview opens and fills the matching HIS screen.
- **Guided filling on any screen:** "add new vendor", "naya bank add karo" or "fill this form" opens the screen (only within the user's menu), asks its required fields first, then optional ones, checks each answer by type and fills it on the screen. The user clicks the screen's own Save; the agent never saves. See `his_ai/guided_form.py`.
- **Screen review:** "review my form" / "why can't I save?" with an open form is answered in code from the screen structure (errors on screen, empty required fields, rules, next process step), never the values. See `his_ai/screen_review.py`.
- **Memory:** "Remember that …", "What do you remember about me?" and "forget …" keep up to 30 notes per user, branch and role (contact details and IDs masked). The model sees them, and the user's earlier questions in a long chat, only as untrusted context. `GET` / `DELETE /internal/workspace/memory` list and clear them. See `his_ai/memory.py`.
- **Platform knowledge:** `scripts/extract_platform_knowledge.py` builds `fixtures/native/full_platform_knowledge.json` from the frontend and backend registries, including every yup rule message per field and an error catalogue (`validation_messages`). Run it again after screens or schemas change.
- **Reworded and Hinglish questions:** `his_ai/knowledge/concepts.py` maps everyday words ("paisa wapas", "supplier", "chutti") to HIS terms and screens inside RBAC. Optional embedding ranking (`his_ai/knowledge/semantic.py`) turns on with `AI_EMBEDDING_URL` (loopback only) and `AI_EMBEDDING_MODEL`; `AI_EMBEDDING_API_KEY` is optional and `AI_SEMANTIC_WEIGHT` defaults to 1.0. Start the private BGE-M3 server with `scripts/Start-EmbeddingModel.ps1` (port 18081), then set `AI_EMBEDDING_URL=http://127.0.0.1:18081` and `AI_EMBEDDING_MODEL=bge-m3`. Guide vectors are cached at `AI_EMBEDDING_CACHE_PATH` (default `%LOCALAPPDATA%\HIS_AI\cache\embeddings.sqlite3`); delete it if the model file changes under the same name.
- **SOP drafts:** `scripts/draft_sops.py` turns that catalog, the process pipelines and `scripts/sop_profiles.py` into a draft guidance release (`fixtures/native/sop-drafts.json`) and review files (`HIS_AI_Docs/SOP_Drafts/`). Drafts are used only after a module owner reviews them and the release is published with a review record.
- **Training:** `GET /internal/workspace/training/catalog` lists every screen in the user's verified HIS menu plus the process pipelines; locked stages have `available: false` and no route. `GET /internal/workspace/training/course?route=` returns one screen's course and where it sits in each process (403 outside the menu). Chat requests like "Train me on the procurement process" return `trainingHub` with a fixed answer and no model call. Pipelines are defined in `his_ai/training.py`.
- **Streaming:** with `"stream": true` the chat streams server-sent events: `status`, `queued` (with position), `tool` (name and title), `delta` (answer text as the model writes it), `reset` (withdraws text written before a tool call), then `done` with the full payload or `error` with a code such as `WORKSPACE_MODEL_BUSY`. Tool calls that a small model writes as text are recognized and run as tool calls.
- **Queue:** `AI_NATIVE_MODEL_CONCURRENCY` requests run at once (default 1). Up to `AI_NATIVE_MODEL_QUEUE` more (default 8) wait in arrival order for at most `AI_NATIVE_MODEL_QUEUE_WAIT` seconds (default 45). A closed browser request cancels its model call.
- **Fallback:** without a model, or when the model fails, the agent answers deterministically. The panel offers a retry when the service is unavailable.
- **Request checks:** bodies over 16 KiB are rejected before any HIS or model call. Requests from another origin, a missing bearer token or an unknown field are rejected too. HIS menu access is checked again before an answer is released.

## Publish reviewed workflow guides

Point `AI_NATIVE_WORKFLOW_CATALOG` at the catalog directory for the deployment. The catalog holds platform guidance that is safe to show to anyone who can open the screen. A release is staged, reviewed against its content digest, then published. The agent reads the active release on every question, and an answer is withheld if the release changes mid-answer.

```powershell
$release = uv run --locked python -m his_ai.knowledge.workflow_catalog --catalog $catalog stage $manifest
uv run --locked python -m his_ai.knowledge.workflow_catalog --catalog $catalog publish $release --review-record $reviewRecord
uv run --locked python -m his_ai.knowledge.workflow_catalog --catalog $catalog active
```

Use `rollback <digest>` to restore a previously reviewed release. Example manifests are in `fixtures/native/` (Purchase Order, Purchase Request, laboratory, appointment and theatre, pharmacy).

## Tests

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m ruff check his_ai tests scripts
.\.venv\Scripts\python.exe -m mypy his_ai
```

CI (`.github/workflows/checks.yml`) runs the same checks on Windows and Linux.

**Golden evaluation.** `fixtures/native/golden-set.json` holds staff questions (English and Hinglish), each with what the agent must do: intent, the screen guide to retrieve, the live tool to call, screens to refuse, and text that must be masked. Score the current build, with no model or HIS server needed:

```powershell
.\.venv\Scripts\python.exe -m his_ai.knowledge.golden
```

It prints a JSON report per language with the failing cases. It exits 1 when a metric misses its threshold (`--min-intent`, `--min-route-at-1`, and so on) and 2 for a malformed case file. `tests/test_golden_eval.py` runs the shipped set in every test run. Add real staff questions to the file as they are collected.

**Unknown write outcomes.** If HIS times out or drops the connection during a confirmed write, the approval becomes `unknown` and the API returns 202 `HIS_WRITE_OUTCOME_UNKNOWN`. The write is never re-run, and confirming it again returns 409. `POST /internal/workspace/approvals/reconcile` (same body as confirm, nonce required) is a status check: 200 with the receipt if the write is known to have run, 202 while it is still unknown, 404 otherwise. While it stays unknown, staff must check the record in HIS before trying again.

## Container

`Dockerfile` builds the chat service. `compose.yaml` runs it with host networking next to HisWebApi and the model server, because the service reaches both on loopback. Set `AI_WORKSPACE_SECRET` in local configuration. The container setup has not been run yet.
