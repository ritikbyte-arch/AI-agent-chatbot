"""Phase 1 understanding: the model reads the request into validated JSON; code does the rest (doc 29 §6.2).

"Change SRP Group's postal code to 221405", "SRP Group ka pincode 221405 kar do" and "its pin should be 221405" are
one request. Regex desks only knew some of those phrasings, so the rest went to the slow agent loop, which guessed.
Here one short model call returns

    {"intent": "vendor_edit", "vendor": "SRP Group", "changes": [{"field": "pincode", "value": "221405"}]}

constrained by a JSON schema whose enums hold only this role's screens and tools. Code checks it again
(``Intent.model_validate`` + the enums below) and renders it as the plain command the existing desks already parse
("change pincode of vendor SRP Group to 221405"), so every rule those desks enforce still applies: value checks,
RBAC, "the AI fills, the user presses Save". The model never executes anything; a bad or missing result only
means the request continues to the agent as before.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
from collections.abc import Iterable, Mapping
from typing import Any, Literal, Protocol, runtime_checkable

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .model import is_usage_limit

log = logging.getLogger(__name__)

# Generation only (queue wait not counted): a cold intent prompt took ~16 s on the Arc iGPU, a warm one ~5 s.
INTENT_TIMEOUT_S = 30.0
INTENT_MAX_TOKENS = 160

IntentKind = Literal[
    "navigate", "training", "vendor_view", "vendor_list", "vendor_edit", "vendor_status", "vendor_create",
    "purchase_order", "patient_registration", "live_data", "user_admin", "knowledge", "chat", "unclear",
]
# Words the desks parse for each vendor field.
VendorField = Literal["contact", "email", "gstin", "licence", "credit_days", "pincode", "address", "name"]
_FIELD_WORDS: dict[str, str] = {
    "contact": "contact number", "email": "email", "gstin": "gstin", "licence": "drug licence no",
    "credit_days": "credit days", "pincode": "pincode", "address": "address", "name": "vendor name",
}
_SAFE_TEXT = re.compile(r"[^\w\s@.,&'/:+()-]", re.UNICODE)  # values are re-validated by the desks
MAX_TEXT = 80
MAX_ITEMS = 8
MAX_CHANGES = 4


class IntentUnavailable(RuntimeError):
    """The model did not answer (busy, timed out, unreachable): the agent would wait for the same model again."""


@runtime_checkable
class JsonModel(Protocol):
    async def extract_json(self, messages: list[dict[str, Any]], schema: dict[str, Any], *,
                           max_tokens: int = ...) -> str: ...


class Change(BaseModel):
    model_config = ConfigDict(extra="ignore")
    field: VendorField
    value: str = Field(min_length=1, max_length=MAX_TEXT)


class Item(BaseModel):
    model_config = ConfigDict(extra="ignore")
    name: str = Field(min_length=1, max_length=MAX_TEXT)
    qty: int | None = Field(default=None, ge=1, le=100_000)


class Intent(BaseModel):
    """What the user wants. Everything optional except the kind; code decides what is enough to act on."""

    model_config = ConfigDict(extra="ignore")
    intent: IntentKind
    screen: str | None = Field(default=None, max_length=64)
    vendor: str | None = Field(default=None, max_length=MAX_TEXT)
    vendor_id: int | None = Field(default=None, ge=1, le=999_999_999)
    status: Literal["all", "active", "inactive"] | None = None
    changes: list[Change] = Field(default_factory=list, max_length=MAX_CHANGES)
    items: list[Item] = Field(default_factory=list, max_length=MAX_ITEMS)
    details: str | None = Field(default=None, max_length=200)
    tools: list[str] = Field(default_factory=list, max_length=3)
    days: int | None = Field(default=None, ge=1, le=3650)
    source: Literal["rol", "pr"] | None = None  # a PO from low-stock items or from approved purchase requests


def intent_schema(screens: Iterable[str], tools: Iterable[str]) -> dict[str, Any]:
    """JSON schema for constrained decoding. Screen and tool enums are this role's only."""
    screen_enum = sorted(set(screens)) or ["dashboard"]
    tool_enum = sorted(set(tools)) or ["none"]
    text = {"type": "string", "maxLength": MAX_TEXT}
    return {
        "type": "object",
        "properties": {
            "intent": {"type": "string", "enum": list(IntentKind.__args__)},  # type: ignore[attr-defined]
            "screen": {"type": "string", "enum": screen_enum},
            "vendor": text,
            "vendor_id": {"type": "integer"},
            "status": {"type": "string", "enum": ["all", "active", "inactive"]},
            "changes": {"type": "array", "maxItems": MAX_CHANGES, "items": {
                "type": "object", "properties": {"field": {"type": "string", "enum": list(_FIELD_WORDS)},
                                                 "value": text},
                "required": ["field", "value"]}},
            "items": {"type": "array", "maxItems": MAX_ITEMS, "items": {
                "type": "object", "properties": {"name": text, "qty": {"type": "integer"}}, "required": ["name"]}},
            "details": {"type": "string", "maxLength": 200},
            "tools": {"type": "array", "maxItems": 3, "items": {"type": "string", "enum": tool_enum}},
            "days": {"type": "integer"},
            "source": {"type": "string", "enum": ["rol", "pr"]},
        },
        "required": ["intent"],
    }


