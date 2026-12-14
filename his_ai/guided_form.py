"""Guided filling for any HIS entry screen, driven by the live screen inspector instead of per-form code.

The assistant opens the screen the user asked for, reads that screen's own fields (label, required flag, type,
dropdown options and whether the field already holds a value), then asks for the required fields first and the
optional ones after, one at a time. Every accepted answer is filled on the screen. Saving stays with the screen's
own Save button, so HIS validation and backend RBAC still decide what is stored; the assistant never saves.

Patient registration, user, role and appointment requests keep their dedicated workflows (they also resolve HIS
master IDs or call write tools), so this module stays out of those.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date
from typing import Any

from .field_glossary import meaning
from .his_adapter import match_option

WORKFLOW = "guided_form"

# Form-control words the user can send instead of a value.
SKIP_RE = re.compile(r"^(?:skip|pass|next|none|n/?a|skip this|chhodo|aage badho)[.!]?$", re.IGNORECASE)
DONE_RE = re.compile(
    r"^(?:done(?:\s*[—–-]\s*ready to save)?|finish(?:ed)?|that'?s all|ready to save|save(?:\s+(?:it|this|now|the\s+form))?(?:\s*/\s*confirm(?:\s+now)?)?|confirm(?:\s+now)?|"
    r"bas|ho gaya|save karo)[.!]?$",
    re.IGNORECASE,
)
HELP_RE = re.compile(r"^(?:explain this field|what is this field|help|is field ka matlab)[.?!]?$", re.IGNORECASE)
# Also the words that bring back a cancelled form ("Resume form"); see ``WorkspaceStore.resume_workflow_state``.
CONTINUE_RE = re.compile(
    r"^(?:continue|resume|start filling|shuru karo|(?:resume|continue)\s+(?:the\s+|my\s+)?(?:form|filling|workflow)|"
    r"form\s+(?:continue|resume|phir\s+se\s+shuru)\s+karo)[.!]?$",
    re.IGNORECASE,
)
# A question about the field (its meaning, its options) sent while the assistant waits for a value. Owner test
# 2026-12-09: "Packing/Conversion Factor , what is this means" and "give me salt list" were saved as values.
ASKS_ABOUT_FIELD_RE = re.compile(
    r"\?\s*$|\b(?:what(?:'s)?|meaning|means?|explain|matlab|kya (?:hai|hota|likh\w*)|samjha\w*|why|"
    r"how (?:do|to|should)|which (?:one|option)|list|options?|show me|bata(?:o|iye|ein))\b",
    re.IGNORECASE,
)

_FILL_SCREEN_RE = re.compile(
    r"\b(?:fill|complete)\s+(?:in\s+)?(?:this|the|my|current)?\s*(?:form|screen|page|entry)\b|"
    r"\bhelp\s+me\s+(?:fill|complete)\b|\b(?:form|screen)\s+(?:bharo|bhar\s+do|fill\s+karo)\b|"
    r"\bis\s+(?:form|screen)\s+ko\s+(?:bharo|bhar\s+do|fill\s+karo)\b|"
    # "fill all above detail on my vendor page form", "fill it on the form" (owner's vendor chat, 2026-12-09)
    r"\bfill\b(?:\s+\w+){0,6}?\s+(?:on|in|into)\s+(?:the\s+|my\s+|this\s+)?(?:\w+\s+){0,2}(?:form|screen|page)\b|"
    # "start filling my missing field", "fill the remaining fields" (owner's vendor chat, 2026-12-10)
    r"\bfill(?:ing)?\s+(?:in\s+)?(?:all\s+)?(?:the\s+|my\s+)?(?:missing|remaining|empty|baaki|baki)\s+"
    r"(?:fields?|details?)\b",
    re.IGNORECASE,
)
# "open vendor master and add this": the screen is named after "open".
_OPEN_AND_ADD_RE = re.compile(
    r"\bopen\s+(?:the\s+)?(?P<obj>[a-z][a-z0-9 &/-]{1,60}?)\s+(?:and|&|then)\s+(?:add|fill|create|enter)\b",
    re.IGNORECASE,
)
_ADD_OBJECT_RE = re.compile(
    r"\b(?:add|create|make|enter|book|register)\s+(?:a\s+|an\s+|new\s+|naya\s+|nayi\s+)*(?P<obj>[a-z][a-z0-9 &/-]{1,60})|"
    r"\b(?:naya|nayi|new)\s+(?P<obj2>[a-z][a-z0-9 &/-]{1,60}?)\s+(?:add|create|banao|bana\s+do|karo|entry)\b",
    re.IGNORECASE,
)
# Read requests that mention "new" are not form requests ("show new admissions").
_READ_RE = re.compile(
    r"^\s*(?:how|what|why|where|when|which|who|can|could|explain|steps?|show|list|view|display|find|search|"
    r"check|count|get|give|report|kitne|kitni|kaun|batao|dikhao)\b|\b(?:kaise|samjhao|training)\b",
    re.IGNORECASE,
)
_OBJECT_STOP = frozenset({
    "for", "with", "named", "name", "called", "age", "aged", "mobile", "phone", "and", "of", "in", "to", "which",
    "that", "who", "is", "please", "karo", "kar", "banao", "do", "me", "mein", "ka", "ki", "ke", "entry", "record",
    "details", "detail", "form", "now", "on", "at", "from", "screen", "page", "here", "this", "the",
    "their", "its", "his", "her", "whose", "it", "them", "above", "all",
})
# Words before the object that do not name it ("add this vendor", "add the vendor").
_LEADING_SKIP = frozenset({"this", "that", "these", "those", "the", "a", "an", "my", "our", "new", "naya", "nayi", "ek"})
_GENERIC_OBJECTS = frozenset({"form", "entry", "record", "data", "detail", "one", "new"})
# Words a screen title adds that do not name what is entered ("Item Master" is where items are added).
_TITLE_FILLER = frozenset({"master", "screen", "entry", "form", "page"})
_MAX_SCREEN_CHOICES = 4
# Handled by dedicated workflows or write tools.
_DEDICATED_OBJECTS = frozenset({"patient", "user", "role", "appointment", "chat", "conversation", "message"})

_SKIPPED_TYPES = frozenset({"file", "search", "submit", "button", "reset", "image", "hidden", "password"})
_NON_FORM_LABEL_RE = re.compile(r"^(?:search|filter|show\b|entries\b|page\b|go to)|\bsearch\b", re.IGNORECASE)
_SAVE_BUTTON_RE = re.compile(r"\b(?:save|create|submit|add|update|register)\b", re.IGNORECASE)
_MAX_CHIPS = 6


@dataclass(frozen=True)
class FormTarget:
    route: str
    title: str
    candidates: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class FormField:
    label: str
    required: bool
    field_type: str
    options: tuple[str, ...]
    hint: str
    filled: bool


@dataclass
class GuidedTurn:
    """What one turn produced. ``workflow_engine`` turns it into a sanitised WorkflowOutcome."""

    answer: str
    ui_actions: list[dict[str, Any]] = field(default_factory=list)
    follow_ups: list[str] = field(default_factory=list)
    task_state: dict[str, Any] | None = None
    state: dict[str, Any] | None = None  # collected fields to save; None clears the workflow
    missing: list[str] = field(default_factory=list)
    stage: str = "collecting"


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.casefold())


def _singular(word: str) -> str:
    if len(word) > 3 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
        return word[:-1]
    return word


def _norm_label(label: str) -> str:
    return re.sub(r"[^a-z0-9]", "", label.casefold())


def _page_title(page: Any) -> str:
    return str(page.get("title") or "") if isinstance(page, dict) else str(getattr(page, "title", "") or "")


def _object_words(question: str) -> list[str]:
    m = _ADD_OBJECT_RE.search(question)
    raw = (m.group("obj") or m.group("obj2") or "") if m else ""
    words = _words(raw)
    while words and words[0] in _LEADING_SKIP:
        words = words[1:]
    if not words and (opened := _OPEN_AND_ADD_RE.search(question)):
        words = _words(opened.group("obj"))
    out: list[str] = []
    for word in words:
        if word in _OBJECT_STOP or word.isdigit():
            break
        out.append(_singular(word))
        if len(out) == 4:
            break
    return out


def name_in_request(question: str, title: str) -> str:
    """The name typed after the screen in "add new vendor guru medico" ("guru medico"), else ""."""
    m = _ADD_OBJECT_RE.search(question)
    raw = (m.group("obj") or m.group("obj2") or "") if m else ""
    title_words = {_singular(w) for w in _words(title)} | _TITLE_FILLER
    parts = raw.split()
    while parts and (_singular(parts[0].casefold()) in title_words or parts[0].casefold() in _LEADING_SKIP):
        parts = parts[1:]
    name: list[str] = []
    for part in parts:
        if part.casefold() in _OBJECT_STOP or any(ch.isdigit() for ch in part):
            break
        name.append(part)
    text = " ".join(name).strip(" ,.-")
    return text if len(text) >= 2 and len(name) < len(raw.split()) else ""


_REQUEST_WORDS = frozenset({
    "add", "create", "make", "enter", "book", "register", "new", "naya", "nayi", "a", "an", "the", "please", "pls",
    "karo", "kar", "do", "banao", "bana", "fill", "complete", "this", "form", "screen", "page", "help", "me", "in",
    "my", "current", "entry", "record", "bharo", "bhar", "ko", "is", "continue", "master",
})


def carries_values(text: str, title: str) -> bool:
    """Whether a request holds anything beyond the request itself ("add new vendor" does not), so the model is
    only asked to extract values when there are some."""
    skip = _REQUEST_WORDS | {_singular(w) for w in _words(title)}
    return any(w not in skip and _singular(w) not in skip for w in _words(text))


def screen_fields(ui_context: Mapping[str, Any] | None) -> list[FormField]:
    """The fillable fields the inspector saw on the current screen, in screen order."""
    fields: list[FormField] = []
    seen: set[str] = set()
    for raw in (ui_context or {}).get("visibleFields") or []:
        label = str(raw.get("label") or "").strip()
        field_type = str(raw.get("fieldType") or "text").casefold()
        key = _norm_label(label)
        if not key or key in seen or field_type in _SKIPPED_TYPES or _NON_FORM_LABEL_RE.search(label):
            continue
        if "password" in label.casefold():
            continue  # staff type passwords themselves
        seen.add(key)
        fields.append(FormField(
            label=label,
            required=bool(raw.get("required")),
            field_type=field_type,
            options=tuple(str(o) for o in (raw.get("options") or []) if str(o).strip()),
            hint=str(raw.get("hint") or ""),
            filled=bool(raw.get("filled")),
        ))
    return fields


def detect_form_target(
    question: str,
    current_route: str | None,
    ui_context: Mapping[str, Any] | None,
    authorized_routes: Mapping[str, Any],
) -> FormTarget | None:
    """Which screen the user wants to fill, or None when the message is not a form request."""
    q = question.strip()
    if not q or _READ_RE.search(q):
        return None
    current = current_route if current_route and current_route in authorized_routes else None
    if _FILL_SCREEN_RE.search(q):
        if current and screen_fields(ui_context):
            return FormTarget(current, _page_title(authorized_routes[current]) or current)
        return None
    obj = _object_words(q)
    if not obj or set(obj) & _DEDICATED_OBJECTS:
        return None
    if set(obj) <= _GENERIC_OBJECTS:
        if current and screen_fields(ui_context):
            return FormTarget(current, _page_title(authorized_routes[current]) or current)
        return None
    matches: list[tuple[int, str, str]] = []
    # The object may run on into the value ("add new vendor SRP Group"): use the longest leading words that
    # name a screen.
    for size in range(len(obj), 0, -1):
        for route, page in authorized_routes.items():
            title = _page_title(page) or route.replace("-", " ")
            title_words = {_singular(w) for w in _words(title)} | {_singular(w) for w in _words(route)}
            if all(word in title_words for word in obj[:size]):
                matches.append((len(title), route, title))
        if matches:
            obj = obj[:size]
            break
    if not matches:
        # "add new manufacturer" while on a master screen whose form the inspector can see.
        screen_title = str((ui_context or {}).get("screenTitle") or "")
        tabs = " ".join(str(t) for t in (ui_context or {}).get("activeTabs") or [])
        seen_words = {_singular(w) for w in _words(f"{screen_title} {tabs}")}
        if current and screen_fields(ui_context) and all(word in seen_words for word in obj):
            return FormTarget(current, _page_title(authorized_routes[current]) or current)
        return None
    matches.sort()
    if current and any(route == current for _, route, _ in matches):
        return FormTarget(current, _page_title(authorized_routes[current]) or current)
    if len(matches) == 1:
        return FormTarget(matches[0][1], matches[0][2])
    # Several screens fit: open one only when its title is exactly what the user named ("lab stock" -> Lab Stock).
    # Never guess by title length: "item master" opened Lab Item Master instead of Store Item Master (QA 2026-12-09).
    wanted = set(obj) - _TITLE_FILLER
    exact = [(route, title) for _, route, title in matches
             if {_singular(w) for w in _words(title)} - _TITLE_FILLER == wanted]
    if len(exact) == 1:
        return FormTarget(exact[0][0], exact[0][1])
    return FormTarget("", "", tuple((route, title) for _, route, title in matches[:_MAX_SCREEN_CHOICES]))


def normalize_date(raw: str) -> str | None:
    s = raw.strip()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
        candidate = s
    else:
        m = re.fullmatch(r"(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})", s)
        if not m:
            return None
        candidate = f"{m.group(3)}-{int(m.group(2)):02d}-{int(m.group(1)):02d}"
    try:
        date.fromisoformat(candidate)
    except ValueError:
        return None
    return candidate


_GSTIN_LABEL = re.compile(r"\bgstin\b|\bgst\s*(?:no|number|in)\b", re.IGNORECASE)
_GSTIN = re.compile(r"\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]")
_PAN_LABEL = re.compile(r"\bpan\b(?:\s*(?:no|number|card))?", re.IGNORECASE)
_PAN = re.compile(r"[A-Z]{5}\d{4}[A-Z]")
_NUMBER = re.compile(r"-?\d+(?:\.\d+)?")


def _rule_error(text: str, rules: Sequence[str]) -> str | None:
    """The first HIS rule message (from the screen's own validation) that ``text`` breaks, else None.

    Understands the message shapes the HIS screens use: "must be a number", "must be a whole number",
    "must contain digits only", "must be at least N", "cannot exceed N characters" and "cannot exceed N".
    """
    for msg in rules:
        low = msg.casefold()
        if "whole number" in low and not re.fullmatch(r"\d+", text):
            return msg
        if "must be a number" in low and not _NUMBER.fullmatch(text):
            return msg
        if "digits only" in low and not text.isdigit():
            return msg
    number = float(text) if _NUMBER.fullmatch(text) else None
    for msg in rules:
        low = msg.casefold()
        if (m := re.search(r"at least (\d+(?:\.\d+)?)", low)) and number is not None and number < float(m.group(1)):
            return msg
        if m := re.search(r"cannot exceed (\d+)\s*(characters?)?", low):
            limit = int(m.group(1))
            if (m.group(2) and len(text) > limit) or (not m.group(2) and number is not None and number > limit):
                return msg
    return None


def validate_answer(fld: FormField, raw: str, rules: Sequence[str] = ()) -> tuple[str | None, str, list[str]]:
    """(value, error, choices). A value is None when the answer cannot go into this field.

    ``rules`` are the screen's own HIS validation messages for this field, from its screen guide.
    """
    # A spoken answer ends with the sentence's full stop ("880-880-5046.", voice test 2026-12-12): not part of it.
    text = raw.strip().strip('"').strip().rstrip(".!?").rstrip()
    if not text:
        return None, "Please type a value.", []
    if len(text) > 200:
        return None, "That is longer than an HIS field accepts (200 characters).", []
    label = fld.label.casefold()
    if re.search(r"\bname\b", label) and not re.search(r"[a-z]", text, re.IGNORECASE):
        # A phone number sent while the name was asked (live replay 2026-12-10) must not become the name.
        return None, f"{fld.label} should be a name, not a number. Please type the {fld.label}.", []
    if fld.options:
        match, candidates = match_option(text, list(enumerate(fld.options)))
        if match is not None:
            return match[1], "", []
        if candidates:
            return None, f"More than one {fld.label} matches \"{text}\". Choose one:", candidates[:_MAX_CHIPS]
        return None, f"\"{text}\" is not an option for {fld.label}.", list(fld.options[:_MAX_CHIPS])
    if fld.field_type == "email" or "email" in label:
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[a-z]{2,}", text, re.IGNORECASE):
            return None, "Please enter a valid email address, for example name@hospital.in.", []
    elif fld.field_type == "tel" or re.search(r"\b(?:mobile|phone|contact)\b", label):
        digits = re.sub(r"[\s-]", "", text)
        if not re.fullmatch(r"\d{10}", digits):
            return None, f"{fld.label} needs a 10-digit number.", []
        return digits, "", []
    elif "pincode" in label or "pin code" in label:
        if not re.fullmatch(r"\d{6}", text):
            return None, "Pincode needs 6 digits.", []
    elif fld.field_type == "date" or re.search(r"\bdate\b|\bdob\b", label):
        iso = normalize_date(text)
        if iso is None:
            return None, f"Please enter {fld.label} as DD-MM-YYYY.", []
        return iso, "", []
    elif fld.field_type == "number" and not _NUMBER.fullmatch(text):
        return None, f"{fld.label} must be a number.", []
    elif _GSTIN_LABEL.search(fld.label):
        gstin = re.sub(r"\s", "", text).upper()
        if not _GSTIN.fullmatch(gstin):
            return None, f"{fld.label} needs a 15-character GSTIN, for example 09AAACS1234A1Z5.", []
        return gstin, "", []
    elif re.search(r"\bhsn\b", label):
        if not re.fullmatch(r"\d{4}|\d{6}|\d{8}", text) or not text.strip("0"):
            return None, f"{fld.label} needs a 4, 6 or 8-digit HSN code, for example 3004.", []
    elif _PAN_LABEL.search(fld.label):
        pan = text.replace(" ", "").upper()
        if not _PAN.fullmatch(pan):
            return None, f"{fld.label} needs a 10-character PAN, for example ABCDE1234F.", []
        return pan, "", []
    if error := _rule_error(text, rules):
        return None, error.rstrip(".") + ".", []
    return text, "", []


def parse_labelled_values(text: str, fields: list[FormField]) -> dict[str, str]:
    """'Vendor Name: ABC Pharma, GST No: 09ABC' -> values keyed by the screen's own labels."""
    by_norm = {_norm_label(f.label): f.label for f in fields}
    out: dict[str, str] = {}
    for part in re.split(r"[,;\n]+", text):
        m = re.match(r"\s*([^:=]{2,60}?)\s*[:=]\s*(.+?)\s*$", part)
        if m and (label := by_norm.get(_norm_label(m.group(1)))):
            out[label] = m.group(2)
        elif (said := _SAID_VALUE_RE.match(part)) and (label := _label_named(said.group("label"), fields)):
            out[label] = said.group("value")
    return out


# "contact 9876500099 gstin 09AAA..." (owner 2026-12-11): field words typed inline, without colons. Each short word
# names the fields whose label holds one of the stems; it counts only when exactly one field on the screen fits.
_INLINE_ALIASES: dict[str, tuple[str, ...]] = {
    "contact": ("contact", "mobile", "phone"), "mobile": ("contact", "mobile", "phone"),
    "phone": ("contact", "mobile", "phone"), "cell": ("contact", "mobile", "phone"),
    "gst": ("gst",), "gstin": ("gst",), "dl": ("licen",), "drug": ("licen",), "licence": ("licen",),
    "license": ("licen",), "email": ("mail",), "e-mail": ("mail",), "mail": ("mail",), "name": ("name",),
    "pincode": ("pin",), "pin": ("pin",), "address": ("address",), "credit": ("credit",),
}
# Words between a field word and its value ("contact no 98...", "gstin: 09...", "name is ...").
_INLINE_FILLER = frozenset({"no", "no.", "num", "number", "is", "hai", ":", "-", "=", "id", "days", "code"})
_INLINE_TOKEN_RE = re.compile(r"[^\s,;]+")


def _inline_field(word: str, fields: Sequence[FormField]) -> str | None:
    stems = _INLINE_ALIASES.get(word.casefold().strip(":=.-"))
    if not stems:
        return None
    named = [f.label for f in fields if any(stem in _norm_label(f.label) for stem in stems)]
    return named[0] if len(named) == 1 else None


def parse_inline_values(text: str, fields: Sequence[FormField]) -> tuple[dict[str, str], int]:
    """Values after field words typed inline, and where the first field word starts (len(text) when none).

    "add new vendor Test Pharma contact 9876500099 gstin 09AAA..." -> Contact Number and GSTIN Number; the text before
    "contact" is the request (the name is read from it, see ``name_in_request``).
    """
    tokens = [(m.group(0), m.start()) for m in _INLINE_TOKEN_RE.finditer(text)]
    marks: list[tuple[int, int, str, int]] = []  # (first token, last token, label, char start)
    for i, (word, start) in enumerate(tokens):
        label = _inline_field(word, fields)
        if label is None:
            continue
        if marks and marks[-1][2] == label and marks[-1][1] == i - 1:
            marks[-1] = (marks[-1][0], i, label, marks[-1][3])  # "drug licence": one field word
        else:
            marks.append((i, i, label, start))
    out: dict[str, str] = {}
    first = len(text)
    for n, (_, last, label, start) in enumerate(marks):
        end = marks[n + 1][0] if n + 1 < len(marks) else len(tokens)
        j = last + 1
        while j < end and tokens[j][0].casefold() in _INLINE_FILLER:
            j += 1
        value = " ".join(word for word, _ in tokens[j:end]).strip(" .:-=")
        value = re.sub(r"\s+(?:and|aur)$", "", value, flags=re.IGNORECASE)
        if value and label not in out:
            out[label] = value
            first = min(first, start)
    return out, first


# "add drug licence is 40G", "set credit days to 30": a field named in words, then its value.
_SAID_VALUE_RE = re.compile(
    r"^\s*(?:please\s+)?(?:(?:add|set|enter|fill|put|update|change|make)\s+)?(?:the\s+|my\s+)?"
    r"(?P<label>[a-z][a-z .()/]{1,40}?)\s+(?:is|as|to|hai|=)\s+(?P<value>\S.*?)\s*$",
    re.IGNORECASE,
)


def _label_named(phrase: str, fields: Sequence[FormField]) -> str | None:
    """The one field whose label holds every word of ``phrase`` ("drug licence" -> "Drug Licence No.")."""
    words = [w[:_LABEL_STEM] for w in _words(phrase) if len(w) >= 3]
    if not words:
        return None
    named = [f.label for f in fields
             if all(w in {lw[:_LABEL_STEM] for lw in _words(f.label)} for w in words)]
    return named[0] if len(named) == 1 else None


# "contect:8808805048", "contact no - 8808805048": a short label typed before the value of the field being asked.
_LABEL_PREFIX_RE = re.compile(r"^\s*[a-z][a-z .]{0,24}?\s*(?:[:=]|\s-)\s*(?=\S)", re.IGNORECASE)
_MAX_PREFIX_WORDS = 3


def _without_label_prefix(text: str) -> str:
    m = _LABEL_PREFIX_RE.match(text)
    if not m or len(m.group(0).split()) > _MAX_PREFIX_WORDS + 1:
        return text
    return text[m.end():].strip()


def _named_field(text: str, fields: Sequence[FormField]) -> FormField | None:
    """The field whose whole label appears in ``text`` (longest label wins), else None."""
    norm = _norm_label(text)
    named = [f for f in fields if len(_norm_label(f.label)) >= 4 and _norm_label(f.label) in norm]
    return max(named, key=lambda f: len(_norm_label(f.label))) if named else None


_LABEL_STEM = 5  # "licence" and "license" share a stem


def asks_about_expected_field(question: str, active_state: Mapping[str, Any] | None) -> bool:
    """True for a question about the field the form waits for ("what do you mean by drug licence").

    Such a question stays in the form and gets the field's help at once instead of a slow model answer
    (owner's vendor chat, 2026-12-09: the question left the form and took 35 s).
    """
    if not active_state or active_state.get("workflow") != WORKFLOW:
        return False
    expected = str((active_state.get("collectedFields") or {}).get("__expectedField") or "")
    if not expected or not ASKS_ABOUT_FIELD_RE.search(question):
        return False
    stems = {w[:_LABEL_STEM] for w in _words(expected) if len(w) >= 4}
    return any(w[:_LABEL_STEM] in stems for w in _words(question) if len(w) >= 4)


ASKS_REQUIRED_FIELDS_RE = re.compile(
    r"\b(?:mandatory|required|compulsory|zaroori|zaruri|jaruri)\b.*\b(?:fields?|details?|cheez\w*)\b|"
    r"\b(?:fields?|details?)\b.*\b(?:mandatory|required|compulsory|zaroori|zaruri|jaruri)\b",
    re.IGNORECASE,
)
_REQUIRED_RULE = re.compile(r"^(?P<what>.+?)\s+(?:is|are)\s+required\b", re.IGNORECASE)


def required_fields_answer(target: FormTarget, ui_context: Mapping[str, Any] | None,
                           guide: Mapping[str, Any] | None, language: str) -> str:
    """The required fields of the form being filled: from the open screen, else its HIS validation rules.

    Never a guess: with neither source the user is told they are read when the screen opens (QA 2026-12-09).
    """
    hi = language == "hinglish"
    title = target.title or target.route
    on_screen = [f.label for f in screen_fields(ui_context) if f.required]
    if on_screen:
        head = f"**{title}** par yeh fields zaroori hain:" if hi else f"Required fields on **{title}**:"
        return head + "\n" + "\n".join(f"- {label}" for label in on_screen)
    from_rules: list[str] = []
    for rule in (guide or {}).get("rules") or []:
        for message in rule.get("messages") or [] if isinstance(rule, Mapping) else []:
            match = _REQUIRED_RULE.match(str(message))
            if match and match.group("what") not in from_rules:
                from_rules.append(match.group("what"))
    if from_rules:
        head = (f"**{title}** ke HIS validation rules ke hisaab se yeh zaroori hain:" if hi
                else f"From the HIS validation rules of **{title}**, these are required:")
        tail = ("Screen khulne par main inhe screen se confirm karke ek-ek karke poochunga." if hi
                else "Once the screen opens I'll confirm them on it and ask for each one.")
        return head + "\n" + "\n".join(f"- {what}" for what in from_rules) + "\n\n" + tail
    return (f"**{title}** ke zaroori fields mujhe screen khulne par dikhenge. `continue` likhein ya screen kholein, "
            "main unhe padhkar ek-ek karke poochunga." if hi else
            f"I can read the required fields of **{title}** when the screen opens. Open it or say `continue`, "
            "and I'll list them and ask for each one.")


def rules_for_fields(guide_rules: Sequence[Mapping[str, Any]] | None,
                     fields: Sequence[FormField]) -> dict[str, list[str]]:
    """Map a screen guide's validation rules (keyed by form-state names such as "Packing") to the screen's labels.

    A rule goes to the one label holding all its words with the fewest extra words. A tie (e.g. "Name" against
    "Item / Medicine Name" and "Salt / Generic Name") is left out rather than guessed.
    """
    out: dict[str, list[str]] = {}
    for rule in guide_rules or []:
        name = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", str(rule.get("field") or ""))
        words = {_singular(w) for w in _words(name)}
        messages = [str(m) for m in rule.get("messages") or [] if str(m).strip()]
        if not words or not messages:
            continue
        label_words = {f.label: {_singular(w) for w in _words(f.label)} for f in fields}
        fits = sorted((len(lw - words), label) for label, lw in label_words.items() if words <= lw)
        if fits and (len(fits) == 1 or fits[0][0] < fits[1][0]):
            out.setdefault(fits[0][1], []).extend(messages)
    return out


def _filled_lines(collected: Mapping[str, Any]) -> str:
    unconfirmed = set(collected.get("__unconfirmed") or [])
    return "\n".join(f"- **{k}:** {v}" for k, v in collected.items()
                     if not k.startswith("__") and v != "__skipped__" and k not in unconfirmed)


def _checking_lines(collected: Mapping[str, Any], hi: bool) -> str:
    """Values sent to searchable dropdowns that the screen has not shown as selected yet."""
    pending = [k for k in collected.get("__unconfirmed") or [] if k in collected]
    if not pending:
        return ""
    head = ("Dropdown mein bheja, screen par check kar rahi hoon (option na mila to khali rahega):\n" if hi else
            "Sent to the dropdown, checking on screen (it stays empty if it is not one of the options):\n")
    return head + "\n".join(f"- **{k}:** {collected[k]}" for k in pending)


def _save_button(ui_context: Mapping[str, Any] | None) -> str:
    for label in (ui_context or {}).get("visibleButtons") or []:
        if _SAVE_BUTTON_RE.search(str(label)):
            return str(label)
    return "Save"


_ADD_REQUEST_RE = re.compile(r"^\s*(?:please\s+)?(?:add|create|new|register|make|naya|nayi)\b", re.IGNORECASE)
_NEW_BUTTON_RE = re.compile(r"^\+?\s*(?:new|add)\b", re.IGNORECASE)


def _new_record_button(ui_context: Mapping[str, Any] | None) -> str | None:
    """The screen's own "New Vendor" / "Add New User" button, which clears the form for a new record."""
    for label in (ui_context or {}).get("visibleButtons") or []:
        text = str(label).strip()
        if _NEW_BUTTON_RE.match(text) and len(text) <= 40:
            return text
    return None


def _next_field(fields: list[FormField], collected: Mapping[str, Any]) -> FormField | None:
    pending = [f for f in fields if f.label not in collected and not f.filled]
    return next((f for f in pending if f.required), pending[0] if pending else None)


def _missing_required(fields: list[FormField], collected: Mapping[str, Any]) -> list[str]:
    return [f.label for f in fields if f.required and not f.filled
            and (f.label not in collected or collected[f.label] == "__skipped__")]


def _task_state(route: str, collected: Mapping[str, Any], missing: list[str], stage: str,
                awaiting: bool = False) -> dict[str, Any]:
    return {
        "workflow": WORKFLOW,
        "targetRoute": route,
        "collectedFields": {k: v for k, v in collected.items() if not k.startswith("__") and v != "__skipped__"},
        "missingRequiredFields": missing,
        "readyToSubmit": not missing and stage == "ready_on_screen",
        "stage": stage,
        "awaitingScreen": awaiting,
    }


def advance(
    *,
    question: str,
    language: str,
    target: FormTarget,
    current_route: str | None,
    ui_context: Mapping[str, Any] | None,
    active: Mapping[str, Any] | None,
    extracted: Mapping[str, Any] | None = None,
    field_rules: Mapping[str, Sequence[str]] | None = None,
) -> GuidedTurn:
    """Run one turn of guided filling. ``active`` is the saved collected-fields dict when the flow is under way.

    ``field_rules`` maps screen labels to the screen's own HIS validation messages (see ``rules_for_fields``).
    """
    rules = field_rules or {}
    hi = language == "hinglish"
    if target.candidates:
        names = [title for _, title in target.candidates]
        return GuidedTurn(
            answer=("Kaunsi screen bharni hai?" if hi else "Which screen should I fill?") + "\n"
            + "\n".join(f"- {n}" for n in names),
            # "Add new <title>" names exactly one screen, so a click opens it.
            follow_ups=[f"Add new {n}" for n in names],
            state=None,
        )
    collected: dict[str, Any] = dict(active or {})
    route, title = target.route, target.title or target.route
    collected["__title"] = title
    expected = str(collected.pop("__expectedField", "") or "")
    fields = screen_fields(ui_context) if current_route == route else []

    if not fields:
        # The screen is still opening (or shows no form): open it and continue once its fields are visible.
        collected.setdefault("__initialText", question)
        if active is not None and current_route == route:
            return GuidedTurn(
                answer=(f"**{title}** par mujhe bharne layak koi field nahi dikha. Form kholne ke liye screen par "
                        "**Add/New** button dabayein, phir *Continue* likhein." if hi else
                        f"I can't see any fields to fill on **{title}**. If the form opens from an **Add / New** "
                        "button, open it and then send *Continue*."),
                follow_ups=["Continue", "Cancel workflow"],
                task_state=_task_state(route, collected, [], "awaiting_form", awaiting=False),
                state=collected, stage="awaiting_form",
            )
        return GuidedTurn(
            answer=(f"**{title}** khol rahi hoon. Screen ke fields dekh kar ek-ek karke poochhungi." if hi else
                    f"Opening **{title}**. I'll read its fields and ask you for them one by one."),
            ui_actions=[{"type": "navigate", "route": route, "title": title}],
            follow_ups=["Cancel workflow"],
            task_state=_task_state(route, collected, [], "opening_screen", awaiting=True),
            state=collected, stage="opening_screen",
        )

    by_label = {f.label: f for f in fields}
    newly: dict[str, str] = {}
    notes: list[str] = []
    # Values typed into a searchable dropdown (no options readable) count as filled only once the screen shows them.
    unconfirmed = [k for k in collected.pop("__unconfirmed", None) or [] if k in by_label and not by_label[k].filled]
    # The screen is the truth: a value filled on an earlier turn that the screen now shows empty did not stick
    # (no exact dropdown match, a cascade reset it, or the user cleared it), so ask for it again.
    sent_to_dropdown = set(unconfirmed) | set(collected.get("__unconfirmed") or [])
    for label in [k for k, v in collected.items() if k in by_label and v != "__skipped__"]:
        if not by_label[label].filled:
            collected.pop(label)
            if label in sent_to_dropdown and expected != label:
                # The dropdown refused the value and the chat showed its options at once, so the user's next
                # answer is for this dropdown, not for the field asked after it (live test 2026-12-09).
                expected = label
            pick = by_label[label].field_type == "dropdown"
            if hi:
                notes.append(f"**{label}** screen par khali hai — "
                             + ("dropdown se chunein ya sahi option likhein." if pick else "dobara batayein."))
            else:
                notes.append(f"**{label}** is not set on the screen — "
                             + ("pick it in the dropdown or type the exact option." if pick else "please share it again."))
    retry_choices: list[str] = []
    text = question.strip()
    initial = str(collected.pop("__initialText", "") or "")
    # A new record starts from a clean form: the screen may still hold a record opened for editing (live test
    # 2026-12-11, vendor rrb in edit mode), which Update would overwrite. Its own "New ..." button only clears it,
    # so the snapshot's "filled" flags (the old record) no longer apply.
    new_button = (_new_record_button(ui_context)
                  if (active is None or initial) and _ADD_REQUEST_RE.match(initial or text) else None)
    if new_button:
        # Text boxes are emptied; dropdowns go back to their defaults (Status: Active), so they stay filled.
        fields = [f if f.field_type == "dropdown" else replace(f, filled=False) for f in fields]
        by_label = {f.label: f for f in fields}
    finish = bool(DONE_RE.match(text))
    help_requested = bool(HELP_RE.match(text))
    if not help_requested and expected in by_label and not initial and ASKS_ABOUT_FIELD_RE.search(text):
        exp = by_label[expected]
        # Still an answer when it is one of the field's own options ("Which" could be a real option).
        help_requested = not (exp.options and match_option(text, list(enumerate(exp.options)))[0] is not None)
    unconfirmed = [k for k in unconfirmed if k in collected]

    def accept(label: str, raw: Any) -> None:
        fld = by_label.get(label)
        if fld is None:
            return
        value, error, choices = validate_answer(fld, str(raw), rules.get(label, ()))
        if value is not None:
            collected[label] = value
            newly[label] = value
            if fld.field_type == "dropdown" and not fld.options and label not in unconfirmed:
                unconfirmed.append(label)
        elif error:
            notes.append(error)
            retry_choices.extend(c for c in choices if c not in retry_choices)

    inline, first_mention = parse_inline_values(initial or text, fields) if (initial or active is None) else ({}, 0)
    for source in (extracted or {}, parse_labelled_values(initial or text, fields), inline):
        for label, raw in source.items():
            if label in by_label and label not in newly:
                accept(label, raw)
    # "add new vendor guru medico": the words after the screen are the name, for the screen's one name field.
    # The name stops at the first field word ("... Test Pharma contact 98..." -> "Test Pharma").
    request = (initial or (text if active is None else ""))[:first_mention] if inline else (
        initial or (text if active is None else ""))
    name_fields = [f.label for f in fields
                   if f.required and not f.filled and re.search(r"\bname\b", f.label, re.IGNORECASE)]
    if (request and len(name_fields) == 1 and name_fields[0] not in newly and name_fields[0] not in collected
            and (typed := name_in_request(request, title))):
        accept(name_fields[0], typed)

    if expected in by_label and not finish and not help_requested and not CONTINUE_RE.match(text) and not newly:
        if SKIP_RE.match(text):
            if by_label[expected].required:
                notes.append(f"{expected} is required, so it can't be skipped."
                             if not hi else f"{expected} zaroori hai, skip nahi ho sakta.")
            else:
                collected[expected] = "__skipped__"
        elif not initial:
            accept(expected, _without_label_prefix(text))

    if unconfirmed:
        collected["__unconfirmed"] = unconfirmed
    missing = _missing_required(fields, collected)
    fill = [{"type": "fill_fields", "fields": newly}] if newly else []
    if fill and new_button:
        fill = [{"type": "click_button", "label": new_button}, *fill]
    nav = [{"type": "navigate", "route": route, "title": title}] if current_route != route else []

    if finish and missing:
        notes.append(("Save se pehle ye zaroori fields baaki hain: " if hi else
                      "These required fields are still empty: ") + ", ".join(missing))
        finish = False
    nxt = None if finish else _next_field(fields, collected)

    if nxt is None:
        button = _save_button(ui_context)
        lines = "\n\n".join(x for x in (_filled_lines(collected), _checking_lines(collected, hi)) if x)
        answer = (
            f"### {title} — screen par bhar diya\n{lines}\n\nScreen par values check karein aur **{button}** "
            "dabakar save karein. HIS khud validate karke save karega."
            if hi else
            f"### {title} — filled on screen\n{lines}\n\nCheck the values on the screen, then click **{button}** to "
            "save. HIS validates and saves the record; I don't save it for you."
        )
        return GuidedTurn(
            answer=answer, ui_actions=nav + fill, follow_ups=[],
            task_state=_task_state(route, collected, [], "ready_on_screen"), state=None, stage="ready_on_screen",
        )

    collected["__expectedField"] = nxt.label
    required_total = sum(1 for f in fields if f.required and not (f.filled and f.label not in collected))
    if nxt.required:
        done_count = required_total - len(missing)
        heading = f"Required field {done_count + 1} of {max(required_total, 1)}"
    else:
        heading = "Optional details" if not hi else "Optional details (Skip ya Save kar sakte hain)"
    if help_requested and expected in by_label:
        nxt = by_label[expected]
        collected["__expectedField"] = nxt.label
        # Explain the field the question names ("Packing/Conversion Factor, what is this?"), else the one asked.
        about = _named_field(text, fields) or nxt
        info = [f"**{about.label}** · {'required' if about.required else 'optional'} · {about.field_type}"]
        if explained := meaning(about.label, language):
            info.append(explained)
        if about.hint:
            info.append(f"Hint on screen: {about.hint}")
        if rules.get(about.label):
            info.append(("HIS ke rules: " if hi else "HIS rules: ") + "; ".join(dict.fromkeys(rules[about.label])))
        if about.options:
            info.append("Options: " + ", ".join(about.options[:10]))
        elif about.field_type == "dropdown":
            info.append(
                f"Is dropdown ke options type karne par load hote hain. Screen par **{about.label}** kholein aur "
                "kuch letters likhein (type a few letters), ya exact naam batayein." if hi else
                f"This dropdown loads its options as you type, so I can't list them. Open **{about.label}** on the "
                "screen and type a few letters to see them, or tell me the exact name.")
        notes.insert(0, "\n".join(info))
    filled = _filled_lines(collected)
    options = list(nxt.options[:_MAX_CHIPS])
    ask = (f"**{nxt.label}** batayein" if hi else f"Please share the **{nxt.label}**")
    ask += (" (zaroori)." if hi else " (required).") if nxt.required else (" (optional — Skip kar sakte hain)." if hi
                                                                         else " (optional — you can Skip it).")
    if nxt.field_type == "dropdown" and not options:
        ask += " Type the option as it appears in the dropdown." if not hi else " Dropdown wala option likhein."
    answer = "\n\n".join(x for x in (
        f"### {title} — {heading}",
        "\n".join(notes),
        (("Screen par bhara gaya:\n" if hi else "Filled on screen:\n") + filled) if filled else "",
        _checking_lines(collected, hi),
        ask,
    ) if x)
    chips = (retry_choices if retry_choices and expected == nxt.label else options)[:_MAX_CHIPS]
    if not nxt.required:
        chips.append("Skip")
    if not missing:
        chips.append("Done — ready to save")
    chips.extend(["Explain this field", "Cancel workflow"])
    return GuidedTurn(
        answer=answer, ui_actions=nav + fill, follow_ups=chips,
        task_state=_task_state(route, collected, missing, "collecting"), state=collected, missing=missing,
    )
