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

.EXAMPLE
    .\scripts\Start-EmbeddingModel.ps1
#>
param(
    [int]$Port = 18081,
    [string]$Root = (Join-Path $env:LOCALAPPDATA 'HIS_AI'),
    # Inputs are capped at 2,000 characters by the AI service (~700 tokens); 2,048 leaves headroom.
    [int]$ContextSize = 2048,
    [switch]$Cpu
)

$ErrorActionPreference = 'Stop'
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
