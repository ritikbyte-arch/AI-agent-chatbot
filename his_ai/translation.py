"""Hindi <-> English translation at the chat API edge (owner decision 2026-12-10: Hindi replies in Devanagari).

The agent, its shortcuts, tools, RBAC and confirmation cards stay English. A Hindi question is translated to English
before the agent runs and the English answer is translated to Hindi afterwards, by a local IndicTrans2 server
(`scripts/translation_server.py`) on loopback. Values must never change on the way: HIS names, IDs, numbers, GSTINs
and screen titles are swapped for placeholders before translation and put back afterwards; a sentence whose
placeholders do not come back intact stays English. Data lines (lists of records, tables, code) are not sent to the
model at all. Text is never logged or stored here.
"""

import asyncio
import os
import re
from collections.abc import Iterable
from urllib.parse import urlsplit

import httpx

LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
TIMEOUT_S = 30.0
BUSY_WAIT_S = 20.0
MAX_SEGMENT_CHARS = 2000
BATCH_SIZE = 16
HINDI, ENGLISH = "hin_Deva", "eng_Latn"

DEVANAGARI_RE = re.compile(r"[ऀ-ॿ]")
_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")
# "[n]" placeholders came through IndicTrans2 intact in both directions (2026-12-10 test: 4/4 sentences, int8); Latin
# tokens such as "XQ1Z" were transliterated into Devanagari and "<ID1>" lost its first number.
_PLACEHOLDER_FMT = "[{}]"
_PLACEHOLDER_RE = re.compile(r"\[(\d+)\]")
# Always protected: URLs, e-mail addresses, inline code, any word holding a digit (IDs, phones, GSTINs, amounts) and
# acronyms (GSTIN, OPD, HIS), which the model otherwise spells out letter by letter in Devanagari.
_ALWAYS_PROTECTED = (r"https?://\S+|[\w.+-]+@[\w-]+\.[\w.]+|`[^`]+`|[A-Za-z0-9/.:+-]*\d[A-Za-z0-9/.:+%-]*"
                     r"|\b[A-Z]{2,}s?\b")
# In a Hindi question, every run of Latin words is a name or HIS term (Kashi Medicos, GSTIN, OPD) and stays as typed.
_LATIN_RUN = r"[A-Za-z][A-Za-z0-9&.'/-]*(?:\s+[A-Za-z0-9][A-Za-z0-9&.'/-]*)*"
# In an English answer, a capitalised word run inside a sentence is a screen, button or field name ("click Save",
# "open Vendor Master"). Those stay English in Hindi replies so they match the screen, which stays English; the model
# otherwise produced nonsense such as "सेव फॉर यू" for "press Save for you" (live test 2026-12-10).
_UI_LABEL = r"(?<=[a-z,;)] )[A-Z][a-z]+(?: (?:of |and |& )?[A-Z][a-z]+)*"
# The agent's safety sentences get fixed wording: the model turned "Nothing has been saved." into "nothing is left"
# (live test 2026-12-10), and a save notice must never be ambiguous.
_FIXED_SENTENCES = {
    "Nothing has been saved.": "अभी कुछ भी सेव नहीं हुआ है।",
    "Nothing is saved until you confirm.": "आपकी पुष्टि के बिना कुछ भी सेव नहीं होगा।",
}
_BOLD = re.compile(r"\*\*([^*]{2,60})\*\*|__([^_]{2,60})__")
_SENTENCE_END = re.compile(r"(?<=[.!?।])\s+")
_LIST_PREFIX = re.compile(r"^(\s*(?:[-*+]|\d+[.)]|#{1,6}|>)\s+)")
# A list item that carries record data (an ID, phone, GSTIN, amount) is shown as the HIS data, not translated.
_DATA_VALUE = re.compile(r"\d{3,}|\bID\s*\d+|\(ID\b|\d+\s*[-|:]\s*\S")
_GLOSSARY = ((re.compile(r"\bInactive\b"), "निष्क्रिय"), (re.compile(r"\bActive\b"), "सक्रिय"))

