"""Private speech-to-text for voice chat (owner request 2026-12-10).

The browser records one spoken turn as 16 kHz mono 16-bit WAV and the AI service forwards it to a whisper.cpp server
(`scripts/Start-SpeechModel.ps1`) on loopback. Recordings can hold patient names, so the server must be local, audio
is never stored and transcripts are never logged. Replies are spoken by the browser's offline Windows voices.
"""

import asyncio
import os
import re
import struct
from urllib.parse import urlsplit

import httpx

LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
SAMPLE_RATE = 16_000
MIN_AUDIO_SECONDS = 0.3
# One spoken chat turn. The speech server's encoder window (--audio-ctx 768) covers 15 s, which halves the time per
# clip against the full 30 s window (2026-12-10: ~1.5 s instead of ~3.2 s on this laptop). Keep the two in step.
MAX_AUDIO_SECONDS = 15
# Header room on top of the PCM samples; the body limit for the transcribe route.
MAX_AUDIO_BYTES = MAX_AUDIO_SECONDS * SAMPLE_RATE * 2 + 4096
MAX_TRANSCRIPT_CHARS = 1000
TIMEOUT_S = 20.0
BUSY_WAIT_S = 10.0

# Whisper spells HIS terms better when they appear in the prompt; the Hinglish line keeps Hindi speech in Latin script,
# which is what the agent's Hinglish handling expects.
VOCABULARY_HINT = ("HIS hospital system: vendor, vendor master, GSTIN, drug licence, credit days, pincode, OPD, IPD, "
                   "patient registration, approval. Vendor ka naam batao, form continue karo.")
# Hindi chats use a separate Hindi-tuned model (scripts/Start-SpeechModel.ps1 -Language hi) that writes Devanagari;
# the chat API translates the text to English for the agent (his_ai/translation.py).
HINDI_VOCABULARY_HINT = ("एचआईएस अस्पताल सिस्टम: वेंडर, वेंडर मास्टर, जीएसटीआईएन, ड्रग लाइसेंस, क्रेडिट डेज़, पिनकोड, "
                         "ओपीडी, आईपीडी, मरीज़ पंजीकरण, अनुमोदन।")
SPEECH_LANGUAGES = ("en", "hi")

_MARKER_RE = re.compile(r"\[[^\]]{0,40}\]|\([^)]{0,40}\)|\*[^*]{0,40}\*")
# Phrases Whisper is known to produce from silence or noise rather than speech. Alone they never ask the assistant
# for anything, so dropping one a user really said loses nothing (owner 2026-12-12: noise was acted on).
_SILENCE_PHRASES = frozenset({
    "thanks for watching", "thank you for watching", "please subscribe", "subtitles by the amara.org community",
    "you", "thank you", "thank you so much", "thank you very much", "thanks", "bye", "bye bye", "goodbye", "hmm",
    "mm", "uh", "um", "ah", "oh", "okay", "ok", "so", "the", "i", "music", "applause", "silence",
    "धन्यवाद", "शुक्रिया", "सब्सक्राइब करें", "चैनल को सब्सक्राइब करें", "हम्म", "हां", "अच्छा",
})
_PUNCTUATION_RE = re.compile(r"[।॥]+|[^\w\sऀ-ॿ]+")  # Devanagari vowel signs are not \w
# Whisper's prompt holds real commands ("vendor master", "form continue karo"); from noise it often writes the prompt
# back. Five or more words copied from it are an echo, not a request ("vendor ka naam batao" alone is kept).
MIN_PROMPT_ECHO_WORDS = 5


class SpeechBusy(Exception):
    """Another clip is still being transcribed and the wait ran out."""


def wav_duration(data: bytes) -> float:
    """Seconds of audio in a 16 kHz mono 16-bit PCM WAV; ValueError for anything else or outside the allowed length."""
    if len(data) < 44 or data[:4] != b"RIFF" or data[8:12] != b"WAVE":
        raise ValueError("not a WAV file")
    offset, fmt, samples = 12, None, None
    while offset + 8 <= len(data):
        chunk, size = data[offset:offset + 4], struct.unpack_from("<I", data, offset + 4)[0]
        start = offset + 8
        if chunk == b"fmt " and size >= 16:
            fmt = struct.unpack_from("<HHIIHH", data, start)
        elif chunk == b"data":
            samples = min(size, len(data) - start)
            break
        offset = start + size + (size & 1)
    if fmt is None or samples is None:
        raise ValueError("WAV file without format or data")
    audio_format, channels, rate, _, _, bits = fmt
    if (audio_format, channels, rate, bits) != (1, 1, SAMPLE_RATE, 16):
        raise ValueError("audio must be 16 kHz mono 16-bit PCM")
    seconds = samples / (SAMPLE_RATE * 2)
    if not MIN_AUDIO_SECONDS <= seconds <= MAX_AUDIO_SECONDS:
        raise ValueError("audio length out of range")
    return seconds


