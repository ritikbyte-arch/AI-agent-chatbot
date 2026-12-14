"""Speech-to-text with Whisper's encoder on the Intel NPU (OpenVINO), keeping whisper.cpp's `POST /inference` contract.

Started by `scripts/Start-SpeechModel.ps1` (engine auto/npu). The owner chose NPU offload (2026-12-10) so the Arc GPU
stays free for the chat model. Measured on this laptop's Intel AI Boost with the app's vocabulary prompt, 4.8 s English
clip: 1.1 s against 1.4-2 s for whisper.cpp on the CPU, same text. If the NPU fails (it reported "device lost" once
while test programs shared it), the server switches to the CPU for the rest of its run, so a clip is never lost.

Binds to loopback only, keeps audio in memory only, and never logs requests or transcripts (staff may say patient
names). Needs the OpenVINO venv (`openvino`, `openvino-tokenizers`, numpy); the module imports without them for tests.
"""

from __future__ import annotations

import argparse
import io
import json
import re
import sys
import threading
import wave
from collections.abc import Callable
from email.parser import BytesParser
from email.policy import HTTP
from http.server import ThreadingHTTPServer
from pathlib import Path
from typing import Any, Protocol

# Started with `python -I` (no script folder on sys.path), so the shared helper next to this file is added here.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from local_http import JsonHandler, require_loopback

SAMPLE_RATE = 16000
MIN_SECONDS, MAX_SECONDS = 0.3, 30.0
MAX_BODY = int(MAX_SECONDS * SAMPLE_RATE * 2) + 64 * 1024
MAX_PROMPT_CHARS = 500
MAX_NEW_TOKENS = 200
# Whisper allows half its 448-token context for the previous-text prompt.
MAX_PROMPT_TOKENS = 223
_LANGUAGE = re.compile(r"[a-z]{2,3}")


class Pipeline(Protocol):
    def transcribe(self, samples: list[float], language: str, prompt: str) -> str: ...


def parse_form(content_type: str, body: bytes) -> tuple[dict[str, str], bytes]:
    """Text fields and the `file` part of a multipart/form-data body."""
    if not content_type.lower().startswith("multipart/form-data"):
        raise ValueError("multipart/form-data required")
    message = BytesParser(policy=HTTP).parsebytes(f"Content-Type: {content_type}\r\n\r\n".encode() + body)
    fields: dict[str, str] = {}
    audio = b""
    for part in message.iter_parts():
        name = part.get_param("name", header="content-disposition")
        payload = part.get_payload(decode=True)
        if not isinstance(payload, bytes):  # a nested multipart part is not a field
            continue
        if name == "file":
            audio = payload
        elif isinstance(name, str):
            fields[name] = payload.decode("utf-8", errors="replace")
    if not audio:
        raise ValueError("file is required")
    return fields, audio


def samples_from_wav(audio: bytes) -> list[float]:
    """16 kHz mono 16-bit PCM WAV (what the browser sends) as floats in [-1, 1)."""
    try:
        with wave.open(io.BytesIO(audio)) as w:
            if (w.getframerate(), w.getnchannels(), w.getsampwidth()) != (SAMPLE_RATE, 1, 2):
                raise ValueError("audio must be 16 kHz mono 16-bit PCM WAV")
            frames = w.readframes(w.getnframes())
    except (wave.Error, EOFError) as exc:
        raise ValueError("audio must be a WAV file") from exc
    count = len(frames) // 2
    if not MIN_SECONDS * SAMPLE_RATE <= count <= MAX_SECONDS * SAMPLE_RATE:
        raise ValueError(f"audio must be {MIN_SECONDS}-{MAX_SECONDS:.0f} s long")
    values = memoryview(frames).cast("h")
    return [v / 32768.0 for v in values]


def language_token(language: str) -> str:
    if not _LANGUAGE.fullmatch(language):
        raise ValueError("unknown language")
    return f"<|{language}|>"


