# Run HIS and the AI agent locally

**Checked on this laptop:** 9 December 2026. All commands are PowerShell. Paths assume the project is at `C:\Users\ritik\OneDrive\Desktop\HIS_Gravity`.

## 1. What runs where

| Part | Folder | Address | Started by |
| --- | --- | --- | --- |
| Database | SQL Server `GRAVITY\SQLEXPRESS`, database `GWT_HIS_API` | — | Windows service (always on) |
| HIS backend API (.NET) | `HisWebApi` | http://127.0.0.1:5257 (Swagger: `/swagger`) | launcher, step 3 |
| Local chat model (Qwen3 4B / 8B) | `HIS_AI_Agent\scripts\Start-LocalModel.ps1` | http://127.0.0.1:18080 | step 1 |
| Embedding model (BGE-M3, meaning-based search; runs on the NPU when set up) | `HIS_AI_Agent\scripts\Start-EmbeddingModel.ps1` | http://127.0.0.1:18081 | step 2 |
| Speech model (Whisper small, voice chat; runs on the NPU when set up) | `HIS_AI_Agent\scripts\Start-SpeechModel.ps1` | http://127.0.0.1:18082 | step 2b (optional) |
| Hindi speech model (Hindi voice chat; runs on the NPU when set up) | `HIS_AI_Agent\scripts\Start-SpeechModel.ps1 -Language hi` | http://127.0.0.1:18083 | step 2c (optional) |
| Translation model (Hindi chat, IndicTrans2) | `HIS_AI_Agent\scripts\Start-TranslationModel.ps1` | http://127.0.0.1:18084 | step 2c (optional) |
| AI agent (FastAPI) | `HIS_AI_Agent` | a free loopback port the launcher picks (8765 if started by hand) | launcher, step 3 |
| HIS frontend (React + Vite) | `HIS_Frontend` | **http://localhost:5173/GWSNHIS/** | launcher, step 3 |

The browser talks only to the frontend. Vite forwards `/GWSNHIS/api/...` to the HIS API and `/GWSNHIS/_his-ai/...` to the AI agent.

## 2. One-time setup

Everything below is already done on this laptop. Use it on a new machine, or if a folder was deleted.

| Need | Check | Install / fix |
| --- | --- | --- |
| SQL Server Express with `GWT_HIS_API` restored | `Get-Service 'MSSQL$SQLEXPRESS'` shows Running | Start it: `Start-Service 'MSSQL$SQLEXPRESS'` (admin PowerShell) |
| .NET runtime | `dotnet --list-runtimes` | The API targets .NET 8 and runs on the installed .NET 10 with `--roll-forward Major` |
| Node.js | `node -v` | Then once: `cd HIS_Frontend; npm install` |
| Python environment for the agent | `Test-Path HIS_AI_Agent\.venv\Scripts\python.exe` | See section 7, "Python environment" |
| Model files | `Get-ChildItem $env:LOCALAPPDATA\HIS_AI\models` lists `Qwen3-4B-Instruct-2507-Q4_K_M.gguf`, `Qwen3-8B-Q4_K_M.gguf`, `bge-m3-q8_0.gguf`, `ggml-small-q8_0.bin` (voice), `ggml-hindi-small-q8_0.bin` and `indictrans2` (Hindi) | The start scripts check each file's SHA-256 before loading it |

The backend runs the already-built `HisWebApi\bin\Debug\net8.0\HISWEBAPI.dll`. After changing backend C# code, rebuild it first:

```powershell
cd C:\Users\ritik\OneDrive\Desktop\HIS_Gravity\HisWebApi
dotnet build
```

## 3. Start everything (normal way: 3 terminals)

Open three PowerShell windows. Start them in this order: the launcher in step 3 detects the two model servers only if they are already running.

**Terminal 1: local chat model.** Wait until it prints that it is listening on port 18080.

```powershell
cd C:\Users\ritik\OneDrive\Desktop\HIS_Gravity\HIS_AI_Agent
.\scripts\Start-LocalModel.ps1
```

**Terminal 2: embedding model.** Wait for `listening on http://127.0.0.1:18081` (on the NPU the very first start compiles for ~4 minutes).

```powershell
cd C:\Users\ritik\OneDrive\Desktop\HIS_Gravity\HIS_AI_Agent
.\scripts\Start-EmbeddingModel.ps1
```

