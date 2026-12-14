"""The OpenVINO (NPU) speech server keeps whisper.cpp's /inference contract, so the AI service needs no change."""

from __future__ import annotations

import io
import struct
import sys
import wave
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import speech_server_ov as server


def wav(seconds: float = 1.0, rate: int = 16000, channels: int = 1) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(struct.pack("<h", 1000) * int(seconds * rate) * channels)
    return buffer.getvalue()


def multipart(fields: dict[str, str], audio: bytes) -> tuple[str, bytes]:
    boundary = "XyZboundary"
    parts = [f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode() for k, v in fields.items()]
    parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="speech.wav"\r\n'
                 "Content-Type: audio/wav\r\n\r\n".encode() + audio + b"\r\n")
    return f"multipart/form-data; boundary={boundary}", b"".join(parts) + f"--{boundary}--\r\n".encode()


def test_parses_the_fields_the_ai_service_sends():
    content_type, body = multipart({"language": "hi", "prompt": "वेंडर, जीएसटीआईएन", "temperature": "0.0"}, wav())
    fields, audio = server.parse_form(content_type, body)
    assert fields["language"] == "hi" and fields["prompt"] == "वेंडर, जीएसटीआईएन"
    assert audio == wav()


def test_rejects_requests_without_audio_or_not_multipart():
    with pytest.raises(ValueError):
        server.parse_form("application/json", b"{}")
    content_type, body = multipart({"language": "hi"}, b"")
    with pytest.raises(ValueError):
        server.parse_form(content_type, body)


def test_audio_must_be_16khz_mono_16bit_and_within_length():
    samples = server.samples_from_wav(wav(1.0))
    assert len(samples) == 16000 and abs(samples[0] - 1000 / 32768) < 1e-6
    for bad in (wav(1.0, rate=8000), wav(1.0, channels=2), wav(0.1), wav(31.0), b"not a wav"):
        with pytest.raises(ValueError):
            server.samples_from_wav(bad)


def test_language_must_be_known():
    assert server.language_token("hi") == "<|hi|>" and server.language_token("en") == "<|en|>"
    with pytest.raises(ValueError):
        server.language_token("<|hi|>")


class FakePipeline:
    def __init__(self, fail: bool = False) -> None:
        self.fail = fail
        self.calls = 0

    def transcribe(self, samples: list[float], language: str, prompt: str) -> str:
        self.calls += 1
        if self.fail:
            raise RuntimeError("ZE_RESULT_ERROR_DEVICE_LOST")
        return f" text {language} "


def test_npu_failure_falls_back_to_cpu_and_stays_there():
    """Live 2026-12-10: the NPU once reported 'device lost'; a clip must still be transcribed."""
    npu, cpu = FakePipeline(fail=True), FakePipeline()
    made: list[str] = []

    def factory(device: str) -> FakePipeline:
        made.append(device)
        return npu if device == "NPU" else cpu

    engine = server.Engine("unused", "NPU", factory=factory)
    assert engine.transcribe([0.0], "<|hi|>", "") == "text <|hi|>"
    assert engine.device == "CPU" and made == ["NPU", "CPU"]
    assert engine.transcribe([0.0], "<|hi|>", "") == "text <|hi|>"
    assert npu.calls == 1 and cpu.calls == 2


def test_server_refuses_non_loopback_hosts():
    with pytest.raises(SystemExit):
        server.main(["--model", "x", "--host", "0.0.0.0"])
