"""Purchase Order rows typed into the screen: "create PO for vendor rrb: paracetamol 100, dolo 650 qty 50".

Owner decisions (2026-12-11): the assistant works the real screen and the user presses Save. The request is read in
code (no model), so a reply takes about a second. The panel then opens Purchase Order, sets Type and Vendor, and adds
each item through the screen's own item search (``fill_row``), so HIS defaults (rate, GST, packing) and the user's
own item list apply. Nothing is saved here and no HIS write tool is called.

RBAC: the role must have Purchase Order in its menu; ``sanitize_ui_actions`` drops anything outside it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Literal

from .his_adapter import ResolvedScope
from .workflow_engine import sanitize_ui_actions

PO_ROUTE = "purchase-order"
MAX_ROWS = 8

_PO_RE = re.compile(r"\b(?:purchase\s+orders?|p\.?\s?o\.?s?)(?![a-z])", re.IGNORECASE)
_ACTION_RE = re.compile(
    r"\b(?:create|make|raise|prepare|new|add|put|banao|bana|banaiye|daalo|dalo|dal|karo|kar)\b", re.IGNORECASE)
# Questions and other PO tasks (approve, list, print ...) are answered elsewhere.
_NOT_CREATE_RE = re.compile(
    r"^\s*(?:how|what|why|when|where|which|who|explain|show|list|kaise|kya|kyu|kyon|kab|kahan|batao|dikhao)\b"
    r"|\b(?:how|kaise|kya\s+hai|what\s+is|approv\w*|pending|status|list|print|cancel|send|mail|e-?mail|report|"
    r"history|track)\b",
    re.IGNORECASE)
_VENDOR_AFTER_RE = re.compile(
    r"\b(?:vendor|supplier)\s+(?:name\s+)?[\"']?(?P<v>[A-Za-z0-9][\w.&'-]*(?:\s+[\w.&'-]+){0,4}?)[\"']?\s*"
    r"(?=:|,|;|\bwith\b|\bfor\b|\bitems?\b|\bka\b|\bke\b|\bki\b|\bse\b|\bme\b|\bmein\b|\badd\b|$)",
    re.IGNORECASE)
_VENDOR_BEFORE_RE = re.compile(r"(?P<v>[\w.&'-]+(?:\s+[\w.&'-]+){0,2})\s+(?:vendor|supplier)\s+(?:ka|ke|ki|se)\b",
                               re.IGNORECASE)
_SPLIT_RE = re.compile(r"[,;\n]|\band\b|\baur\b|\bplus\b", re.IGNORECASE)
_RATE_RE = re.compile(r"(?:@|\brate\s*[:=]?|\bat\s+rs\.?|₹)\s*(\d+(?:\.\d+)?)", re.IGNORECASE)
_QTY_RES = (
    re.compile(r"\b(?:qty|quantity)\s*[:=]?\s*(\d+)\b", re.IGNORECASE),
    re.compile(r"\b(\d+)\s*(?:qty|quantity|nos?|pcs|pieces|units?|strips?|boxes?|bottles?|vials?|packs?|tabs?)\b",
               re.IGNORECASE),
    re.compile(r"[x×*]\s*(\d+)\s*$", re.IGNORECASE),
    re.compile(r"\b(\d+)\s*$"),
)
_FILLER = {
    "add", "create", "make", "raise", "prepare", "new", "a", "an", "the", "po", "p.o", "p.o.", "purchase", "order",
    "to", "in", "into", "for", "with", "items", "item", "me", "mein", "karo", "kar", "do", "please", "pls", "banao",
    "bana", "banaiye", "dalo", "daalo", "dal", "of", "and", "aur", "also", "bhi", "vendor", "supplier", "ka", "ke",
    "ki", "put", "is", "this", "my",
}


# Phase 4 multi-step (doc 29 §6.2): "check low stock and prepare a PO" and "PO from approved PRs" use the screen's own
# buttons, so HIS decides which items are below reorder level or approved; nothing is guessed from search results.
_ROL_RE = re.compile(
    r"\b(?:low\s+stock|stock\s+(?:is\s+)?(?:low|kam)|kam\s+stock|re-?order(?:\s+level)?|rol|below\s+(?:min|minimum)|"
    r"short(?:age)?\s+items?|running\s+out|khatam\s+ho)", re.IGNORECASE)
_FROM_PR_RE = re.compile(r"\b(?:approved\s+)?(?:purchase\s+requests?|prs?|indents?)\b", re.IGNORECASE)
_ORDER_WORD_RE = re.compile(r"\b(?:order|mangwa\w*|mangao)\b", re.IGNORECASE)
# Broader hints, only to confirm a source the intent model read: it presses a screen button, so the user's own words
# must say it (2026-12-12: "aur ors 15 bhi" was read as "from PRs" and pressed Check Purchase Request).
_ROL_HINT_RE = re.compile(
    r"\b(?:running\s+(?:short|low)|short\s+on|out\s+of\s+stock|finish\w*|khatam|kam\s+ho|minimum\s+stock)",
    re.IGNORECASE)
_PR_HINT_RE = re.compile(r"\b(?:requisitions?|requests?|indents?)\b", re.IGNORECASE)
# "... with SRP Group" / "... from Kashi Medicos" at the end; never "from (the) approved PRs / low stock / store".
_TRAILING_VENDOR_RE = re.compile(
    r"\b(?:with|from)\s+(?!(?:the|approved|low|purchase|prs?|indents?|stock|rol|reorder|store|pharmacy)\b)"
    r"(?P<v>[A-Za-z][\w.&'-]*(?:\s+[\w.&'-]+){0,3})\s*[.!?]?\s*$", re.IGNORECASE)
ROL_BUTTON = "Get Item by ROL"
PR_BUTTON = "Check Purchase Request"
PoSource = Literal["rol", "pr"]


def parse_po_source(text: str) -> tuple[PoSource, str] | None:
    """("rol" | "pr", vendor) for a PO built from low-stock items or approved purchase requests, else None."""
    if re.match(r"^\s*(?:how|what|why|explain|kaise|kya)\b", text, re.IGNORECASE):
        return None  # "how do I make a PO from PRs?" is a knowledge question
    if re.search(r"\bkya\s+(?:hota|hoti|hai|hain)\b|\bkaise\b", text, re.IGNORECASE):
        return None  # "reorder level kya hota hai" is a question, not a request
    acts = bool(_ACTION_RE.search(text) or _ORDER_WORD_RE.search(text))
    if not acts or not (_PO_RE.search(text) or _ORDER_WORD_RE.search(text)):
        return None  # "list pending PRs for PO" is a data question
    vendor, _ = _vendor(text)
    if not vendor:
        trailing = _TRAILING_VENDOR_RE.search(text)
        vendor = _strip_edges(trailing.group("v")) if trailing else ""
    if _ROL_RE.search(text):
        return "rol", vendor
    if _FROM_PR_RE.search(_PO_RE.sub(" ", text)):
        return "pr", ""
    return None


def po_source_stated(text: str, source: PoSource) -> bool:
    """Whether the user's own words ask for a PO from low-stock items ("rol") or from purchase requests ("pr")."""
    if source == "rol":
        return bool(_ROL_RE.search(text) or _ROL_HINT_RE.search(text))
    return bool(_FROM_PR_RE.search(_PO_RE.sub(" ", text)) or _PR_HINT_RE.search(text))