**Terminal 2b (optional): speech model for voice chat.** Without it the chat works as before and hides the microphone
button. See [28_Voice_Chat.md](28_Voice_Chat.md).

```powershell
cd C:\Users\ritik\OneDrive\Desktop\HIS_Gravity\HIS_AI_Agent
.\scripts\Start-SpeechModel.ps1
```

**Terminals 2c (optional): Hindi.** The translation model makes the chat's **हिन्दी (Hindi)** language work; the Hindi
speech model adds spoken Hindi. See "Hindi" in [28_Voice_Chat.md](28_Voice_Chat.md).

```powershell
cd C:\Users\ritik\OneDrive\Desktop\HIS_Gravity\HIS_AI_Agent
.\scripts\Start-TranslationModel.ps1
```

```powershell
cd C:\Users\ritik\OneDrive\Desktop\HIS_Gravity\HIS_AI_Agent
.\scripts\Start-SpeechModel.ps1 -Language hi
```

**Terminal 3: HIS backend, AI agent and frontend, in one command.**

```powershell
cd C:\Users\ritik\OneDrive\Desktop\HIS_Gravity\HIS_AI_Agent
.\scripts\Start-HisEnterpriseAi.ps1
```

It is ready when it prints:

```text
Local LLM detected on http://127.0.0.1:18080/health (qwen3-4b-instruct).
Embedding model detected on http://127.0.0.1:18081 (bge-m3-ov).   <- "bge-m3" when it runs on llama.cpp (-Engine gpu)
Speech model detected on http://127.0.0.1:18082 (voice chat on).
Translation model detected on http://127.0.0.1:18084 (Hindi chat on).
Hindi speech model detected on http://127.0.0.1:18083 (Hindi voice on).
HisWebApi is ready (GWT_HIS_API connected).
Native HIS and workspace assistant ready at http://localhost:5173/GWSNHIS/
```

Then open **http://localhost:5173/GWSNHIS/**, choose the branch, sign in with your HIS user, and open the **HIS AI** assistant from the header.

If PowerShell refuses to run the scripts ("running scripts is disabled"), allow local scripts for your user once:

```powershell
Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
```

Options for the launcher:

