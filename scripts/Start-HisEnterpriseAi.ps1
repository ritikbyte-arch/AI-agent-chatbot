<#
.SYNOPSIS
    Launch the complete integrated HIS platform:
    1. HisWebApi (.NET 8) connected to GRAVITY\SQLEXPRESS -> GWT_HIS_API
    2. Enterprise HIS AI Service (FastAPI + LangGraph + Hybrid RAG + MCP)
    3. HIS_Frontend (React + Vite in his-ai mode)
#>
param(
    [int]$HisPort = 5257,
    [int]$FrontendPort = 5173,
    [int]$ModelPort = 18080,
    [int]$EmbeddingPort = 18081,
    [int]$SpeechPort = 18082,
    [int]$HindiSpeechPort = 18083,
    [int]$TranslationPort = 18084,
    [string]$ModelId = 'qwen3-4b-instruct',
    [string]$GeminiApiKey = '',
    [string]$GeminiModel = 'gemini-3.5-flash-lite',
    [switch]$Check
)

$ErrorActionPreference = 'Stop'
$agentRoot = Split-Path -Parent $PSScriptRoot
$workspaceRoot = Split-Path -Parent $agentRoot
$hisApiDir = Join-Path $workspaceRoot 'HisWebApi'
$pythonExe = Join-Path $agentRoot '.venv\Scripts\python.exe'

if (-not (Test-Path -LiteralPath $pythonExe)) {
    throw "Python virtual environment not found at $pythonExe"
}

# Load optional .env in HIS_AI_Agent without overriding existing environment variables
$dotEnvPath = Join-Path $agentRoot '.env'
if (Test-Path -LiteralPath $dotEnvPath) {
    Get-Content -LiteralPath $dotEnvPath | ForEach-Object {
        $line = $_.Trim()
        if ($line -and -not $line.StartsWith('#') -and $line -match '^([A-Za-z_][A-Za-z0-9_]*)=(.*)$') {
            $k = $Matches[1]
            $v = $Matches[2].Trim().Trim('"').Trim("'")
            if (-not [Environment]::GetEnvironmentVariable($k)) {
                [Environment]::SetEnvironmentVariable($k, $v, 'Process')
            }
        }
    }
}