# Digit words the Hindi model writes in Devanagari: English digits as spoken in India, then Hindi ones.
_HINDI_DIGIT_WORDS = {
    **dict.fromkeys(("ज़ीरो", "जीरो", "ज़ेरो", "जेरो", "शून्य"), "0"),
    **dict.fromkeys(("वन", "एक"), "1"),
    **dict.fromkeys(("टू", "दो"), "2"),
    **dict.fromkeys(("थ्री", "थ्रि", "तीन"), "3"),
    **dict.fromkeys(("फोर", "फ़ोर", "फॉर", "चार"), "4"),
    **dict.fromkeys(("फाइव", "फ़ाइव", "फाईव", "पांच", "पाँच"), "5"),
    **dict.fromkeys(("सिक्स", "छह", "छः", "छे"), "6"),
    **dict.fromkeys(("सेवन", "सेवेन", "सात"), "7"),
    **dict.fromkeys(("एट", "एइट", "ऐट", "आठ"), "8"),
    **dict.fromkeys(("नाइन", "नाईन", "नौ"), "9"),
}
# Three or more in a row are a number (phone, pincode); "एक वेंडर" or "दो तीन दिन" stay words.
_MIN_SPOKEN_DIGITS = 3


def _spoken_digits(text: str) -> str:
    words = text.split(" ")
    out: list[str] = []
    run: list[str] = []
    for word in [*words, ""]:
        # Whisper writes some digits as numbers and others as words in one number ("888885 फॉर सेवन").
        if word in _HINDI_DIGIT_WORDS or (word.isascii() and word.isdigit() and run):
            run.append(word)
            continue
        if run and not run[0].isdigit() and out and out[-1].isascii() and out[-1].isdigit():
            run.insert(0, out.pop())  # "888885" came just before the first word
        if sum(len(_HINDI_DIGIT_WORDS.get(w, w)) for w in run) >= _MIN_SPOKEN_DIGITS:
            out.append("".join(_HINDI_DIGIT_WORDS.get(w, w) for w in run))
        else:
            out.extend(run)
        run = []
        out.append(word)
    return " ".join(out[:-1])


def _words(text: str) -> str:
    return " ".join(_PUNCTUATION_RE.sub(" ", text.casefold()).split())


def is_made_up(text: str) -> bool:
    """Text Whisper writes from noise: a stock phrase, one word over and over, or a piece of its own prompt."""
    words = _words(text)
    if not words or words in _SILENCE_PHRASES:
        return True
    tokens = words.split()
    if len(tokens) >= 3 and len(set(tokens)) == 1:
        return True
    return len(tokens) >= MIN_PROMPT_ECHO_WORDS and any(words in _words(hint)
                                                        for hint in (VOCABULARY_HINT, HINDI_VOCABULARY_HINT))


def clean_transcript(text: str, *, language: str = "en") -> str:
    """Drops Whisper's sound markers ([BLANK_AUDIO], (music)) and phrases it invents from silence.

    Hindi: spoken digit words become digits ("एट एट ज़ीरो …" → "880…"), so numbers reach the desks and survive
    translation (voice test 2026-12-12).
    """
    cleaned = " ".join(_MARKER_RE.sub(" ", text).split())
    if is_made_up(cleaned):
        return ""
    if language == "hi":
        cleaned = _spoken_digits(cleaned)
    return cleaned[:MAX_TRANSCRIPT_CHARS].strip()


class SpeechToText:
    """Client for whisper.cpp's `whisper-server` POST /inference. One clip at a time, as the server runs them."""

    def __init__(self, url: str, *, timeout: float = TIMEOUT_S, transport: httpx.AsyncBaseTransport | None = None,
                 language: str = "en"):
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https") or parts.hostname not in LOOPBACK_HOSTS:
            raise ValueError("AI_SPEECH_URL must be a loopback http(s) address; recordings may hold patient data.")
        if language not in SPEECH_LANGUAGES:
            raise ValueError("Unsupported speech language")
        self.language = language
        self.endpoint = url.rstrip("/") + "/inference"
        self.timeout = timeout
        self.transport = transport
        self._slot = asyncio.Semaphore(1)

    async def transcribe(self, audio: bytes) -> str:
        try:
            await asyncio.wait_for(self._slot.acquire(), BUSY_WAIT_S)
        except TimeoutError as exc:
            raise SpeechBusy from exc
        try:
            # English decoding for English and Hinglish (see VOCABULARY_HINT): Hinglish comes back in Latin script.
            hint = HINDI_VOCABULARY_HINT if self.language == "hi" else VOCABULARY_HINT
            fields = {"response_format": "json", "temperature": "0.0", "language": self.language,
                      "prompt": hint, "no_timestamps": "true"}
            async with httpx.AsyncClient(timeout=self.timeout, transport=self.transport, trust_env=False) as client:
                response = await client.post(self.endpoint, data=fields,
                                             files={"file": ("speech.wav", audio, "audio/wav")})
            response.raise_for_status()
            text = response.json().get("text")
            return clean_transcript(text, language=self.language) if isinstance(text, str) else ""
        finally:
            self._slot.release()


def from_environment() -> SpeechToText | None:
    url = os.environ.get("AI_SPEECH_URL", "").strip()
    return SpeechToText(url) if url else None


def hindi_from_environment() -> SpeechToText | None:
    url = os.environ.get("AI_SPEECH_URL_HI", "").strip()
    return SpeechToText(url, language="hi") if url else None
