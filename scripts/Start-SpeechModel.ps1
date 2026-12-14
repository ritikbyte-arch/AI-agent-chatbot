<#
.SYNOPSIS
    Start the private speech-to-text model for HIS AI voice chat (whisper.cpp, CPU).

.DESCRIPTION
    Serves Whisper "small" (multilingual, handles Indian English and Hinglish) on loopback with whisper.cpp's
    POST /inference API. The chat panel records one spoken turn as 16 kHz mono WAV; the AI service forwards it here.
    Recordings can hold patient names, so this server listens on 127.0.0.1 only and nothing is stored.

    Start-HisEnterpriseAi.ps1 detects this server on port 18082 and sets AI_SPEECH_URL. Without it the chat works as
    before and simply hides the microphone button.

    Files are verified against their published SHA-256 before the server starts:
      runtime\whisper-cpu\  from whisper-bin-x64.zip, github.com/ggml-org/whisper.cpp releases tag b5907
                            (9,168,428 bytes, sha256 ECCA07B2...582B)
      models\ggml-small-q8_0.bin  from huggingface.co/ggerganov/whisper.cpp (264,464,607 bytes)

    -Language hi starts the Hindi server instead (port 18083, AI_SPEECH_URL_HI), for chats set to Hindi. Its model is
    vasista22/whisper-hindi-small (IIT Madras, Apache-2.0; Hindi word error rate ~9% on FLEURS) converted locally,
    because Whisper "small" mishears most Hindi and large-v3-turbo took 12-22 s per sentence on this laptop:
      1. pytorch_model.bin and its JSON files from huggingface.co/vasista22/whisper-hindi-small
         (pytorch_model.bin sha256 A1912758...E2D9)
      2. whisper.cpp models\convert-h5-to-ggml.py <hf folder> <openai-whisper checkout> <out>  (f16)
      3. whisper-quantize.exe ggml-model.bin models\ggml-hindi-small-q8_0.bin q8_0
    -Engine npu runs Whisper's audio encoder on the Intel NPU (AI Boost) and its text decoder on the CPU with OpenVINO
    (scripts\speech_server_ov.py), so the Arc GPU stays free for the chat model (owner decision 2026-12-10). The
    decoder stays on the CPU because the NPU cannot decode with the vocabulary prompt. English 4.8 s clip: 1.1 s
    against 1.4-2 s with whisper.cpp.
    Needs the OpenVINO venv (runtime: openvino, openvino-genai; telemetry opted out) and the model converted locally
    from Hugging Face weights (English: openai/whisper-small; Hindi: the same vasista22 weights as above):
      optimum-cli export openvino --model models\hf\<name> --task automatic-speech-recognition-with-past
                  --weight-format int8 models\ov\<name>-int8
    For Hindi, lang_to_id / task_to_id are then added to generation_config.json (the fine-tuned model lacks them).
    -Engine auto (default) uses the NPU when that model and venv exist, else whisper.cpp. The NPU server falls back to
    the CPU by itself if the NPU fails.
    See docs\28_Voice_Chat.md.

.EXAMPLE
    .\scripts\Start-SpeechModel.ps1
.EXAMPLE
    .\scripts\Start-SpeechModel.ps1 -Language hi
.EXAMPLE
    .\scripts\Start-SpeechModel.ps1 -Language hi -Engine cpu
#>
param(
    [ValidateSet('en', 'hi')][string]$Language = 'en',
    [ValidateSet('auto', 'npu', 'cpu')][string]$Engine = 'auto',
    [int]$Port = 0,
    [string]$Root = (Join-Path $env:LOCALAPPDATA 'HIS_AI'),
    # The laptop has 22 logical CPUs; more than 8 threads was no faster (2026-12-10).
    [int]$Threads = 8
)

