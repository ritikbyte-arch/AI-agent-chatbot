"""Review the open HIS form like a support engineer: errors on screen, empty required fields, rules, next step.

Works only from the screen inspector's structure (labels, required/filled flags, on-screen error messages), never the
values the user typed, plus the rules extracted from the screen's yup schema. It needs no model, so it is fast and
the same on every provider. It never saves: the user clicks the screen's own button, so HIS validation and backend
RBAC still decide what is stored.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

from . import training

_REVIEW = re.compile(
    r"\b(?:review|check|verify|validate)\b.{0,30}\b(?:form|screen|entries|entry|fields|inputs)\b"
    r"|\bwhy\b.{0,12}\b(?:can'?t|cannot|can not|won'?t|doesn'?t|isn'?t|not)\b.{0,20}\bsav(?:e|ed|ing)\b"
    r"|\bsave\s+(?:nahi|nhi|na)\b"
    # "what is remaining on my screen", "which fields are left" (owner's vendor chat 2026-12-10). Not "pending":
    # "what is pending in approvals" asks for data.
    r"|\bwhat(?:'s| is)?\s+(?:missing|wrong|remaining|left)\b"
    r"|\bwhich\s+(?:fields?|details?)\s+(?:are\s+|is\s+)?(?:left|remaining|missing|empty)\b"
    r"|\b(?:remaining|missing|empty)\s+(?:fields?|details?)\s+(?:on|in)\s+(?:my|the|this)\s+(?:screen|form)\b"
    r"|\bkya\s+(?:galat|missing|baaki|baki|chhut)\b|\bgalti\b",
    re.IGNORECASE,
)
_SAVE_BUTTON = re.compile(r"\b(?:save|create|submit|update|post|confirm)\b", re.IGNORECASE)
_REQUIRED_RULE = re.compile(r"\b(?:is|are)\s+(?:required|mandatory)\b|\bplease (?:select|enter)\b", re.IGNORECASE)
_MAX_LIST = 8


def asks_screen_review(question: str) -> bool:
    return bool(_REVIEW.search(question))


def _plural(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def _rule_for(message: str, rules: list[Mapping[str, Any]]) -> str | None:
    wanted = message.strip().casefold()
    for rule in rules:
        if any(str(m).strip().casefold() == wanted for m in rule.get("messages") or []):
            return str(rule.get("field") or "") or None
    return None


def _next_step(route: str, authorized: Mapping[str, Any], guides: Mapping[str, Mapping[str, Any]],
               hinglish: bool) -> tuple[str, list[str]]:
    course = training.course_for(route, authorized, guides) or {}
    for position in course.get("processes", []):
        nxt = position.get("next")
        if not nxt:
            continue
        where = f"step {position['position'] + 1} of {position['total']}"
        if hinglish:
            line = f"**Aage:** save ke baad agla step **{nxt['title']}** hai ({where}, {position['pipelineTitle']})."
        else:
            line = f"**Next:** after saving, the next step is **{nxt['title']}** ({where} in {position['pipelineTitle']})."
        if not nxt["available"]:
            line += " _(handled by another role)_" if not hinglish else " _(dusra role karta hai)_"
            return line, []
        return line, [f"Give me {nxt['title']} training"]
    return "", []


def review_screen(
    route: str | None,
    ui_context: Mapping[str, Any] | None,
    authorized: Mapping[str, Any],
    guides: Mapping[str, Mapping[str, Any]],
    *,
    hinglish: bool = False,
) -> tuple[str, list[str]]:
    """Markdown review of the open form and follow-up questions."""
    fields = [f for f in (ui_context or {}).get("visibleFields") or [] if isinstance(f, Mapping)]
    if not route or route not in authorized or not fields:
        if hinglish:
            text = ("Review ke liye pehle woh form kholiye jise check karna hai. Main sirf dekhta hoon kaun se "
                    "fields bhare hain, values kabhi nahi padhta.")
        else:
            text = ("Please open the form you want me to review first. I check only which fields are filled and the "
                    "messages on screen, never the values you typed.")
        return text, ["Which screens can I open?"]

    guide = guides.get(route) or {}
    rules = [r for r in guide.get("rules") or [] if isinstance(r, Mapping)]
    title = str(guide.get("title") or (ui_context or {}).get("screenTitle") or route)
    errors = [str(e) for e in (ui_context or {}).get("validationErrors") or [] if str(e).strip()]
    required = [f for f in fields if f.get("required")]
    empty = [str(f.get("label")) for f in required if not f.get("filled")]
    buttons = [str(b) for b in (ui_context or {}).get("visibleButtons") or []]
    save = next((b for b in buttons if _SAVE_BUTTON.search(b)), "Save")

    lines = [f"### Review: {title}"]
    follow_ups: list[str] = []
    if errors:
        head = (f"Screen par {_plural(len(errors), 'error')} hai (theek kiye bina HIS save nahi karega):" if hinglish
                else f"**{_plural(len(errors), 'error')} on the screen** (HIS won't save until fixed):")
        lines.append(head)
        for message in errors[:_MAX_LIST]:
            field = _rule_for(message, rules)
            lines.append(f"- **{field}**: {message}" if field else f"- {message}")
    if empty:
        names = ", ".join(f"**{name}**" for name in empty[:_MAX_LIST])
        if hinglish:
            lines.append(f"{_plural(len(empty), 'zaroori field')} abhi khali hai: {names}.")
        else:
            verb = "is" if len(empty) == 1 else "are"
            lines.append(f"{len(empty)} required field{'' if len(empty) == 1 else 's'} {verb} still empty: {names}.")
        follow_ups.append(f"Explain the {empty[0]} field")
    if errors or empty:
        lines.append(f"Abhi **{save}** mat dabaiye: pehle ye theek karein, phir mujhse dobara review karwayein."
                     if hinglish else
                     f"Don't click **{save}** yet: fix these first, then ask me to review again.")
        follow_ups.append("Review my form again")
    else:
        if hinglish:
            lines.append(f"Sabhi {len(required)} zaroori fields bhare hain aur screen par koi error nahi hai. "
                         f"Values check karke screen ka **{save}** dabaiye. Main khud save nahi karta, isliye HIS "
                         "aapke rights aur rules check karega.")
        else:
            lines.append(f"All {len(required)} required fields are filled and the screen shows no errors. "
                         f"Click **{save}** on the screen once you have checked the values. I never save for you, so "
                         "HIS checks your rights and its rules.")
        checks = [str(m) for r in rules for m in r.get("messages") or [] if not _REQUIRED_RULE.search(str(m))]
        if checks:
            lines.append("Aakhri baar check karein:" if hinglish else "Worth a last look before saving:")
            lines.extend(f"- {m}" for m in list(dict.fromkeys(checks))[:5])
    next_line, next_follow_ups = _next_step(route, authorized, guides, hinglish)
    if next_line:
        lines.append(next_line)
    follow_ups.extend(next_follow_ups)
    if not errors and not empty:
        follow_ups.append(f"What comes after {title}?")
    return "\n\n".join(lines), list(dict.fromkeys(follow_ups))[:4]
