"""Context memory for the HIS agent.

Two kinds, both given to the model only inside <untrusted_context>, never as rules:
- Remembered notes: facts and preferences the user explicitly asks the agent to keep ("remember that I manage the
  main store"). Stored per user, branch and role (the scope key), contact details and IDs masked, capped in number.
- Earlier topics: the user's own earlier questions in this conversation that no longer fit in the model's history
  window, so a long chat keeps its thread without sending every old answer again.
Patient details are not meant to be remembered; masking catches phone numbers, emails and long IDs.
"""

from __future__ import annotations

import re
from typing import Any, Literal

MAX_MEMORIES = 30
MAX_MEMORY_CHARS = 200
MemoryCommand = tuple[Literal["remember", "recall", "forget"], str]

_REMEMBER = re.compile(
    r"^(?:please\s+)?(?:remember|note|keep in mind|yaad\s+rakh(?:o|na|iye|en))\s*(?:that\b|ki\b|:)?\s*(.{3,})$",
    re.IGNORECASE,
)
_REMEMBER_SUFFIX = re.compile(r"^(.{3,}?)[\s,]+yaad\s+rakh(?:o|na|iye|en)[.!]?$", re.IGNORECASE)
_RECALL = re.compile(
    r"\bwhat do you (?:remember|know about me)\b|\bwhat have you (?:remembered|saved)\b|\bshow (?:my )?memory\b"
    r"|\bmy saved (?:notes|preferences)\b|\bkya yaad hai\b|\bmere baare mein kya\b",
    re.IGNORECASE,
)
_FORGET = re.compile(r"^(?:please\s+)?(?:forget|bhool\s+jao|bhul\s+jao)\b\s*(?:about\s+|that\s+|ki\s+)?(.*?)[.!]?$",
                     re.IGNORECASE)
_EVERYTHING = re.compile(r"^(?:everything|all|it all|sab|sab kuch|all of it)$", re.IGNORECASE)
# "note the GRN number" is a task, not a request to remember; a memory note needs a statement.
_TASK_OBJECT = re.compile(r"^(?:the|this|that|down)\s+\w+(?:\s+\w+)?\s*$", re.IGNORECASE)


def parse_memory_command(question: str) -> MemoryCommand | None:
    text = question.strip()
    if _RECALL.search(text):
        return ("recall", "")
    forget = _FORGET.match(text)
    if forget:
        target = forget.group(1).strip()
        return ("forget", "" if not target or _EVERYTHING.match(target) else target)
    match = _REMEMBER.match(text) or _REMEMBER_SUFFIX.match(text)
    if match:
        note = match.group(1).strip().rstrip(".!")
        if text.endswith("?") or _TASK_OBJECT.match(note) or len(note.split()) < 2:
            return None
        return ("remember", note[:MAX_MEMORY_CHARS])
    return None


def earlier_topics(history: list[dict[str, Any]], *, keep_last: int, limit: int = 8) -> list[str]:
    """The user's questions older than the last `keep_last` turns (the model sees those in full)."""
    older = history[:-keep_last] if len(history) > keep_last else []
    topics = [str(t.get("content") or "").strip()[:120] for t in older if t.get("role") == "user"]
    return [t for t in topics if t][-limit:]


def memory_answer(command: MemoryCommand, memories: list[dict[str, Any]], *, changed: int, hinglish: bool) -> str:
    kind, text = command
    if kind == "remember":
        saved = memories[0]["text"] if memories else text
        return (f"Theek hai, yaad rakhungi: _{saved}_. Mobile number, email aur ID jaise details main mask kar deti "
                "hoon; patient ki jaankari yahan save na karein." if hinglish else
                f"Noted. I'll remember: _{saved}_. Contact details and IDs are masked; please don't ask me to "
                "remember patient information.")
    if kind == "forget":
        if not changed:
            return "Mujhe aisa kuch yaad nahi tha." if hinglish else "I had nothing saved that matches."
        return (f"{changed} note bhool gaya." if hinglish else
                f"Done. I forgot {changed} saved note{'' if changed == 1 else 's'}.")
    if not memories:
        return ("Abhi mere paas aapke liye kuch save nahi hai. \"Remember that …\" likhkar kuch bhi yaad rakhwa sakte "
                "hain." if hinglish else
                "I haven't saved anything for you yet. Say \"Remember that …\" and I'll keep it for this role "
                "and branch.")
    lines = "\n".join(f"- {m['text']}" for m in memories[:MAX_MEMORIES])
    return (f"Aapke liye ye yaad hai (sirf is role aur branch ke liye):\n{lines}" if hinglish else
            f"Here's what I remember for you (this role and branch only):\n{lines}")


# ---------------- What this chat is working on ----------------
# Owner 2026-12-11: with only the last few messages, the model made up what it was doing ("the vendor form is open and
# everything is filled except PinCode"). A short note of the record in focus, the question it is waiting on and the
# screen steps it last sent keeps it on the real task. Built from this chat's own stored replies only.

_RECORD = re.compile(r"\*\*([^*\n]{1,60})\*\*\s*\(ID (\d{1,9})\)")
_TASK_LOOKBACK = 4
_QUESTION_CHARS = 140


def screen_steps(actions: list[dict[str, Any]]) -> list[str]:
    """The screen actions of a reply as short labels (no typed values), for the chat's history."""
    labels = {
        "navigate": lambda a: f"Open {a.get('title') or a.get('route')}",
        "click_button": lambda a: f"Click {a.get('label')}",
        "search_list": lambda a: f"Search {a.get('query')}",
        "click_row_action": lambda a: f"{a.get('label')} {a.get('match')}",
        "fill_fields": lambda a: "Fill " + ", ".join(map(str, (a.get("fields") or {}).keys())),
        "fill_row": lambda a: f"Add row {a.get('item')}",
    }
    return [labels[a["type"]](a) for a in actions if isinstance(a, dict) and a.get("type") in labels][:10]


def current_task(history: list[dict[str, Any]]) -> dict[str, Any]:
    """The record in focus, the question the assistant is waiting on and its last screen steps; empty if none."""
    replies = [m for m in history if m.get("role") == "assistant"][-_TASK_LOOKBACK:]
    task: dict[str, Any] = {}
    for message in reversed(replies):
        records = set(_RECORD.findall(str(message.get("content") or "")))
        if len(records) == 1:
            name, rid = records.pop()
            task["record"] = f"{name} (ID {rid})"
            break
    if replies:
        last = str(replies[-1].get("content") or "").strip()
        sentences = re.split(r"(?<=[.!?])\s+", last)
        if sentences and sentences[-1].endswith("?"):
            task["waiting_for"] = sentences[-1].replace("**", "")[:_QUESTION_CHARS]
        steps = (replies[-1].get("metadata") or {}).get("screen")
        if steps:
            task["last_screen_steps"] = list(steps)
    return task