$ErrorActionPreference = 'Stop'
# OpenVINO models (NPU engine), converted locally; hashes of the graph and weight files checked before loading.
$ovModels = @{
    en = @{
        # openai/whisper-small model.safetensors (sha256 1D773488...596B, revision 973afd24), converted the same way.
        Folder = 'ov\whisper-small-int8'
        Files  = @{
            'openvino_encoder_model.bin' = 'CB4CE5067A24D0EDF1F29CE4ED7162958BE9C5EFA7F4CC357B23AAAC224D736E'
            'openvino_encoder_model.xml' = 'CFB52186F60B9751BD20177850B4A5498F2ED2C9D9D06AC1834476B527D0F5E3'
            'openvino_decoder_model.bin' = '485198108C416F0A5F61B85893E336D2D07C16F716CE57EF001E6744F2831339'
            'openvino_decoder_model.xml' = '5E0555E7E6BF5F1E0AB4880130BAA69236241399851EEB8734382FC4588CC828'
        }
    }
    hi = @{
        Folder = 'ov\whisper-hindi-small-int8'
        Files  = @{
            'openvino_encoder_model.bin' = '66AAD77F7482D93014F4E1DDF9C7AABA1E78C07126E060696B200FD8789BC768'
            'openvino_encoder_model.xml' = 'CFB52186F60B9751BD20177850B4A5498F2ED2C9D9D06AC1834476B527D0F5E3'
            'openvino_decoder_model.bin' = 'DD17370BC55B8B757E41AE2FCB32FAC367A2174B217701B4B11A9F26E8160F2E'
            'openvino_decoder_model.xml' = 'D1276175223574B442FD8C3379FD78B21FC7C0CABAE34F679907AFA3DE48D9EC'
        }
    }
}
$ovPython = Join-Path $Root 'openvino\.venv\Scripts\python.exe'
if ($Engine -ne 'cpu') {
    $ov = $ovModels[$Language]
    $ovReady = $ov -and (Test-Path -LiteralPath $ovPython) -and (Test-Path -LiteralPath (Join-Path $Root "models\$($ov.Folder)"))
    if ($Engine -eq 'npu' -and -not $ovReady) {
        throw "No NPU speech model for '$Language' (needs $ovPython and models\$($ov.Folder)). Use -Engine cpu."
    }
    if ($ovReady) {
        if ($Port -eq 0) { $Port = if ($Language -eq 'hi') { 18083 } else { 18082 } }
        $folder = Join-Path $Root "models\$($ov.Folder)"
        Write-Host "Verifying the NPU speech model ($($ov.Folder))..."
        foreach ($name in $ov.Files.Keys) {
            if ((Get-FileHash -LiteralPath (Join-Path $folder $name) -Algorithm SHA256).Hash -ne $ov.Files[$name]) {
                throw "SHA-256 verification failed for $folder\$name. Convert the model again (see this script's help)."
            }
        }
        $script = Join-Path $PSScriptRoot 'speech_server_ov.py'
        Write-Host "Starting the private speech model on http://127.0.0.1:$Port (NPU, $Language)..." -ForegroundColor Cyan
        & $ovPython -I $script --model $folder --device NPU --language $Language --host 127.0.0.1 --port $Port
        exit $LASTEXITCODE
    }
}
if ($Language -eq 'hi') {
    $file = 'ggml-hindi-small-q8_0.bin'
    $sha256 = '0B2FF62094C004B0B180F47D6CB4AEFEC12D4D93AD3282058AA022827EB721E5'
    $label = 'whisper hindi-small'
    if ($Port -eq 0) { $Port = 18083 }
} else {
    $file = 'ggml-small-q8_0.bin'
    $sha256 = '49C8FB02B65E6049D5FA6C04F81F53B867B5EC9540406812C643F177317F779F'
    $label = 'whisper small'
    if ($Port -eq 0) { $Port = 18082 }
}

$server = Join-Path $Root 'runtime\whisper-cpu\whisper-server.exe'
if (-not (Test-Path -LiteralPath $server)) {
    throw "whisper.cpp not found at $server. Extract Release\* from whisper-bin-x64.zip (github.com/ggml-org/whisper.cpp releases, tag b5907) there."
}
$path = Join-Path $Root "models\$file"
if (-not (Test-Path -LiteralPath $path)) { throw "Model not found at $path. Download $file from huggingface.co/ggerganov/whisper.cpp." }
Write-Host "Verifying $file..."
if ((Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash -ne $sha256) {
    throw "SHA-256 verification failed for $path. Download the file again."
}

# --audio-ctx 768 = a 15 s encoder window, about twice as fast as the full 30 s for short clips. The AI service
# accepts at most 15 s per turn (MAX_AUDIO_SECONDS in his_ai\speech.py); keep the two in step.
$arguments = @('--model', $path, '--host', '127.0.0.1', '--port', "$Port", '--threads', "$Threads",
    '--audio-ctx', '768', '--language', $Language, '--no-gpu')

Write-Host "Starting the private speech model on http://127.0.0.1:$Port ($label)..." -ForegroundColor Cyan
& $server @arguments
