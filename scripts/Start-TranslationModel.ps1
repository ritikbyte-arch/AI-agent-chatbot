<#
.SYNOPSIS
    Start the private Hindi <-> English translation model for HIS AI (IndicTrans2, CPU).

.DESCRIPTION
    Serves AI4Bharat IndicTrans2 distilled 200M (MIT licence) in both directions on loopback, for chats set to Hindi
    (owner decision 2026-12-10). The AI agent itself stays English: questions are translated to English before it runs
    and answers to Hindi afterwards, with HIS names, IDs and numbers protected (his_ai\translation.py).
    Chat text can hold patient data, so this server listens on 127.0.0.1 only and nothing is logged or stored.

    Start-HisEnterpriseAi.ps1 detects it on port 18084 and sets AI_TRANSLATION_URL.

    One-time setup (see docs\28_Voice_Chat.md, "Hindi"):
      venv   <Root>\translate\.venv  with torch (CPU), transformers==4.46.3, sentencepiece, sacremoses,
             indic-nlp-library. transformers 4.47+ breaks IndicTrans2's model code (past_key_values).
      models <Root>\models\indictrans2\en-indic and \indic-en, each file checked against the official
             huggingface.co/ai4bharat/indictrans2-*-dist-200M repos; the weights are verified here on every start.

.EXAMPLE
    .\scripts\Start-TranslationModel.ps1
#>
param(
    [int]$Port = 18084,
    [string]$Root = (Join-Path $env:LOCALAPPDATA 'HIS_AI'),
    # Shared CPU with the chat, embedding and speech models; 4 threads and beam 2 gave ~0.5 s per sentence (2026-12-10).
    [int]$Threads = 4,
    [int]$Beams = 2
)

$ErrorActionPreference = 'Stop'
$python = Join-Path $Root 'translate\.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) { throw "Translation venv not found at $python. See docs\28_Voice_Chat.md." }
$modelRoot = Join-Path $Root 'models\indictrans2'
$weights = @{
    'en-indic\pytorch_model.bin' = '52671A26E4E5F06A86B2F890DEA7163DB28C01FC1449A3DA80D7CC990C41FEF0'
    'indic-en\pytorch_model.bin' = '3A1FFDE8F165EF552456958DCB162905F6B380C7873E5C05226106A5C26145F1'
}
foreach ($entry in $weights.GetEnumerator()) {
    $path = Join-Path $modelRoot $entry.Key
    if (-not (Test-Path -LiteralPath $path)) { throw "Model file not found: $path" }
    Write-Host "Verifying $($entry.Key)..."
    if ((Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash -ne $entry.Value) {
        throw "SHA-256 verification failed for $path. Download the file again."
    }
}

$server = Join-Path $PSScriptRoot 'translation_server.py'
Write-Host "Starting the private translation model on http://127.0.0.1:$Port (IndicTrans2 200M, Hindi)..." -ForegroundColor Cyan
& $python -I $server --model-root $modelRoot --host 127.0.0.1 --port $Port --threads $Threads --beams $Beams --quantize
