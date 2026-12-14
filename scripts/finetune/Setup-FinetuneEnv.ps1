<#
.SYNOPSIS
    Create the vendor fine-tuning environment and download the base models (Intel Arc / XPU, no NVIDIA needed).

.DESCRIPTION
    Kept apart from the app's .venv so training packages never ship with the HIS AI service.
    Everything lives under %LOCALAPPDATA%\HIS_AI\finetune:
      .venv\          PyTorch XPU build, transformers, peft, trl, datasets, gguf
      base\<model>\   base weights from Hugging Face (Qwen3-1.7B ~3.5 GB, Qwen3-4B-Instruct-2507 ~8 GB)
    Only base weights are downloaded; training data is synthetic and stays on this machine.
#>
param(
    [string]$Python = (Join-Path $env:APPDATA 'uv\python\cpython-3.13.18-windows-x86_64-none\python.exe'),
    [string[]]$Models = @('Qwen/Qwen3-1.7B', 'Qwen/Qwen3-4B-Instruct-2507')
)
$ErrorActionPreference = 'Stop'
$root = Join-Path $env:LOCALAPPDATA 'HIS_AI\finetune'
$venv = Join-Path $root '.venv'
$py = Join-Path $venv 'Scripts\python.exe'
New-Item -ItemType Directory -Force -Path $root | Out-Null

if (-not (Test-Path -LiteralPath $py)) {
    Write-Host "Creating $venv ..."
    & $Python -m venv $venv
}
Write-Host 'Installing PyTorch (XPU build) ...'
& $py -m pip install --upgrade pip --quiet
& $py -m pip install torch --index-url https://download.pytorch.org/whl/xpu --quiet
Write-Host 'Installing training packages ...'
& $py -m pip install transformers peft trl datasets accelerate huggingface_hub safetensors sentencepiece gguf --quiet
& $py -c "import torch; print('torch', torch.__version__, 'xpu available:', torch.xpu.is_available())"

foreach ($id in $Models) {
    $target = Join-Path $root ('base\' + ($id -replace '/', '__'))
    Write-Host "Downloading $id -> $target ..."
    & $py -c "import sys; from huggingface_hub import snapshot_download; snapshot_download(sys.argv[1], local_dir=sys.argv[2], allow_patterns=['*.json','*.safetensors','*.txt','*.model','merges.txt','vocab.json','tokenizer*'])" $id $target
}
Write-Host 'Fine-tuning environment ready.'