@dataclass(frozen=True)
class PoItem:
    name: str
    values: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class PoRequest:
    vendor: str
    items: tuple[PoItem, ...]
    more: int = 0  # items left out over MAX_ROWS


def _strip_edges(text: str) -> str:
    words = text.split()
    while words and words[0].casefold().strip(":") in _FILLER:
        words.pop(0)
    while words and words[-1].casefold().strip(":") in _FILLER:
        words.pop()
    return " ".join(words).strip(" :-")


def _vendor(text: str) -> tuple[str, tuple[int, int] | None]:
    # "vendor rrb: ..." first, then Hinglish "rrb vendor ka PO ..." (where the words after "vendor" are only filler).
    for rx in (_VENDOR_AFTER_RE, _VENDOR_BEFORE_RE):
        hit = rx.search(text)
        name = _strip_edges(hit.group("v")) if hit else ""
        if hit and name:
            return name, hit.span()
    return "", None


def _item(segment: str) -> PoItem | None:
    values: dict[str, str] = {}
    rate = _RATE_RE.search(segment)
    if rate:
        values["Rate"] = rate.group(1)
        segment = segment[: rate.start()] + segment[rate.end():]
    segment = _strip_edges(segment)
    qty_value = ""
    for rx in _QTY_RES:
        hit = rx.search(segment)
        if hit:
            qty_value = hit.group(1)
            segment = segment[: hit.start()] + segment[hit.end():]
            break
    name = _strip_edges(segment)
    if sum(ch.isalpha() for ch in name) < 3:
        return None
    if qty_value and int(qty_value) > 0:
        values = {"QTY": qty_value, **values}
    return PoItem(name, values)