_RULES = """You read one request from a hospital (HIS) staff member and return JSON only. You never answer it.

intent:
- navigate: open a screen ("open X", "take me to X", "X kholo"). Set screen.
- training: learn a screen (training, tutorial, tour, teach me, sikhao). Set screen.
- vendor_view: one vendor's details or one of its values. Set vendor (name as written) or vendor_id.
- vendor_list: several vendors (all / active / inactive / how many). Set status.
- vendor_edit: change values of an existing vendor. Set vendor or vendor_id, and changes (field + new value, value copied exactly).
- vendor_status: activate or deactivate/disable/delete/band a vendor. Set vendor and status (active or inactive).
- vendor_create: add a new vendor. Set vendor (the new name) and changes for any values given.
- purchase_order: create/fill a PO or order medicines. Set vendor if named, items (name + qty). Set source "rol" for low-stock / reorder-level items, "pr" for approved purchase requests.
- patient_registration: register a new patient / new UHID. Put given patient details in details.
- live_data: numbers or lists from HIS right now (beds, stock, expiry, bills, dues, visits, doctors, slots, lab TAT, GRN drafts, approvals, chats, my access). Set tools (1-3) and days if a period is given.
- user_admin: create/edit/(de)activate users or roles, assign roles, list users or roles.
- knowledge: how/what/why questions about HIS, its screens, fields, rules or steps.
- chat: greetings, thanks, small talk, questions not about HIS.
- unclear: not enough to act on.

Use current_task to resolve "it", "its", "uska", "same", "also": the record or screen being worked on.
A question that asks HOW to do something is knowledge, not the action. Copy names, numbers and values exactly; never invent values.
"""


def intent_messages(question: str, *, screens: Mapping[str, str], tools: Mapping[str, str],
                    current_task: Mapping[str, Any] | None, current_screen: str | None,
                    hints: Mapping[str, str] | None = None) -> list[dict[str, Any]]:
    """Fixed rules plus this role's screens and tools first (cached by the model server), the request last.

    ``hints`` (his_ai/capabilities.py) say what the assistant can do on a screen, so "fix SRP's pin" reads as a
    vendor edit rather than a question.
    """
    hints = hints or {}
    screen_lines = "\n".join(f"- {route}: {title}" + (f" (I can: {hints[route]})" if route in hints else "")
                             for route, title in sorted(screens.items()))
    tool_lines = "\n".join(f"- {name}: {desc}" for name, desc in sorted(tools.items()))
    system = f"{_RULES}\nscreens (use the key):\n{screen_lines}\n\nlive data tools:\n{tool_lines}"
    context = {"current_screen": current_screen, "current_task": dict(current_task or {})}
    user = f"context: {json.dumps(context, ensure_ascii=False)}\nrequest: {question}"
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


# Questions about how/what/why go straight to the knowledge answer: understanding them first only adds a model call.
_QUESTION_START = re.compile(
    r"^\s*(?:how\s+(?:do|does|to|can|should|is|are)|what\s+(?:is|are|does|do|should|happens)|why|explain|"
    r"difference|meaning|kaise)\b"
    # Hinglish puts the question word last: "GRN kya hota hai", "PO approve kaise karte hain".
    r"|\bkya\s+(?:hota|hoti|hote)\s+h(?:ai|ain|e)\b|\bkaise\s+(?:kar|kare|karte|karen|karu|hota|banta)",
    re.IGNORECASE)
_LIVE_WORDS = re.compile(r"\bhow\s+(?:many|much)\b|\bkitne\b|\bkitna\b", re.IGNORECASE)


def worth_understanding(question: str) -> bool:
    """False for plain knowledge questions ("how do I approve a PO?"), which the agent answers from the guides."""
    return not (_QUESTION_START.search(question) and not _LIVE_WORDS.search(question))


