<#
.SYNOPSIS
    Start the private HIS AI models on this machine's GPU (llama.cpp router, Vulkan backend).

.DESCRIPTION
    Serves two local models behind one OpenAI-compatible endpoint on loopback (AI_MODEL_PORT):
      * qwen3-4b-instruct  - Qwen3-4B-Instruct-2507 Q4_K_M, the fast default.
      * qwen3-8b           - Qwen3-8B Q4_K_M, more accurate tool use and reasoning, roughly half the speed.
    Administrators pick the model in HIS AI Administration > AI Model; the router loads it on first use and
    keeps only one model in memory (--models-max 1), so switching costs a few seconds once.

    Settings were measured on an Intel Core Ultra 7 155H with Arc iGPU (2026-12-08):
      * Vulkan offload of all layers: ~5x faster writing and ~10x faster prompt reading than the CPU build.
      * Flash attention OFF: on this iGPU it cuts prompt reading at a 6k-token context from 85 to 53 tok/s.
      * One slot with a 12k context: the agent prompt is ~5k tokens; the KV cache stays under 2 GB.
    Every model file is verified against its published SHA-256 before the server starts.
    Set AI_MODEL_API_KEY to require a bearer key on the model server (the AI service sends the same key).

.EXAMPLE
    .\scripts\Start-LocalModel.ps1
    .\scripts\Start-LocalModel.ps1 -FastOnly
#>
param(
    [int]$Port = 18080,
    [string]$Root = (Join-Path $env:LOCALAPPDATA 'HIS_AI'),
    [int]$ContextSize = 12288,
    [switch]$Cpu,
    # Serve only the 4B model (for machines with less than 12 GB of free memory).
    [switch]$FastOnly
)

$ErrorActionPreference = 'Stop'
# LFS sha256 values from unsloth/Qwen3-4B-Instruct-2507-GGUF and Qwen/Qwen3-8B-GGUF on Hugging Face.
$models = [ordered]@{
    'qwen3-4b-instruct' = @{ File = 'Qwen3-4B-Instruct-2507-Q4_K_M.gguf'; Sha256 = '3605803B982CB64AEAD44F6C1B2AE36E3ACDB41D8E46C8A94C6533BC4C67E597' }
    'qwen3-8b'          = @{ File = 'Qwen3-8B-Q4_K_M.gguf'; Sha256 = 'D98CDCBD03E17CE47681435B5150E34C1417F50B5C0019DD560E4882C5745785' }
}
if ($FastOnly) { $models.Remove('qwen3-8b') }
$server = Join-Path $Root 'runtime\llama-vulkan\llama-server.exe'
if (-not (Test-Path -LiteralPath $server)) {
    throw "llama.cpp Vulkan build not found at $server. Extract llama-b12939-bin-win-vulkan-x64.zip (github.com/ggml-org/llama.cpp releases) there."
}

$gpuLayers = if ($Cpu) { '0' } else { '99' }
$preset = New-Object System.Text.StringBuilder
foreach ($id in $models.Keys) {
    $path = Join-Path $Root "models\$($models[$id].File)"
    if (-not (Test-Path -LiteralPath $path)) { throw "Model not found at $path. Download $($models[$id].File) from Hugging Face." }
    Write-Host "Verifying $($models[$id].File)..."
    if ((Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash -ne $models[$id].Sha256) {
        throw "SHA-256 verification failed for $path. Download the file again."
    }
    [void]$preset.AppendLine("[$id]").AppendLine("model = $($path.Replace([char]92, [char]47))").AppendLine("ctx-size = $ContextSize")
    [void]$preset.AppendLine("n-gpu-layers = $gpuLayers").AppendLine('flash-attn = off').AppendLine('jinja = true').AppendLine('parallel = 1')
    if ($Cpu) { [void]$preset.AppendLine('threads = 6') }  # performance cores only; efficiency cores slow generation
    [void]$preset.AppendLine()
}
$presetPath = Join-Path $Root 'runtime\his-ai-models.ini'
Set-Content -LiteralPath $presetPath -Value $preset.ToString() -Encoding ascii

$arguments = @('--models-preset', $presetPath, '--models-max', '1', '--host', '127.0.0.1', '--port', "$Port", '--no-ui')
if ($env:AI_MODEL_API_KEY) { $arguments += @('--api-key', $env:AI_MODEL_API_KEY) }

Write-Host "Starting the private HIS AI models on http://127.0.0.1:$Port ($($models.Keys -join ', '))..." -ForegroundColor Cyan
& $server @arguments
