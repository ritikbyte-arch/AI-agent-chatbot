"""Messages answered in code before any model: small talk, misheard voice, and unclear requests.

Owner's chats of 2026-12-11 (local model and Groq): "Thank you." got a "Write Off Generation" SOP from the knowledge
search, "OPD, OPD, OPD ..." (the microphone repeating one word) got a dashboard summary, and "The open order, the
vendor." got a made-up "Nothing has been saved". A short, honest reply is right for these, and it takes no time.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Mapping
from typing import Any

# ---------------- Cleaning what speech recognition wrote ----------------

_GREETING = re.compile(
    r"^\s*(?:hello|hi|hey|hii+|namaste|namaskar|good\s+(?:morning|afternoon|evening))(?:\s+(?:there|ji|sir|madam|"
    r"his\s*ai))?\s*[,.!]+\s*|^\s*(?:hello|hey|namaste)\s+(?=\S)", re.IGNORECASE)
# "RRVVendor" (two words heard as one), "vendor IT 15" / "I.D. 15" / "ich15" (ID misheard).
_GLUED_VENDOR = re.compile(r"\b([a-z]{2,})(vendor)\b", re.IGNORECASE)
_MISHEARD_ID = re.compile(r"\b(?:it|i\.\s?d\.?|idee|ich|aidi)\s*(?=\d{1,9}\b)", re.IGNORECASE)
_ID_CONTEXT = re.compile(r"\b(?:vendor|supplier|patient|user|uhid|bill|order)\b", re.IGNORECASE)


def clean_question(text: str) -> str:
    """The request without a leading greeting and with common speech slips fixed; otherwise unchanged."""
    out = text.strip()
    rest = _GREETING.sub("", out, count=1)
    if rest != out and len(rest.split()) >= 2:
        out = rest
    out = _GLUED_VENDOR.sub(lambda m: f"{m.group(1)} {m.group(2).lower()}", out)
    if _ID_CONTEXT.search(out):
        out = _MISHEARD_ID.sub("ID ", out)
    return out


# ---------------- Small talk ----------------

_THANKS = {"thanks", "thank", "thankyou", "thx", "ty", "shukriya", "dhanyavad", "dhanyavaad", "dhanyawad"}
_HELLO = {"hello", "hi", "hii", "hey", "namaste", "namaskar", "morning", "afternoon", "evening"}
_BYE = {"bye", "goodbye", "tata", "alvida"}
_OK = {"ok", "okay", "okk", "fine", "great", "nice", "cool", "perfect", "done", "theek", "thik", "accha", "achha"}
_FILLER = {"you", "very", "so", "much", "a", "lot", "sir", "madam", "ji", "dear", "good", "got", "it", "see",
           "later", "hai", "he", "bahut", "his", "ai", "there", "all", "and", "for", "the", "help"}
_SMALL_TALK_MAX_WORDS = 6


def small_talk_reply(text: str, *, hinglish: bool) -> tuple[str, list[str]] | None:
    """A short reply when the whole message is thanks, a greeting, okay or goodbye; otherwise None."""
    words = re.findall(r"[a-z']+", text.casefold())
    if not words or len(words) > _SMALL_TALK_MAX_WORDS or re.search(r"\d", text):
        return None
    vocabulary = _THANKS | _HELLO | _BYE | _OK | _FILLER
    if any(w not in vocabulary for w in words):
        return None
    kinds = set(words)
    if kinds & _THANKS:
        return (("Aapka swagat hai! HIS mein aur kya madad karun?" if hinglish else
                 "You're welcome! Anything else I can help with in HIS?"), [])
    if kinds & _BYE:
        return (("Theek hai! Jab bhi zarurat ho, main yahin hoon." if hinglish else
                 "Bye! I'm here whenever you need help."), [])
    if kinds & _HELLO:
        return (("Namaste! Batayein, HIS mein kya madad karun?" if hinglish else
                 "Hello! How can I help you in HIS today?"),
                ["What can you help me with?", "Which screens can I open?"])
    if kinds & _OK:
        return (("Theek hai. Aage kya karna hai, batayein." if hinglish else
                 "Alright. Tell me what you'd like to do next."), [])
    return None


# ---------------- Microphone noise ----------------

_NOISE_MIN_WORDS = 6
_NOISE_SHARE = 0.6


def is_repeated_noise(text: str) -> bool:
    """One word over and over ("OPD, OPD, OPD ..."): speech recognition repeating noise, not a request."""
    words = re.findall(r"\w+", text.casefold())
    if len(words) < _NOISE_MIN_WORDS:
        return False
    _word, count = Counter(words).most_common(1)[0]
    return count / len(words) >= _NOISE_SHARE and len(set(words)) <= 3


def noise_reply(text: str, *, hinglish: bool) -> str:
    word = Counter(re.findall(r"\w+", text)).most_common(1)[0][0]
    return (f"Mujhe \"{word}\" baar-baar sunai diya. Shayad mic ne shor pakda. Kya aap dobara bol sakte hain?"
            if hinglish else
            f"I heard \"{word}\" repeated many times, which usually means the microphone picked up noise. "
            "Could you say it again?")


# ---------------- Unclear requests ----------------

# Words that say what the user wants done. "open" is not one here: a real "open X" was already taken by navigation.
_INTENT = {
    "show", "list", "give", "get", "add", "create", "new", "change", "update", "edit", "delete", "remove",
    "deactivate", "activate", "detail", "details", "how", "what", "why", "when", "where", "which", "who", "kaise",
    "kya", "kyu", "batao", "dikhao", "kholo", "karo", "search", "find", "check", "calculate", "help", "train",
    "training", "explain", "tell", "need", "want", "make", "register", "book", "cancel", "approve", "print", "report",
    "status", "count", "total", "chahiye", "can", "does", "do", "is", "are", "meaning", "mean", "fill", "set",
    "walk", "guide", "teach", "learn", "steps", "process", "procedure", "start", "go", "take", "use", "work",
    "about", "info", "information", "overview", "summary", "demo", "tutorial", "please", "pls",
}
_UNCLEAR_MAX_WORDS = 7
_SCREEN_STOP = {"master", "list", "new", "and", "of", "the", "for", "report", "entry", "screen"}
_EXTRA_CHOICES = {
    "vendor-master": ["Show all vendors", "Add a new vendor"],
    "purchase-order": ["Create a purchase order"],
}
_MAX_CHOICES = 4


def unclear_reply(text: str, authorized_routes: Mapping[str, Any], *, hinglish: bool
                  ) -> tuple[str, list[str], list[str]] | None:
    """A question back, with choices, for a short message that names a screen but no task; otherwise None.

    "Vendor may be around here." names Vendor Master and asks nothing: guessing a task made the model invent one.
    """
    words = re.findall(r"[a-z']+", text.casefold())
    if not words or len(words) > _UNCLEAR_MAX_WORDS or re.search(r"\d", text) or set(words) & _INTENT:
        return None
    matched: list[str] = []
    said = set(words) | {w.rstrip("s") for w in words}
    for route, page in authorized_routes.items():
        title = str(getattr(page, "title", "") or route)
        names = {w for w in re.findall(r"[a-z]+", f"{route.replace('-', ' ')} {title}".casefold())
                 if len(w) >= 3 and w not in _SCREEN_STOP}
        names |= {n[:-1] for n in names if n.endswith("s")}
        if len(names & said) >= 2:
            return None  # a whole screen name ("Patient Registration") is a clear request for the agent
        if names & said:
            matched.append(route)
    if not matched:
        return None
    titles = {r: str(getattr(authorized_routes[r], "title", "") or r) for r in matched}
    choices: list[str] = []
    for route in matched:
        choices += [f"Open {titles[route]}", *_EXTRA_CHOICES.get(route, [])]
    choices = list(dict.fromkeys(choices))[:_MAX_CHOICES]
    answer = ("Mujhe yeh poori tarah samajh nahi aaya. Kya aap inmein se kuch karna chahenge? Ya thoda aur batayein."
              if hinglish else
              "I didn't quite catch that. Did you mean one of these? Or tell me a little more.")
    return answer, choices, matched