def _mel_filters(n_mels: int, n_fft: int, rate: int) -> Any:
    """Whisper's 80-band Slaney mel filter bank (the same as Hugging Face's WhisperFeatureExtractor)."""
    import numpy as np

    def hz_to_mel(f: Any) -> Any:
        f = np.asarray(f, dtype=np.float64)
        return np.where(f < 1000.0, 3.0 * f / 200.0, 15.0 + np.log(np.maximum(f, 1e-10) / 1000.0) / (np.log(6.4) / 27.0))

    def mel_to_hz(m: Any) -> Any:
        m = np.asarray(m, dtype=np.float64)
        return np.where(m < 15.0, 200.0 * m / 3.0, 1000.0 * np.exp((np.log(6.4) / 27.0) * (m - 15.0)))

    fft_freqs = np.linspace(0, rate / 2, n_fft // 2 + 1)
    edges = mel_to_hz(np.linspace(hz_to_mel(0.0), hz_to_mel(8000.0), n_mels + 2))
    slopes = edges[None, :] - fft_freqs[:, None]
    down = -slopes[:, :-2] / np.diff(edges)[:-1]
    up = slopes[:, 2:] / np.diff(edges)[1:]
    bank = np.maximum(0.0, np.minimum(down, up)) * (2.0 / (edges[2:n_mels + 2] - edges[:n_mels]))[None, :]
    return bank.T.astype(np.float32)  # (n_mels, n_fft // 2 + 1)


class OpenVinoWhisper:
    """Whisper with the audio encoder on ``device`` (the NPU) and the text decoder on the CPU, without PyTorch.

    The NPU cannot run Whisper's decoder with a starting prompt (OpenVINO 2026.5: "KV slice [0, 15) is out of range
    for extent 4"), and the vocabulary prompt is what makes GSTIN, OPD and vendor come out right, so only the encoder,
    the heavy part, goes to the NPU. Greedy decoding, like whisper.cpp at temperature 0.
    """

    N_FFT, HOP, N_MELS, WINDOW = 400, 160, 80, 30 * SAMPLE_RATE

    def __init__(self, model: str, device: str) -> None:
        import numpy as np
        import openvino as ov
        import openvino_tokenizers  # noqa: F401 - registers the tokenizer operations

        self._np = np
        core = ov.Core()
        folder = model.rstrip("/\\")
        encoder = core.read_model(f"{folder}/openvino_encoder_model.xml")
        encoder.reshape({encoder.inputs[0].get_any_name(): [1, self.N_MELS, self.WINDOW // self.HOP]})
        self._encoder = core.compile_model(encoder, device)
        self._decoder = core.compile_model(f"{folder}/openvino_decoder_model.xml", "CPU").create_infer_request()
        self._tokenizer = core.compile_model(f"{folder}/openvino_tokenizer.xml", "CPU")
        self._detokenizer = core.compile_model(f"{folder}/openvino_detokenizer.xml", "CPU")
        with open(f"{folder}/generation_config.json", encoding="utf-8") as handle:
            config = json.load(handle)
        with open(f"{folder}/tokenizer.json", encoding="utf-8") as handle:
            special = {t["content"]: t["id"] for t in json.load(handle)["added_tokens"]}
        self._languages: dict[str, int] = config["lang_to_id"]
        self._sot, self._eot = special["<|startoftranscript|>"], special["<|endoftext|>"]
        self._prev, self._transcribe = special["<|startofprev|>"], special["<|transcribe|>"]
        self._no_timestamps = special["<|notimestamps|>"]
        self._suppress = np.array(sorted(set(config.get("suppress_tokens") or [])), dtype=np.int64)
        self._begin_suppress = np.array(sorted(set(config.get("begin_suppress_tokens") or [])), dtype=np.int64)
        self._mel = _mel_filters(self.N_MELS, self.N_FFT, SAMPLE_RATE)
        self._hann = np.hanning(self.N_FFT + 1)[:-1].astype(np.float32)

    def features(self, samples: list[float]) -> Any:
        """Log-mel spectrogram over a 30 s window, as WhisperFeatureExtractor computes it."""
        np = self._np
        audio = np.zeros(self.WINDOW, dtype=np.float32)
        clip = np.asarray(samples[: self.WINDOW], dtype=np.float32)
        audio[: len(clip)] = clip
        padded = np.pad(audio, self.N_FFT // 2, mode="reflect")
        frames = np.lib.stride_tricks.sliding_window_view(padded, self.N_FFT)[:: self.HOP]
        power = np.abs(np.fft.rfft(frames * self._hann, axis=-1)) ** 2
        log_spec = np.log10(np.maximum(self._mel @ power[:-1].T, 1e-10))
        log_spec = np.maximum(log_spec, log_spec.max() - 8.0)
        return ((log_spec + 4.0) / 4.0)[None].astype(np.float32)

    def transcribe(self, samples: list[float], language: str, prompt: str) -> str:
        np = self._np
        if language not in self._languages:
            raise ValueError("unknown language")
        hidden = self._encoder(self.features(samples))[0]
        prefix: list[int] = []
        if prompt:
            # The tokenizer wraps text in <|startoftranscript|> ... <|endoftext|>; the prompt must be plain text.
            ids = [i for i in self._tokenizer([" " + prompt.strip()])["input_ids"][0].tolist() if i < self._eot]
            prefix = [self._prev, *ids[-MAX_PROMPT_TOKENS:]]
        prefix += [self._sot, self._languages[language], self._transcribe, self._no_timestamps]
        self._decoder.reset_state()
        beam = np.zeros(1, dtype=np.int32)
        step = np.array([prefix], dtype=np.int64)
        tokens: list[int] = []
        for _ in range(MAX_NEW_TOKENS):
            logits = self._decoder.infer({"input_ids": step, "encoder_hidden_states": hidden, "beam_idx": beam})
            scores = next(iter(logits.values()))[0, -1].copy()
            scores[self._no_timestamps:] = -np.inf  # timestamps and other special tokens are never wanted
            if self._suppress.size:
                scores[self._suppress] = -np.inf
            if not tokens and self._begin_suppress.size:
                scores[self._begin_suppress] = -np.inf
            token = int(scores.argmax())
            if token == self._eot:
                break
            tokens.append(token)
            step = np.array([[token]], dtype=np.int64)
        if not tokens:
            return ""
        return str(self._detokenizer(np.array([tokens], dtype=np.int64))[0][0])


class Engine:
    """Runs one clip at a time on the chosen device; on a device error, moves to the CPU for good and retries."""

    def __init__(self, model: str, device: str,
                 factory: Callable[[str], Pipeline] | None = None) -> None:
        self._factory = factory or (lambda d: OpenVinoWhisper(model, d))
        self.device = device
        self._pipeline = self._factory(device)
        self._lock = threading.Lock()

    def transcribe(self, samples: list[float], language: str, prompt: str) -> str:
        with self._lock:
            try:
                return self._pipeline.transcribe(samples, language, prompt).strip()
            except RuntimeError:
                if self.device == "CPU":
                    raise
                print(f"Speech on {self.device} failed; continuing on the CPU.", file=sys.stderr, flush=True)
                self.device = "CPU"
                self._pipeline = self._factory("CPU")
                return self._pipeline.transcribe(samples, language, prompt).strip()


def make_handler(engine: Engine, default_language: str) -> type[JsonHandler]:
    class Handler(JsonHandler):
        def do_GET(self) -> None:
            if self.path == "/health":
                self.reply(200, {"status": "ok", "device": engine.device})
            else:
                self.reply(404, {"error": "not found"})

        def do_POST(self) -> None:
            if self.path != "/inference":
                self.reply(404, {"error": "not found"})
                return
            body = self.body(MAX_BODY)
            if body is None:
                return
            try:
                fields, audio = parse_form(self.headers.get("Content-Type", ""), body)
                samples = samples_from_wav(audio)
                language = language_token(fields.get("language") or default_language)
            except ValueError as exc:
                self.reply(400, {"error": str(exc)})
                return
            try:
                text = engine.transcribe(samples, language, (fields.get("prompt") or "")[:MAX_PROMPT_CHARS])
            except Exception:  # noqa: BLE001 - report failure without echoing audio or text
                self.reply(500, {"error": "transcription failed"})
                return
            self.reply(200, {"text": text})

    return Handler


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--model", required=True, help="OpenVINO Whisper model folder")
    parser.add_argument("--device", default="NPU", choices=("NPU", "CPU", "GPU"))
    parser.add_argument("--language", default="en")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=18082)
    args = parser.parse_args(argv)
    require_loopback(args.host, "speech")
    language_token(args.language)
    engine = Engine(args.model, args.device)
    server = ThreadingHTTPServer((args.host, args.port), make_handler(engine, args.language))
    print(f"Speech server ({args.language}, {engine.device}) listening on http://{args.host}:{args.port}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
