"""Voice chat: private speech-to-text through a loopback whisper.cpp server (owner request 2026-12-10)."""

import asyncio
import struct

import httpx
import pytest
from fastapi.testclient import TestClient
from test_enterprise_agent import build_his_mock

from his_ai.native_workspace import create_app
from his_ai.speech import (
    MAX_AUDIO_SECONDS,
    SpeechToText,
    clean_transcript,
    wav_duration,
)

TRANSCRIBE = "/internal/workspace/transcribe"
HEADERS = {"Authorization": "Bearer valid-admin", "Origin": "http://localhost:5173", "Content-Type": "audio/wav"}
PARAMS = {"branchId": 1, "roleId": 5101}


def wav(seconds: float, *, rate: int = 16_000, channels: int = 1, bits: int = 16) -> bytes:
    frames = int(seconds * rate)
    data = b"\x00\x00" * frames * channels
    fmt = struct.pack("<HHIIHH", 1, channels, rate, rate * channels * bits // 8, channels * bits // 8, bits)
    body = b"WAVE" + b"fmt " + struct.pack("<I", len(fmt)) + fmt + b"data" + struct.pack("<I", len(data)) + data
    return b"RIFF" + struct.pack("<I", len(body)) + body


def whisper_server(text: str = " List vendor names.", seen: list[httpx.Request] | None = None) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(request)
        assert request.url.path == "/inference"
        return httpx.Response(200, json={"text": text})

    return httpx.MockTransport(handler)


def test_wav_duration_accepts_only_short_16khz_mono_pcm():
    assert wav_duration(wav(2.0)) == pytest.approx(2.0)
    for bad in (b"", b"not audio", wav(2.0, rate=44_100), wav(2.0, channels=2), wav(2.0, bits=8),
                wav(0.1), wav(MAX_AUDIO_SECONDS + 1)):
        with pytest.raises(ValueError):
            wav_duration(bad)


def test_clean_transcript_drops_whisper_markers_and_silence_phrases():
    assert clean_transcript("  [BLANK_AUDIO] ") == ""
    assert clean_transcript(" (music) list   vendor names [noise]") == "list vendor names"
    assert clean_transcript("Thanks for watching!") == ""
    assert clean_transcript("vendor ka naam batao") == "vendor ka naam batao"
    assert len(clean_transcript("word " * 400)) <= 1000


def test_speech_server_must_be_on_loopback():
    """Recordings can hold patient names, so they never leave this machine (patient data stays local)."""
    with pytest.raises(ValueError):
        SpeechToText("http://speech.example.com:8080")
    SpeechToText("http://127.0.0.1:18082")


def test_transcribe_sends_the_clip_with_his_vocabulary_hint():
    seen: list[httpx.Request] = []
    stt = SpeechToText("http://127.0.0.1:18082", transport=whisper_server(seen=seen))
    assert asyncio.run(stt.transcribe(wav(1.5))) == "List vendor names."
    body = seen[0].content
    assert b'name="file"' in body and b"vendor" in body and b'name="language"' in body


def build(speech: SpeechToText | None, his: httpx.MockTransport | None = None) -> TestClient:
    return TestClient(create_app(5257, 5173, None, "gemini-3.5-flash-lite", his or build_his_mock(), speech=speech))


def test_transcribe_endpoint_needs_a_his_session_and_valid_audio():
    seen: list[httpx.Request] = []
    client = build(SpeechToText("http://127.0.0.1:18082", transport=whisper_server(seen=seen)))
    clip = wav(1.5)

    assert client.post(TRANSCRIBE, params=PARAMS, content=clip,
                       headers=HEADERS | {"Authorization": "Basic x"}).status_code == 401
    assert client.post(TRANSCRIBE, params=PARAMS, content=clip,
                       headers=HEADERS | {"Origin": "http://other.test"}).status_code == 403
    assert client.post(TRANSCRIBE, params=PARAMS, content=clip,
                       headers=HEADERS | {"Authorization": "Bearer expired"}).status_code == 401
    assert client.post(TRANSCRIBE, params=PARAMS, content=clip,
                       headers=HEADERS | {"Content-Type": "audio/webm"}).status_code == 415
    assert client.post(TRANSCRIBE, params=PARAMS, content=b"RIFFjunk", headers=HEADERS).json() == {"code": "INVALID_AUDIO"}
    too_long = client.post(TRANSCRIBE, params=PARAMS, content=wav(40), headers=HEADERS)
    assert too_long.status_code == 413
    assert seen == []

    ok = client.post(TRANSCRIBE, params=PARAMS, content=clip, headers=HEADERS)
    assert ok.status_code == 200 and ok.json() == {"text": "List vendor names."}
    assert ok.headers["Cache-Control"] == "no-store" and len(seen) == 1


def test_chat_body_limit_is_unchanged_for_other_routes():
    client = build(None)
    big = client.post("/internal/workspace/chat", headers=HEADERS | {"Content-Type": "application/json"},
                      content=b"x" * 20_000)
    assert big.status_code == 413


def test_transcribe_reports_unavailable_speech_without_failing_chat():
    client = build(None)
    res = client.post(TRANSCRIBE, params=PARAMS, content=wav(1.5), headers=HEADERS)
    assert res.status_code == 503 and res.json() == {"code": "SPEECH_UNAVAILABLE"}
    status = client.get("/internal/workspace/speech", headers=HEADERS)
    assert status.status_code == 200 and status.json() == {"available": False, "hindi": False, "translation": False}

    def down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused")

    broken = build(SpeechToText("http://127.0.0.1:18082", transport=httpx.MockTransport(down)))
    res = broken.post(TRANSCRIBE, params=PARAMS, content=wav(1.5), headers=HEADERS)
    assert res.status_code == 503 and res.json() == {"code": "SPEECH_UNAVAILABLE"}
    assert broken.get("/internal/workspace/speech", headers=HEADERS).json() == {"available": True, "hindi": False, "translation": False}


@pytest.mark.parametrize(("heard", "expected"), [
    # Voice test 2026-12-12: digits said in English while speaking Hindi come back as Devanagari words.
    ("वेंडर आर आर बी का कांटेक्ट नंबर एट एट ज़ीरो एट एट ज़ीरो फाइव ज़ीरो फोर सेवन करो",
     "वेंडर आर आर बी का कांटेक्ट नंबर 8808805047 करो"),
    ("पिन कोड दो दो एक शून्य एक शून्य है", "पिन कोड 221010 है"),
    ("नंबर नाइन एट सेवन सिक्स फाइव फोर थ्री टू वन ज़ीरो", "नंबर 9876543210"),
    # Short runs stay words: "एक वेंडर", "दो तीन दिन" are not numbers.
    ("एक वेंडर दिखाओ", "एक वेंडर दिखाओ"),
    ("दो तीन दिन में", "दो तीन दिन में"),
])
def test_spoken_hindi_digit_words_become_digits(heard: str, expected: str):
    assert clean_transcript(heard, language="hi") == expected


def test_digits_already_written_join_the_spoken_ones():
    # Live voice test 2026-12-12: "नंबर 888885 फॉर सेवन करो".
    assert clean_transcript("नंबर 888885 फॉर सेवन करो", language="hi") == "नंबर 88888547 करो"
    assert clean_transcript("फॉर एग्जांपल", language="hi") == "फॉर एग्जांपल"


@pytest.mark.parametrize(("heard", "language"), [
    # Owner 2026-12-12: in a noisy room the assistant acted on things nobody said. Whisper writes its own prompt
    # (which holds real commands) or stock phrases when it hears only noise.
    ("HIS hospital system: vendor, vendor master, GSTIN, drug licence, credit days.", "en"),
    ("Vendor ka naam batao, form continue karo.", "en"),
    ("vendor, vendor master, GSTIN, drug licence, credit days, pincode, OPD, IPD", "en"),
    ("एचआईएस अस्पताल सिस्टम: वेंडर, वेंडर मास्टर, जीएसटीआईएन", "hi"),
    ("Thank you.", "en"), ("Thank you so much.", "en"), ("Bye.", "en"), ("Hmm.", "en"), ("Okay.", "en"),
    ("you you you you", "en"), ("धन्यवाद।", "hi"), ("सब्सक्राइब करें", "hi"), ("हम्म", "hi"),
])
def test_text_whisper_makes_up_from_noise_is_dropped(heard, language):
    assert clean_transcript(heard, language=language) == ""


@pytest.mark.parametrize("said", [
    "vendor ka naam batao", "open vendor master", "show GSTIN of vendor rrb",
    "thank you, show vendor rrb", "okay open purchase order",
])
def test_real_requests_that_share_the_prompts_words_are_kept(said):
    assert clean_transcript(said) == said