# HIS terms written in Hindi script (by users and by the Hindi speech model) become the English HIS word before
# translation, so the agent finds the right screen: the model turns विक्रेता into "seller", not "vendor" (Hindi golden
# set, 2026-12-10). Longest first, so "वेंडर मास्टर" wins over "वेंडर".
_HIS_TERMS = {
    "वेंडर मास्टर": "Vendor Master", "विक्रेता": "vendor", "वेंडर": "vendor", "वेंडरों": "vendors",
    "विक्रेताओं": "vendors", "जीएसटीआईएन": "GSTIN", "जीएसटी": "GST", "ओपीडी": "OPD", "आईपीडी": "IPD",
    "जीआरएन": "GRN", "यूएचआईडी": "UHID", "एचआईएस": "HIS",
}
_HIS_TERM_RE = re.compile("|".join(sorted(map(re.escape, _HIS_TERMS), key=len, reverse=True)) + r"(?![ऀ-ॿ])")

UNAVAILABLE_NOTE ="हिन्दी अनुवाद अभी उपलब्ध नहीं है, इसलिए उत्तर अंग्रेज़ी में है।"


# While a guided form waits for a field value the reply is a value (a name, a phone), so it is never translated; only
# these whole-message Hindi control words are mapped to the commands the form understands (guided_form.SKIP_RE,
# workflow_engine.CANCEL_WORKFLOW_RE).
FORM_COMMANDS = {
    "छोड़ो": "skip", "छोड़ दो": "skip", "स्किप": "skip", "अगला": "next", "आगे बढ़ो": "skip", "कुछ नहीं": "none",
    "रद्द": "cancel", "रद्द करो": "cancel", "रद्द कर दो": "cancel", "कैंसिल": "cancel", "कैंसिल करो": "cancel",
    "बंद करो": "stop",
}
# Values in tool results that are ordinary words, not names: leaving them unprotected lets the sentence read naturally.
_COMMON_VALUES = frozenset({"active", "inactive", "yes", "no", "true", "false", "none", "null", "n/a", "na"})
MAX_TERMS = 200


def form_reply(text: str) -> str:
    """A reply to a form question: digits normalised, Hindi control words mapped, everything else exactly as typed."""
    text = normalize_digits(text).strip()
    return FORM_COMMANDS.get(text.strip(" ।.!"), text)


def terms_from(values: object, *, answer: str = "", titles: Iterable[str] = ()) -> list[str]:
    """Names to keep unchanged: screen titles and the text values in this turn's tool results (vendor names, cities,
    drug licence numbers), limited to those the answer actually shows."""
    found: set[str] = set()

    def walk(value: object, depth: int = 0) -> None:
        if depth > 6 or len(found) >= MAX_TERMS:
            return
        if isinstance(value, str):
            value = value.strip()
            if (3 <= len(value) <= 80 and re.search(r"[A-Za-z]", value) and value.casefold() not in _COMMON_VALUES
                    and (not answer or value in answer)):
                found.add(value)
        elif isinstance(value, dict):
            for item in value.values():
                walk(item, depth + 1)
        elif isinstance(value, (list, tuple)):
            for item in value:
                walk(item, depth + 1)

    walk(values)
    walk(list(titles))
    return sorted(found, key=len, reverse=True)


class TranslationUnavailable(Exception):
    """The translation server could not be reached, was busy too long or answered badly."""


def has_devanagari(text: str) -> bool:
    return bool(DEVANAGARI_RE.search(text))


def normalize_digits(text: str) -> str:
    """Devanagari digits (०-९) to ASCII, so IDs and amounts reach the agent in the form HIS stores them."""
    return text.translate(_DIGITS)


# The assistant is female (owner 2026-12-11); the translator writes first-person verbs in the masculine. Only forms that
# can only be first person are changed: "-ा हूँ/हूं" and the "-ूँगा" future; "सका" only next to "मैं" (not "मैंने").
_FIRST_PERSON_PRESENT = re.compile(r"(?<=[ऀ-ॿ])ा(\s+हू[ँं])")
_FIRST_PERSON_FUTURE = re.compile(r"(ू[ँं]|ऊ[ँं])गा(?![ऀ-ॣ])")  # ॣ: letters and signs, not "।"
_I_SUBJECT = re.compile(r"(?:^|\s)मैं(?:\s|$)")
_COULD_MASC = re.compile(r"(?<![ऀ-ॣ])(सका|सकता)(?![ऀ-ॣ])")