def parse_po_request(text: str) -> PoRequest | None:
    """The vendor and item rows of a "create / add to PO" message, or None when it is not one."""
    if not _PO_RE.search(text) or _NOT_CREATE_RE.search(text):
        return None
    vendor, span = _vendor(text)
    body = text
    if ":" in text:
        body = text.split(":", 1)[1]
    elif span is not None:
        body = text[: span[0]] + " " + text[span[1]:]
    body = _PO_RE.sub(" ", body)
    items = [it for it in (_item(seg) for seg in _SPLIT_RE.split(body)) if it is not None]
    if not items and not vendor:
        return None
    if not _ACTION_RE.search(text) and not any(it.values for it in items):
        return None
    return PoRequest(vendor, tuple(items[:MAX_ROWS]), max(0, len(items) - MAX_ROWS))


def _t(hinglish: bool, english: str, hindi: str) -> str:
    return hindi if hinglish else english


def _row_text(item: PoItem) -> str:
    parts = [f"{k} {v}" for k, v in item.values.items()]
    return f"- {item.name}" + (f": {', '.join(parts)}" if parts else " (quantity to fill)")


def po_reply(request: PoRequest, scope: ResolvedScope, *, hinglish: bool) -> dict[str, Any]:
    """The reply and screen actions for a PO request; the user presses Save on the screen."""
    page = scope.authorized_routes.get(PO_ROUTE)
    if page is None:
        return {"answer": _t(hinglish,
                             "Your current HIS role does not have access to Purchase Order, so I can't fill one for "
                             "you. Please ask your HIS administrator to enable it in User Authorization.",
                             "Aapke current HIS role mein Purchase Order ka access nahi hai, isliye main PO nahi bhar "
                             "sakti. Admin se User Authorization mein access enable karwayein."),
                "outcome": "denied", "provider": "rbac_policy", "follow_ups": ["Which screens can I open?"]}
    title = page.title or "Purchase Order"
    actions: list[dict[str, Any]] = [{"type": "navigate", "route": PO_ROUTE, "title": title}]
    if request.vendor:
        # PO By Supplier puts the vendor on every row (the screen's own rule).
        actions.append({"type": "fill_fields", "fields": {"Type": "PO By Supplier", "Vendor": request.vendor}})
    actions += [{"type": "fill_row", "item": it.name, "values": dict(it.values)} for it in request.items]
    who = f" for **{request.vendor}**" if request.vendor else ""
    who_hi = f" **{request.vendor}** ke liye" if request.vendor else ""
    if not request.items:
        answer = _t(hinglish,
                    f"I've opened **{title}**{who}. Tell me the items and quantities, for example "
                    "\"paracetamol 100, dolo 650 qty 50\".",
                    f"Maine{who_hi} **{title}** khol diya hai. Items aur quantity batayein, jaise "
                    "\"paracetamol 100, dolo 650 qty 50\".")
    else:
        rows = "\n".join(_row_text(it) for it in request.items)
        more = (_t(hinglish, f"\n\nI added the first {MAX_ROWS}; send the other {request.more} next.",
                   f"\n\nPehle {MAX_ROWS} add kiye hain; baaki {request.more} agle message mein bhejein.")
                if request.more else "")
        vendor_note = "" if request.vendor else _t(
            hinglish, " Rows without a vendor need one picked (or use **Map Vendor**).",
            " Jin rows mein vendor nahi hai, unmein vendor chunein (ya **Map Vendor** use karein).")
        answer = _t(hinglish,
                    f"I'm filling a **{title}**{who} on the screen:\n{rows}{more}\n\n"
                    f"Check each row (item, rate, GST) and press **Save**.{vendor_note}",
                    f"Main screen par{who_hi} **{title}** bhar rahi hoon:\n{rows}{more}\n\n"
                    f"Har row (item, rate, GST) check karke **Save** dabayein.{vendor_note}")
    return {"answer": answer, "outcome": "grounded", "provider": "po_desk", "follow_ups": [],
            "ui_actions": sanitize_ui_actions(actions, set(scope.authorized_routes)),
            "suggested_routes": [PO_ROUTE]}