# API keys saved in the admin panel are encrypted with AI_WORKSPACE_SECRET. Create one on first run and keep it in
# the gitignored .env: if it changes, saved keys can no longer be read and must be entered again.
if (-not $env:AI_WORKSPACE_SECRET) {
    $bytes = New-Object byte[] 48
    [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
    $env:AI_WORKSPACE_SECRET = [Convert]::ToBase64String($bytes).TrimEnd('=').Replace('+', '-').Replace('/', '_')
    Add-Content -LiteralPath $dotEnvPath -Value "AI_WORKSPACE_SECRET=$($env:AI_WORKSPACE_SECRET)" -Encoding ascii
    Write-Host "Created AI_WORKSPACE_SECRET in $dotEnvPath (keep this file private and backed up)." -ForegroundColor Yellow
}

if ($GeminiApiKey) {
    $env:GEMINI_API_KEY = $GeminiApiKey
}
if (-not $env:GEMINI_MODEL) {
    $env:GEMINI_MODEL = $GeminiModel
}

$localModelHealthy = $false
if ($ModelPort -gt 0) {
    try {
        $probe = Invoke-WebRequest -Uri "http://127.0.0.1:$ModelPort/health" -UseBasicParsing -TimeoutSec 2
        if ($probe.StatusCode -eq 200) {
            $localModelHealthy = $true
        }
    } catch {
        $localModelHealthy = $false
    }
}

$env:ASPNETCORE_ENVIRONMENT = 'Development'
$env:ASPNETCORE_URLS = "http://127.0.0.1:$HisPort"
if ($localModelHealthy) {
    $env:AI_MODEL_PORT = "$ModelPort"
    Write-Host "Local LLM detected on http://127.0.0.1:$ModelPort/health ($ModelId)." -ForegroundColor Green
    # /health can say ok while every completion hangs (seen 2026-12-09), so ask for one generated token. The time
    # limit covers the llama.cpp router loading the model on first use. The AI service keeps checking on its own
    # and shows the result in HIS AI Administration > AI Model and in /health/ready (privateModelHealth).
    $generationProbe = @{
        model = $ModelId; max_tokens = 1; temperature = 0; stream = $false
        messages = @(@{ role = 'user'; content = 'Reply with OK.' })
        chat_template_kwargs = @{ enable_thinking = $false }
    } | ConvertTo-Json -Depth 4 -Compress
    $probeHeaders = @{}
    if ($env:AI_MODEL_API_KEY) { $probeHeaders['Authorization'] = "Bearer $($env:AI_MODEL_API_KEY)" }
    try {
        $generated = Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:$ModelPort/v1/chat/completions" `
            -ContentType 'application/json' -Headers $probeHeaders -Body $generationProbe -TimeoutSec 30
        if (-not $generated.choices) { throw 'The model server returned no completion.' }
    } catch {
        Write-Warning ("The local model on port $ModelPort reports healthy but did not generate a reply within 30 s " +
            "($($_.Exception.Message)). Answers will be slow or fail. Restart .\scripts\Start-LocalModel.ps1.")
    }
} else {
    Remove-Item Env:AI_MODEL_PORT -ErrorAction SilentlyContinue
}
if ($env:GEMINI_API_KEY) {
    if (-not $env:AI_NATIVE_ANSWER_PROVIDER) {
        $env:AI_NATIVE_ANSWER_PROVIDER = 'gemini'
    }
    if (-not $env:AI_NATIVE_MODEL_CONCURRENCY) {
        $env:AI_NATIVE_MODEL_CONCURRENCY = '4'
    }
    Write-Host "Gemini API provider enabled ($($env:GEMINI_MODEL))." -ForegroundColor Green
} elseif ($localModelHealthy) {
    $env:AI_NATIVE_ANSWER_PROVIDER = 'private'
    # AI_NATIVE_MODEL_CONCURRENCY stays at its default of 1 for the private model. Load test 2026-12-12 on the Arc
    # iGPU: 2 answers at once gave 1.8 answers/min at 10 users (timeouts), 1 at a time gave 6.7 (docs\17 section 7.4).
    # The model server's 2 slots still help: the intent and agent prompts each keep their own cache.
} else {
    # The service still starts, so an administrator can choose Gemini, OpenAI or Claude in HIS AI Administration > AI Model.
    Write-Warning "No local model on port $ModelPort and no GEMINI_API_KEY. Start .\scripts\Start-LocalModel.ps1, or choose a cloud provider in HIS AI Administration > AI Model."
}
$env:AI_MODEL_ID = $ModelId
if (-not $env:AI_WORKSPACE_DB_PATH) {
    $env:AI_WORKSPACE_DB_PATH = Join-Path $agentRoot 'state\his-workspace.sqlite3'
}

# Meaning-based search turns on when the private embedding server (scripts\Start-EmbeddingModel.ps1) is running.
if ($EmbeddingPort -gt 0 -and -not $env:AI_EMBEDDING_URL) {
    try {
        $probe = Invoke-WebRequest -Uri "http://127.0.0.1:$EmbeddingPort/health" -UseBasicParsing -TimeoutSec 2
        if ($probe.StatusCode -eq 200) {
            $env:AI_EMBEDDING_URL = "http://127.0.0.1:$EmbeddingPort"
            # The NPU server names its model (bge-m3-ov) so its vectors are cached apart from llama.cpp's.
            $name = 'bge-m3'
            try { $reported = ($probe.Content | ConvertFrom-Json).model } catch { $reported = $null }
            if ($reported -match '^[A-Za-z0-9._-]{1,64}$') { $name = $reported }
            $env:AI_EMBEDDING_MODEL = $name
            Write-Host "Embedding model detected on http://127.0.0.1:$EmbeddingPort ($name)." -ForegroundColor Green
        }
    } catch {
        Write-Host "No embedding server on port $EmbeddingPort; search uses words and the concept map only." -ForegroundColor Yellow
    }
}

# Voice chat turns on when the private speech server (scripts\Start-SpeechModel.ps1) is running. whisper-server has
# no /health route, so any HTTP answer on the port counts as running.
if ($SpeechPort -gt 0 -and -not $env:AI_SPEECH_URL) {
    try {
        $client = New-Object System.Net.Sockets.TcpClient
        $client.Connect('127.0.0.1', $SpeechPort)
        $client.Close()
        $env:AI_SPEECH_URL = "http://127.0.0.1:$SpeechPort"
        Write-Host "Speech model detected on http://127.0.0.1:$SpeechPort (voice chat on)." -ForegroundColor Green
    } catch {
        Write-Host "No speech server on port $SpeechPort; voice chat is off. Start .\scripts\Start-SpeechModel.ps1 to turn it on." -ForegroundColor Yellow
    }
}

# Hindi chat (docs\28_Voice_Chat.md): the translation server makes typed Hindi work; the Hindi speech server adds
# spoken Hindi. Both optional; without translation a Hindi chat answers in English with a note.
function Test-LocalPort([int]$Port) {
    try {
        $client = New-Object System.Net.Sockets.TcpClient
        $client.Connect('127.0.0.1', $Port)
        $client.Close()
        return $true
    } catch {
        return $false
    }
}
if ($TranslationPort -gt 0 -and -not $env:AI_TRANSLATION_URL) {
    if (Test-LocalPort $TranslationPort) {
        $env:AI_TRANSLATION_URL = "http://127.0.0.1:$TranslationPort"
        Write-Host "Translation model detected on http://127.0.0.1:$TranslationPort (Hindi chat on)." -ForegroundColor Green
    } else {
        Write-Host "No translation server on port $TranslationPort; Hindi chats answer in English. Start .\scripts\Start-TranslationModel.ps1 to turn Hindi on." -ForegroundColor Yellow
    }
}
if ($HindiSpeechPort -gt 0 -and -not $env:AI_SPEECH_URL_HI) {
    if (Test-LocalPort $HindiSpeechPort) {
        $env:AI_SPEECH_URL_HI = "http://127.0.0.1:$HindiSpeechPort"
        Write-Host "Hindi speech model detected on http://127.0.0.1:$HindiSpeechPort (Hindi voice on)." -ForegroundColor Green
    } else {
        Write-Host "No Hindi speech server on port $HindiSpeechPort; Hindi voice is off. Start .\scripts\Start-SpeechModel.ps1 -Language hi to turn it on." -ForegroundColor Yellow
    }
}

Write-Host "Starting HisWebApi against GWT_HIS_API on http://127.0.0.1:$HisPort ..." -ForegroundColor Cyan
$hisProc = Start-Process -FilePath 'dotnet' `
    -ArgumentList @('--roll-forward', 'Major', 'bin\Debug\net8.0\HISWEBAPI.dll', '--urls', "http://127.0.0.1:$HisPort") `
    -WorkingDirectory $hisApiDir `
    -PassThru -WindowStyle Hidden

try {
    $deadline = (Get-Date).AddSeconds(30)
    $ready = $false
    while ((Get-Date) -lt $deadline) {
        try {
            $resp = Invoke-WebRequest -Uri "http://127.0.0.1:$HisPort/swagger/v1/swagger.json" -UseBasicParsing -TimeoutSec 2
            if ($resp.StatusCode -eq 200) { $ready = $true; break }
        } catch {
            Start-Sleep -Milliseconds 500
        }
    }
    if (-not $ready) {
        throw "HisWebApi did not become ready on port $HisPort."
    }
    Write-Host "HisWebApi is ready (GWT_HIS_API connected)." -ForegroundColor Green

    $reportPath = Join-Path $env:TEMP ("his-enterprise-ai-" + [guid]::NewGuid().ToString("N").Substring(0, 8) + ".json")
    $wsArgs = @('-m', 'scripts.native_workspace', '--his-port', "$HisPort", '--frontend-port', "$FrontendPort", '--report', $reportPath)
    if ($Check) {
        $wsArgs += '--check'
    }
    Push-Location -LiteralPath $agentRoot
    try {
        & $pythonExe @wsArgs
        if ($LASTEXITCODE -ne 0) {
            throw "native_workspace exited with code $LASTEXITCODE"
        }
    } finally {
        Pop-Location
        if ($Check -and (Test-Path $reportPath)) {
            Remove-Item $reportPath -Force -ErrorAction SilentlyContinue
        }
    }
} finally {
    if ($hisProc -and -not $hisProc.HasExited) {
        Stop-Process -Id $hisProc.Id -Force -ErrorAction SilentlyContinue
    }
}