def feminine_first_person(sentence: str) -> str:
    """"मैं … कर सका / रहा हूँ / दूँगा" → "सकी / रही हूँ / दूँगी" (voice test 2026-12-12)."""
    sentence = _FIRST_PERSON_PRESENT.sub(r"ी\1", sentence)
    sentence = _FIRST_PERSON_FUTURE.sub(r"\1गी", sentence)
    if _I_SUBJECT.search(sentence):
        sentence = _COULD_MASC.sub(lambda m: "सकी" if m.group(1) == "सका" else "सकती", sentence)
    return sentence


# "<vendor> का <field> <value> करो/बदलो": a spoken vendor edit. The translator turns it into a question ("Give the
# contact number of the RRB 8808805047", voice test 2026-12-12), so it is rewritten in code into the English sentence
# vendor_desk parses. Field names are the desk's English ones; the desk still validates the value.
_EDIT_FIELDS = (
    (r"(?:कांटेक्ट|कॉन्टैक्ट|कॉन्टेक्ट|संपर्क|मोबाइल|फोन|फ़ोन)(?:\s+(?:नंबर|नम्बर|संख्या))?", "contact number"),
    (r"(?:ई-?मेल)(?:\s+आईडी)?", "email"),
    (r"पिन\s*कोड", "pincode"),
    (r"GSTIN(?:\s+(?:नंबर|नम्बर))?|GST\s+(?:नंबर|नम्बर)", "GSTIN"),
    (r"क्रेडिट\s+(?:डेज़|डेज|डे|दिन)", "credit days"),
    (r"पता|एड्रेस", "address"),
    (r"ड्रग\s+लाइसेंस(?:\s+(?:नंबर|नम्बर))?", "drug licence"),
)
_EDIT_FIELD_NAMES = {f"f{i}": english for i, (_, english) in enumerate(_EDIT_FIELDS)}
_HINDI_FIELD_EDIT = re.compile(
    r"^\s*(?:vendor\s+)?(?P<name>\S.*?)\s+(?:का|की|के)\s+(?:"
    + "|".join(f"(?P<f{i}>{pattern})" for i, (pattern, _) in enumerate(_EDIT_FIELDS))
    + r")\s+(?:को\s+)?(?:बदल\s*कर\s+)?(?P<value>\S.*?)\s+"
    r"(?:करो|कर\s+दो|करें|कर\s+दीजिए|कर\s+दीजिये|बदलो|बदल\s+दो|बदलें|रखो|रख\s+दो)\s*[।.!?]?\s*$")
# Letters spelled out in Hindi ("आर आर बी" = RRB): vendor short names are often said this way.
_SPELLED_LETTERS = {
    "ए": "A", "बी": "B", "सी": "C", "डी": "D", "ई": "E", "एफ": "F", "जी": "G", "एच": "H", "आई": "I", "जे": "J",
    "के": "K", "एल": "L", "एम": "M", "एन": "N", "ओ": "O", "पी": "P", "क्यू": "Q", "आर": "R", "एस": "S", "टी": "T",
    "यू": "U", "वी": "V", "डब्ल्यू": "W", "एक्स": "X", "वाई": "Y", "जेड": "Z", "ज़ेड": "Z",
}


def _name_parts(name: str) -> list[tuple[bool, str]]:
    """Splits a spoken vendor name into (needs translation, text) runs: spelled letters joined ("RRB"), Latin words
    kept, other Hindi words grouped for the translator."""
    parts: list[tuple[str, str]] = []  # (kind, text)
    for word in name.split():
        kind = "letter" if word in _SPELLED_LETTERS else "hindi" if has_devanagari(word) else "latin"
        text = _SPELLED_LETTERS.get(word, word)
        if parts and kind in ("letter", "hindi") and parts[-1][0] == kind:
            joined = parts[-1][1] + text if kind == "letter" else f"{parts[-1][1]} {text}"
            parts[-1] = (kind, joined)
        else:
            parts.append((kind, text))
    return [(kind == "hindi", text) for kind, text in parts]