| Option | Default | Use |
| --- | --- | --- |
| `-HisPort` | 5257 | HIS API port |
| `-FrontendPort` | 5173 | Frontend port |
| `-ModelPort` | 18080 | Local chat model port (0 = don't use it) |
| `-EmbeddingPort` | 18081 | Embedding server port (0 = word search only) |
| `-SpeechPort` | 18082 | Speech server port (0 = voice chat off) |
| `-HindiSpeechPort` | 18083 | Hindi speech server port (0 = Hindi voice off) |
| `-TranslationPort` | 18084 | Translation server port (0 = Hindi chats answer in English) |
| `-ModelId` | `qwen3-4b-instruct` | `qwen3-8b` for the slower, more accurate model |
| `-Check` | off | Start, run the health checks, then stop |

The models are optional. Without them the agent still starts: choose Gemini, OpenAI, Claude or Groq in **HIS AI Administration > AI Model**, or it answers from its built-in knowledge only.

## 4. Stop everything

- Terminal 3: press `Ctrl+C`. This stops the frontend, the AI agent and the HIS API together.
- Terminals 1 and 2: press `Ctrl+C`.

## 5. Check that it works

```powershell
# HIS API: expect 200
(Invoke-WebRequest http://127.0.0.1:5257/swagger/v1/swagger.json -UseBasicParsing).StatusCode
# Frontend: expect 200
(Invoke-WebRequest http://localhost:5173/GWSNHIS/ -UseBasicParsing).StatusCode
# Model servers: expect 200 each
(Invoke-WebRequest http://127.0.0.1:18080/health -UseBasicParsing).StatusCode
(Invoke-WebRequest http://127.0.0.1:18081/health -UseBasicParsing).StatusCode
# Chat model really generates (a 200 from /health alone does not prove it): expect a reply within a few seconds
Invoke-RestMethod -Method Post http://127.0.0.1:18080/v1/chat/completions -ContentType 'application/json' -TimeoutSec 30 -Body '{"model":"qwen3-4b-instruct","max_tokens":1,"messages":[{"role":"user","content":"Reply with OK."}]}'
# AI agent: privateModelHealth.state should be "ok" (it is "unknown" on the first call, while the first check runs)
(Invoke-RestMethod http://127.0.0.1:8765/health/ready).privateModelHealth
```

### How the agent checks the local model

The model server can answer `GET /health` with `{"status":"ok"}` while every chat request hangs. On 9 Dec 2026 even a 5-token reply timed out after 60 s, and the server log showed only `cancel task` lines. So the AI agent checks real generation:

- **Generation probe.** The agent asks the local model for a 1-token reply with a hard limit of 20 s. The probe runs in the background, never as part of a user's question. It starts only when no question is being answered or waiting, so it never delays a user. A result is trusted for 60 s. The next probe starts when `/health/ready` or the AI Model admin page is opened after that.
- **Real answers count too.** A local answer that completes marks the model `ok`. A timeout, a connection failure or a server error (5xx) marks it `degraded` at once. A refused request (4xx, for example a prompt that is too long) changes nothing.
- **Where it shows.**
  - `GET /health/ready` returns `privateModelHealth` with `state` (`unknown`, `ok` or `degraded`), `code` (for example `PROVIDER_TIMEOUT`), `source` (`probe` or `chat`) and `checkedAt` (UTC).
  - When the local model is the active provider and is degraded, `status` is `degraded`. The endpoint still returns HTTP 200, because the service runs and an administrator can switch provider.
  - **HIS AI Administration > AI Model** shows the local model as **Not responding**.
  - The agent log has one warning when the model becomes degraded, naming the error code, and an info line when it recovers. Question text is never logged.
- **Launcher.** After `/health` succeeds, `Start-HisEnterpriseAi.ps1` asks for one token, allowing 30 s. If no reply comes, it warns "reports healthy but did not generate". It still starts, and the agent keeps checking.
- The first request after the model server starts, or after switching between the 4B and 8B models, includes loading the model, which takes a few seconds. A single `PROVIDER_TIMEOUT` right after a switch clears on the next check.

In the app, ask the assistant "How do I create a purchase order?". The answer should cite Purchase Order. Terminal 2 then shows a `/v1/embeddings` request, which proves the meaning-based search is on.

## 6. Start each part by hand (for debugging)

Use this when you want each part's log in its own window. Stop the launcher first; the ports must be free. Start the two model servers as in section 3, then:

**Terminal A: HIS backend API**

```powershell
cd C:\Users\ritik\OneDrive\Desktop\HIS_Gravity\HisWebApi
$env:ASPNETCORE_ENVIRONMENT = 'Development'
dotnet --roll-forward Major bin\Debug\net8.0\HISWEBAPI.dll --urls http://127.0.0.1:5257
```

**Terminal B: AI agent on port 8765**

```powershell
cd C:\Users\ritik\OneDrive\Desktop\HIS_Gravity\HIS_AI_Agent
$env:AI_WORKSPACE_SECRET = ((Get-Content .env | Select-String '^AI_WORKSPACE_SECRET=').Line -split '=', 2)[1]
$env:AI_WORKSPACE_DB_PATH = "$PWD\state\his-workspace.sqlite3"
$env:AI_NATIVE_HIS_PORT = '5257'
$env:AI_NATIVE_FRONTEND_PORT = '5173'
$env:AI_MODEL_PORT = '18080'
$env:AI_MODEL_ID = 'qwen3-4b-instruct'
$env:AI_NATIVE_ANSWER_PROVIDER = 'private'
$env:AI_EMBEDDING_URL = 'http://127.0.0.1:18081'
$env:AI_EMBEDDING_MODEL = 'bge-m3'
.\.venv\Scripts\python.exe -m uvicorn his_ai.native_workspace:from_environment --factory --host 127.0.0.1 --port 8765
```

**Terminal C: frontend, connected to the API and the agent**

```powershell
cd C:\Users\ritik\OneDrive\Desktop\HIS_Gravity\HIS_Frontend
$env:HIS_AI_DEV_FRONTEND_PORT = '5173'
$env:HIS_AI_DEV_API_PORT = '5257'
$env:HIS_AI_DEV_AGENT_PORT = '8765'
npx vite --mode his-ai
```

To run the frontend **without** the AI assistant (plain HIS), use `npm run dev` in `HIS_Frontend`. It calls the API at `VITE_API_BASE_URL` from `HIS_Frontend\.env` (`http://localhost:5257/api`).

## 7. Troubleshooting

| Problem | Cause and fix |
| --- | --- |
| `HisWebApi did not become ready on port 5257` | SQL Server is stopped or the port is taken. Check `Get-Service 'MSSQL$SQLEXPRESS'`, then `Get-NetTCPConnection -LocalPort 5257` to find what holds the port. |
| `address already in use` / port busy | An old copy is still running. Find the process with `Get-NetTCPConnection -LocalPort 5173 -State Listen` (or 5257, 8765, 18080, 18081, 18082, 18083, 18084), and stop it with `Stop-Process -Id <OwningProcess>`. |
| Launcher says "No local model on port 18080" | Terminal 1 was not ready yet. Wait for it, then restart terminal 3. |
| Launcher says "No embedding server on port 18081" | Same for terminal 2. The agent still works, with word search only. |
| A model start script stops with a SHA-256 error | The model file is damaged or replaced. Download it again; never skip the check. |
| Chat says the provider key is missing after a restart | `HIS_AI_Agent\.env` (`AI_WORKSPACE_SECRET`) changed or was deleted, so saved keys can't be decrypted. Enter the key again in **HIS AI Administration > AI Model**, and back up `.env`. |
| The first start after a knowledge change is slow (about 2.5 minutes) | The embedding model is building guide vectors. They are cached in `%LOCALAPPDATA%\HIS_AI\cache\embeddings.sqlite3`, so the next start takes under a second. |
| Answers come back as plain guide text, never from the model | The local model is slower than the agent's timeout. Set `AI_AGENT_MODEL_TIMEOUT=180` (seconds) in `HIS_AI_Agent\.env` and restart terminal 3. On an integrated GPU, local answers take 35–90 s. |
| Answers are very slow or fail; AI Model shows the local model as **Not responding**, `privateModelHealth.state` is `degraded`, or the launcher warns "reports healthy but did not generate" | The model server is up but stuck: `/health` still says ok, but it no longer generates. Its log often shows only `cancel task` lines. Stop terminal 1 with `Ctrl+C` and start `Start-LocalModel.ps1` again. The agent notices the recovery within a minute, or at the next answer. Until then, an administrator can switch to a cloud provider in **HIS AI Administration > AI Model** if hospital policy allows it. |
| Assistant answers "busy" | The local model handles one request at a time; others queue for up to 45 s. Wait, or use the 4B model. |
| Python environment broken or missing | Rebuild it from the lock file (see "Python environment" below). |

### Python environment

The agent's environment `HIS_AI_Agent\.venv` uses a permanent Python 3.13.18 at `%APPDATA%\uv\python\cpython-3.13.18-windows-x86_64-none`, installed with uv (installed with winget, `astral-sh.uv`). It was rebuilt on 9 December 2026; before that it depended on a Python in `%TEMP%`, which Disk Cleanup could delete.

To rebuild it (for example after a Python problem), stop the launcher first, then in a **new** PowerShell window:

```powershell
cd C:\Users\ritik\OneDrive\Desktop\HIS_Gravity\HIS_AI_Agent
Rename-Item .venv .venv.backup
uv sync --locked --link-mode=copy --python "$env:APPDATA\uv\python\cpython-3.13.18-windows-x86_64-none\python.exe"
.\.venv\Scripts\python.exe -m pytest -q
```

`--link-mode=copy` is needed because the project is inside OneDrive, which does not allow hard links. When the tests pass, delete `.venv.backup`. If Python itself is missing, install it first with `uv python install 3.13.18`.

## 8. Where things are stored

| What | Where |
| --- | --- |
| AI chat history, approvals, settings, saved provider keys (encrypted) | `HIS_AI_Agent\state\his-workspace.sqlite3` |
| Secret that encrypts the saved keys | `HIS_AI_Agent\.env` (`AI_WORKSPACE_SECRET`). Keep it private and backed up; never commit it. |
| Model files | `%LOCALAPPDATA%\HIS_AI\models` |
| Embedding vector cache | `%LOCALAPPDATA%\HIS_AI\cache\embeddings.sqlite3` |
| Launcher logs for the AI agent and frontend | `%TEMP%\his-ai-native-workspace-*\language.log` and `frontend.log` (deleted when the launcher stops) |