def po_source_reply(source: PoSource, vendor: str, scope: ResolvedScope, *, hinglish: bool) -> dict[str, Any]:
    """Open Purchase Order and press the screen's own "Get Item by ROL" / "Check Purchase Request" button."""
    page = scope.authorized_routes.get(PO_ROUTE)
    if page is None:
        return po_reply(PoRequest(vendor, ()), scope, hinglish=hinglish)  # the same "no access" answer
    title = page.title or "Purchase Order"
    actions: list[dict[str, Any]] = [{"type": "navigate", "route": PO_ROUTE, "title": title}]
    if source == "rol":
        if vendor:
            actions.append({"type": "fill_fields", "fields": {"Type": "PO By Supplier", "Vendor": vendor}})
        actions.append({"type": "click_button", "label": ROL_BUTTON})
        who = f" for **{vendor}**" if vendor else ""
        answer = _t(hinglish,
                    f"Step by step on **{title}**{who}:\n1. Opened the screen.\n2. Pressed **{ROL_BUTTON}**: HIS adds "
                    "every item whose branch stock is below its reorder level, with quantity up to the max level.\n"
                    "3. Your turn: check the rows and quantities"
                    + ("" if vendor else ", pick vendors (or press **Map Vendor**)") + ", then press **Save**.",
                    f"**{title}** par step by step:\n1. Screen khol di.\n2. **{ROL_BUTTON}** dabaya: HIS reorder level "
                    "se kam stock wale saare items max level tak quantity ke saath add karta hai.\n"
                    "3. Ab aap rows aur quantity check karein"
                    + ("" if vendor else ", vendor chunein (ya **Map Vendor** dabayein)") + ", phir **Save** dabayein.")
    else:
        actions += [{"type": "fill_fields", "fields": {"Type": "PO By PR"}},
                    {"type": "click_button", "label": PR_BUTTON}]
        answer = _t(hinglish,
                    f"Step by step on **{title}**:\n1. Opened the screen and set Type to **PO By PR**.\n2. Opened "
                    f"**{PR_BUTTON}**: it lists the approved requests not yet used in a PO.\n3. Your turn: tick the "
                    "requests to include and add them, check the rows, then press **Save**.",
                    f"**{title}** par step by step:\n1. Screen kholi aur Type **PO By PR** kiya.\n2. **{PR_BUTTON}** "
                    "khola: isme woh approved requests hain jinka PO abhi nahi bana.\n3. Ab aap requests tick karke "
                    "add karein, rows check karein, phir **Save** dabayein.")
    return {"answer": answer, "outcome": "grounded", "provider": "po_desk", "follow_ups": [],
            "ui_actions": sanitize_ui_actions(actions, set(scope.authorized_routes)),
            "suggested_routes": [PO_ROUTE]}