def apply_glossary(line: str) -> str:
    for pattern, hindi in _GLOSSARY:
        line = pattern.sub(hindi, line)
    return line


def protect(text: str, terms: Iterable[str] = (), *, latin_runs: bool = False,
            labels: bool = False) -> tuple[str, list[str]]:
    """Swaps values for placeholders in one left-to-right pass. Known terms are tried first, longest first, so a name
    is never split by a smaller match; text that already looks like a placeholder is protected as a value too."""
    values: list[str] = []

    def hold(match: re.Match[str]) -> str:
        values.append(match.group(0))
        return _PLACEHOLDER_FMT.format(len(values))

    known = sorted({t for t in terms if t and len(t.strip()) > 1}, key=len, reverse=True)
    parts = [_PLACEHOLDER_RE.pattern, *(re.escape(t) for t in known), _ALWAYS_PROTECTED]
    if latin_runs:
        parts.append(_LATIN_RUN)
    if labels:
        parts.append(_UI_LABEL)
    return re.sub("|".join(parts), hold, text), values


def restore(text: str, values: list[str]) -> str | None:
    """Puts the values back; None when a placeholder was lost, repeated or invented by the model."""
    found = [int(n) for n in _PLACEHOLDER_RE.findall(text)]
    if sorted(found) != list(range(1, len(values) + 1)):
        return None
    return _PLACEHOLDER_RE.sub(lambda m: values[int(m.group(1)) - 1], text)


def _is_data_line(body: str, prefix: str) -> bool:
    return body.lstrip().startswith("|") or bool(prefix.strip() and prefix.strip()[0] in "-*+0123456789"
                                                 and _DATA_VALUE.search(body))