async def extract_intent(model: JsonModel, question: str, *, screens: Mapping[str, str], tools: Mapping[str, str],
                         current_task: Mapping[str, Any] | None, current_screen: str | None,
                         hints: Mapping[str, str] | None = None,
                         timeout: float | None = INTENT_TIMEOUT_S) -> Intent | None:
    """The validated intent; None when the reply is unusable; IntentUnavailable when the model did not answer.

    ``timeout=None`` when the model applies its own limit after the queue (native_workspace.RequestModel): waiting
    for a turn behind other users is not a failure; the queue itself gives up after its own wait limit.
    """
    schema = intent_schema(screens, tools)
    messages = intent_messages(question, screens=screens, tools=tools, current_task=current_task,
                               current_screen=current_screen, hints=hints)
    try:
        call = model.extract_json(messages, schema, max_tokens=INTENT_MAX_TOKENS)
        raw = await (asyncio.wait_for(call, timeout) if timeout is not None else call)
        data = json.loads(raw)
        intent = Intent.model_validate(data)
    except TimeoutError as exc:
        log.warning("Intent model did not answer in time")
        raise IntentUnavailable from exc
    except (ValueError, ValidationError, TypeError) as exc:
        log.info("Intent not understood (%s); the agent answers instead", type(exc).__name__)
        return None
    except httpx.HTTPStatusError as exc:
        status = exc.response.status_code
        if is_usage_limit(exc):
            # Not busy: the provider's allowance is used up. The agent's call fails at once and names the limit.
            log.warning("Intent call hit the provider's usage limit (HTTP 429, long Retry-After)")
            return None
        if 400 <= status < 500 and status not in (408, 429):
            # The provider refused this request (e.g. Groq 400 json_validate_failed): not busy, so the agent answers.
            log.warning("Intent request refused by the model server (HTTP %s); the agent answers instead", status)
            return None
        log.warning("Intent model call failed (HTTP %s)", status)
        raise IntentUnavailable from exc
    except Exception as exc:  # transport errors, a full model queue (ModelBusy)
        log.warning("Intent model call failed (%s)", type(exc).__name__)
        raise IntentUnavailable from exc
    # The enums above are a request to the model, not a guarantee: check them again here.
    if intent.screen is not None and intent.screen not in screens:
        intent.screen = None
    intent.tools = [t for t in intent.tools if t in tools]
    return intent


def _clean(text: str | None) -> str:
    return re.sub(r"\s+", " ", _SAFE_TEXT.sub(" ", text or "")).strip()[:MAX_TEXT]


def _vendor_ref(intent: Intent) -> str | None:
    if intent.vendor_id:
        return f"vendor id {intent.vendor_id}"
    name = _clean(intent.vendor)
    return f"vendor {name}" if name else None


def desk_commands(intent: Intent, screens: Mapping[str, str]) -> list[str]:
    """The plain commands the existing desks parse for this intent ([] when code has nothing to act on).

    One command per desk call; a vendor edit with several changes gives one command per change.
    """
    kind = intent.intent
    if kind == "navigate" and intent.screen:
        return [f"open {screens[intent.screen]}"]
    vendor = _vendor_ref(intent)
    if kind == "vendor_view" and vendor:
        return [f"show {vendor}"]
    if kind == "vendor_list":
        return [{"active": "list active vendors", "inactive": "list inactive vendors"}.get(intent.status or "",
                                                                                         "list all vendors")]
    if kind == "vendor_edit" and vendor and intent.changes:
        return [f"change {_FIELD_WORDS[c.field]} of {vendor} to {_clean(c.value)}" for c in intent.changes
                if _clean(c.value)]
    if kind == "vendor_status" and vendor and intent.status in ("active", "inactive"):
        return [f"{'activate' if intent.status == 'active' else 'deactivate'} {vendor}"]
    if kind == "vendor_create":
        name = _clean(intent.vendor)
        values = " ".join(f"{_FIELD_WORDS[c.field]} {_clean(c.value)}" for c in intent.changes if c.field != "name")
        return [f"add new vendor {name} {values}".strip()]
    if kind == "purchase_order" and intent.source:
        name = _clean(intent.vendor)
        if intent.source == "pr":
            return ["prepare a PO from approved purchase requests"]
        return [f"prepare a PO for low stock items from vendor {name}" if name else "prepare a PO for low stock items"]
    if kind == "purchase_order":
        items = ", ".join(f"{_clean(i.name)} {i.qty}" if i.qty else _clean(i.name) for i in intent.items
                          if _clean(i.name))
        name = _clean(intent.vendor)
        if name:
            return [f"create PO for vendor {name}: {items}" if items else f"create PO for vendor {name}"]
        return [f"add {items} to the purchase order"] if items else ["open purchase order"]
    if kind == "patient_registration":
        details = _clean(intent.details)
        return [f"register patient {details}" if details else "register a new patient"]
    return []
