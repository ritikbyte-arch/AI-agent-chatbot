<#
.SYNOPSIS
    Start the private embedding model for meaning-based HIS knowledge search (llama.cpp, Vulkan backend).

.DESCRIPTION
    Serves BGE-M3 (multilingual, works for English and Hinglish) on loopback with the OpenAI-compatible
    POST /v1/embeddings API. It runs apart from Start-LocalModel.ps1 because the chat router keeps one model in
    memory: an embedding model there would unload the chat model.

    Then start the AI service with:
      AI_EMBEDDING_URL=http://127.0.0.1:18081  AI_EMBEDDING_MODEL=bge-m3
    (and AI_EMBEDDING_API_KEY if you set one below). The AI service embeds its knowledge in the background at
    startup; search stays word-based until that finishes or whenever this server is down.

    The model file is verified against its published SHA-256 before the server starts.
    Model: bge-m3-q8_0.gguf from huggingface.co/ggml-org/bge-m3-Q8_0-GGUF (634,553,760 bytes).

    -Engine npu serves the same model on the Intel NPU (AI Boost) with OpenVINO (scripts\embedding_server_ov.py), so
    the Arc GPU stays free for the chat model (owner decision 2026-12-10): 0.045 s per question, vectors at cosine
    0.998-0.999 to llama.cpp's. It reports the model as bge-m3-ov, which Start-HisEnterpriseAi.ps1 passes on, so the AI
    service re-embeds its guides once instead of mixing vectors. Source: BAAI/bge-m3 onnx\model.onnx + model.onnx_data
    (revision 5617a9f6, sha256 F8425123...435B and 1EEBFB28...16B4), converted locally with nncf INT8_ASYM weight
    compression plus openvino_tokenizers.convert_tokenizer. The first NPU start compiles for ~4 minutes; the result
    is cached in runtime\ov-cache. -Engine auto (default) uses the NPU when that model and the OpenVINO venv exist.

.EXAMPLE
    .\scripts\Start-EmbeddingModel.ps1
.EXAMPLE
    .\scripts\Start-EmbeddingModel.ps1 -Engine gpu
#>
param(
    [int]$Port = 18081,
    [string]$Root = (Join-Path $env:LOCALAPPDATA 'HIS_AI'),
    # Inputs are capped at 2,000 characters by the AI service (~700 tokens); 2,048 leaves headroom.
    [int]$ContextSize = 2048,
    [switch]$Cpu,
    [ValidateSet('auto', 'npu', 'gpu')][string]$Engine = 'auto'
)

$ErrorActionPreference = 'Stop'
$ovFolder = Join-Path $Root 'models\ov\bge-m3-int8'
$ovPython = Join-Path $Root 'openvino\.venv\Scripts\python.exe'
$ovFiles = @{
    'openvino_model.bin'     = '49928D7C43AD7C7F9D36C369D6718F7D1C472D2F7563C2BA359757134301AC9D'
    'openvino_model.xml'     = '17E5F2C347D0F9F648157CED30587D40F00ECB60539D0874D7FB9002EC108446'
    'openvino_tokenizer.bin' = '46BDE406CEC02FBAAD20468638A0240B03F8914C8FA8A4E8696259C757FABA71'
    'openvino_tokenizer.xml' = '07192122E1A67289095DEC13E6C2DD6EBBDE67686C82168BE8CCD40150FD4323'
}
$ovReady = (Test-Path -LiteralPath $ovPython) -and (Test-Path -LiteralPath $ovFolder)
if ($Engine -eq 'npu' -and -not $ovReady) { throw "No NPU embedding model (needs $ovPython and $ovFolder). Use -Engine gpu." }
if ($Engine -ne 'gpu' -and -not $Cpu -and $ovReady) {
    Write-Host 'Verifying the NPU embedding model (bge-m3-int8)...'
    foreach ($name in $ovFiles.Keys) {
        if ((Get-FileHash -LiteralPath (Join-Path $ovFolder $name) -Algorithm SHA256).Hash -ne $ovFiles[$name]) {
            throw "SHA-256 verification failed for $ovFolder\$name. Convert the model again (see this script's help)."
        }
    }
    $cache = Join-Path $Root 'runtime\ov-cache'
    New-Item -ItemType Directory -Force -Path $cache | Out-Null
    Write-Host "Starting the private embedding model on http://127.0.0.1:$Port (bge-m3, NPU; first start compiles ~4 min)..." -ForegroundColor Cyan
    & $ovPython -I (Join-Path $PSScriptRoot 'embedding_server_ov.py') --model $ovFolder --device NPU --cache-dir $cache --host 127.0.0.1 --port $Port
    exit $LASTEXITCODE
}
$file = 'bge-m3-q8_0.gguf'
$sha256 = 'AA473D51F451A22F0FCF39BA3330C14BED38A385712B1113440F69DF4047A173'

$server = Join-Path $Root 'runtime\llama-vulkan\llama-server.exe'
if (-not (Test-Path -LiteralPath $server)) {
    throw "llama.cpp Vulkan build not found at $server. See Start-LocalModel.ps1 for the download."
}
$path = Join-Path $Root "models\$file"
if (-not (Test-Path -LiteralPath $path)) { throw "Model not found at $path. Download $file from huggingface.co/ggml-org/bge-m3-Q8_0-GGUF." }
Write-Host "Verifying $file..."
if ((Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash -ne $sha256) {
    throw "SHA-256 verification failed for $path. Download the file again."
}

$gpuLayers = if ($Cpu) { '0' } else { '99' }
# A whole input must fit in one physical batch for embeddings, so the batch sizes equal the context size.
$arguments = @('--model', $path, '--alias', 'bge-m3', '--embedding', '--pooling', 'cls',
    '--ctx-size', "$ContextSize", '--batch-size', "$ContextSize", '--ubatch-size', "$ContextSize",
    '--n-gpu-layers', $gpuLayers, '--parallel', '1', '--host', '127.0.0.1', '--port', "$Port", '--no-ui')
if ($env:AI_EMBEDDING_API_KEY) { $arguments += @('--api-key', $env:AI_EMBEDDING_API_KEY) }

Write-Host "Starting the private embedding model on http://127.0.0.1:$Port (bge-m3)..." -ForegroundColor Cyan
& $server @arguments