class Translator:
    """Client for `scripts/translation_server.py` POST /translate. One request at a time, as the server runs them."""

    def __init__(self, url: str, *, timeout: float = TIMEOUT_S, transport: httpx.AsyncBaseTransport | None = None):
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https") or parts.hostname not in LOOPBACK_HOSTS:
            raise ValueError("AI_TRANSLATION_URL must be a loopback http(s) address; chat text may hold patient data.")
        self.endpoint = url.rstrip("/") + "/translate"
        self.timeout = timeout
        self.transport = transport
        self._slot = asyncio.Semaphore(1)

    async def _translate(self, texts: list[str], src: str, tgt: str) -> list[str]:
        if not texts:
            return []
        try:
            await asyncio.wait_for(self._slot.acquire(), BUSY_WAIT_S)
        except TimeoutError as exc:
            raise TranslationUnavailable from exc
        try:
            out: list[str] = []
            async with httpx.AsyncClient(timeout=self.timeout, transport=self.transport, trust_env=False) as client:
                for start in range(0, len(texts), BATCH_SIZE):
                    batch = texts[start:start + BATCH_SIZE]
                    response = await client.post(self.endpoint, json={"text": batch, "src": src, "tgt": tgt})
                    response.raise_for_status()
                    result = response.json().get("text")
                    if not isinstance(result, list) or len(result) != len(batch) or not all(
                            isinstance(t, str) for t in result):
                        raise TranslationUnavailable("bad translation response")
                    out.extend(result)
            return out
        except (httpx.HTTPError, ValueError) as exc:
            raise TranslationUnavailable from exc
        finally:
            self._slot.release()

    async def to_english(self, question: str, terms: Iterable[str] = ()) -> str:
        """Hindi question -> English. Latin-script words (names, HIS terms) and numbers pass through as typed."""
        question = _HIS_TERM_RE.sub(lambda m: _HIS_TERMS[m.group(0)], normalize_digits(question))
        if not has_devanagari(question):
            return question
        edit = _HINDI_FIELD_EDIT.match(question)
        if edit:
            return await self._field_edit(edit)
        sentences = [s for s in _SENTENCE_END.split(question.strip()) if s]
        held = [protect(s, terms, latin_runs=True) for s in sentences]
        translated = await self._translate([h[0] for h in held], HINDI, ENGLISH)
        parts = []
        for original, (_, values), english in zip(sentences, held, translated, strict=True):
            restored = restore(english, values)
            # A lost placeholder would change a value; the agent gets the sentence as typed instead.
            parts.append(restored if restored is not None else original)
        return " ".join(p.strip() for p in parts)

    async def _field_edit(self, edit: re.Match[str]) -> str:
        """"आर आर बी का कांटेक्ट नंबर 8808805047 करो" -> "change contact number of vendor RRB to 8808805047". Only the
        Hindi words of the name and a Hindi value go to the translator, in one request."""
        field = next(_EDIT_FIELD_NAMES[key] for key, value in edit.groupdict().items()
                     if key in _EDIT_FIELD_NAMES and value)
        parts = _name_parts(edit.group("name"))
        value = edit.group("value").strip()
        hindi = [text for needs, text in parts if needs] + ([value] if has_devanagari(value) else [])
        english = iter(await self._translate(hindi, HINDI, ENGLISH) if hindi else [])
        name = " ".join(next(english).strip() if needs else text for needs, text in parts)
        if has_devanagari(value):
            value = next(english).strip()
        return f"change {field} of vendor {name} to {value}"

    async def to_hindi(self, answer: str, terms: Iterable[str] = ()) -> str:
        """English answer -> Hindi, line by line. Code, tables and record lines keep the exact HIS text."""
        terms = list(terms)
        lines = answer.split("\n")
        jobs: list[tuple[int, int, str, list[str], str]] = []  # line, sentence, protected, values, original
        layout: list[tuple[str, list[str]] | None] = []  # per line: (prefix, sentences) or None when kept as is
        in_code = False
        for index, line in enumerate(lines):
            if line.lstrip().startswith("```"):
                in_code = not in_code
                layout.append(None)
                continue
            match = _LIST_PREFIX.match(line)
            prefix = match.group(1) if match else ""
            body = line[len(prefix):]
            if in_code or not body.strip() or not re.search(r"[A-Za-z]", body):
                layout.append(None)
                continue
            if _is_data_line(body, prefix):
                lines[index] = apply_glossary(line)
                layout.append(None)
                continue
            # Short bold text is a label or a name (**Save**, **Kashi Medicos**): kept English. Whole bold sentences
            # ("**Nothing has been saved.**") are prose and get translated.
            line_terms = [t for m in _BOLD.finditer(body) if len((t := m.group(1) or m.group(2)).split()) <= 4
                          and not t.rstrip().endswith((".", "!", "?"))]
            sentences = [s for s in _SENTENCE_END.split(body.replace("**", "").replace("__", "").strip()) if s]
            layout.append((prefix, sentences))
            for position, sentence in enumerate(sentences):
                text, values = protect(sentence, [*terms, *line_terms], labels=True)
                if (sentence.strip() not in _FIXED_SENTENCES and len(text) <= MAX_SEGMENT_CHARS
                        and re.search(r"[A-Za-z]{2,}", _PLACEHOLDER_RE.sub("", text))):
                    jobs.append((index, position, text, values, sentence))
        translated = await self._translate([job[2] for job in jobs], ENGLISH, HINDI)
        done: dict[tuple[int, int], str] = {}
        for index, entry in enumerate(layout):
            for position, sentence in enumerate(entry[1] if entry else []):
                if sentence.strip() in _FIXED_SENTENCES:
                    done[(index, position)] = _FIXED_SENTENCES[sentence.strip()]
        for (index, position, _, values, original), hindi in zip(jobs, translated, strict=True):
            if (index, position) in done:
                continue
            restored = restore(hindi, values)
            done[(index, position)] = feminine_first_person(restored.strip()) if restored is not None else original
        for index, entry in enumerate(layout):
            if entry is None:
                continue
            prefix, sentences = entry
            lines[index] = prefix + " ".join(done.get((index, p), s) for p, s in enumerate(sentences))
        return "\n".join(lines)


def from_environment() -> Translator | None:
    url = os.environ.get("AI_TRANSLATION_URL", "").strip()
    return Translator(url) if url else None
