"""Medical Vendor Master requests answered in code: list, view, one field, edit, activate and deactivate a vendor.

The usual vendor requests need a lookup and a short reply, not a model: answered here they take a second or two
instead of 45-120 s on the private CPU model. Adding a vendor stays with the guided form (``guided_form``).

RBAC: every request runs through the same MCP tools as the model (``get_vendors``, ``create_update_vendor``,
``set_vendor_status``), so the role must have Vendor Master in its menu and changes need the branch's write switch.
A change is only ever a confirmation card; HIS is written when the user confirms it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from difflib import SequenceMatcher
from typing import Any

from .forms import FORMS
from .guided_form import FormField, validate_answer
from .his_adapter import VENDOR_ROUTE, ResolvedScope
from .mcp_tools import EnterpriseMcpRegistry
from .workflow_engine import sanitize_ui_actions
from .workspace_store import WorkspaceStore

SCREEN_TITLE = "Medical Vendor Master"
_MAX_LISTED = 15
_MAX_CHOICES = 5
_MAX_NAME_LEN = 80
_MAX_CREDIT_DAYS = 365

_VENDOR_WORD = r"(?:vend[eao]rs?|suppliers?)"
_MENTIONS_VENDOR = re.compile(rf"\b{_VENDOR_WORD}\b", re.IGNORECASE)
# "How do I deactivate a vendor?" is a how-to question for the screen guide, not a request to do it.
_HOW_TO = re.compile(r"^\s*(?:how\s+(?:to|do|can|should|does)|what|why|explain|kaise|steps?\b)|\bkaise\b",
                     re.IGNORECASE)
_HOW_MANY = re.compile(r"\bhow\s+many\b|\bkitne\b|\bcount\b", re.IGNORECASE)
_ADD = re.compile(r"\b(?:add|create|new|naya|register|enter)\b", re.IGNORECASE)
_EDIT = re.compile(r"\b(?:update|change|edit|modify|set|correct)\b", re.IGNORECASE)
_DEACTIVATE = re.compile(
    r"\b(?:delete|remove|deactivate|disable|inactivate|hatao|hata\s+do|band\s+karo)\b|"
    r"\b(?:mark|make)\b.{0,80}?\binactive\b", re.IGNORECASE)
_ACTIVATE = re.compile(r"\b(?:activate|reactivate|enable|chalu\s+karo)\b|\b(?:mark|make)\b.{0,80}?\bactive\b",
                       re.IGNORECASE)
_READ = re.compile(r"\b(?:show|list|view|display|get|give|find|search|details?|info|dikhao|batao|all)\b|"
                   r"\bhow\s+many\b|\bkitne\b", re.IGNORECASE)
# "show all vendors", "list active suppliers": a list, not one vendor named "active".
_PLURAL_OR_ALL = re.compile(r"\b(?:vend[eao]rs|suppliers|all)\b", re.IGNORECASE)
_INACTIVE_FILTER = re.compile(r"\b(?:inactive|deactivated|disabled|band)\b", re.IGNORECASE)
_ACTIVE_FILTER = re.compile(r"\bactive\b", re.IGNORECASE)
_VENDOR_ID = re.compile(r"\b(?:vendor\s+)?id\s*[:#]?\s*(\d{1,9})\b|#(\d{1,9})\b", re.IGNORECASE)
# The vendor's name follows the word "vendor" ("show vendor Kashi Medicos details") ...
_NAME_AFTER = re.compile(rf"\b{_VENDOR_WORD}\s+(?:named\s+|called\s+)?(?P<name>.+)$", re.IGNORECASE)
# ... or comes before it ("delete SRP Group vendor").
_NAME_BEFORE = re.compile(
    r"^\s*(?:please\s+)?(?:show|view|get|give|find|delete|remove|deactivate|disable|activate|reactivate|enable)\s+"
    rf"(?:the\s+)?(?P<name>.+?)\s+{_VENDOR_WORD}\b|"
    # "SRP Group vendor details", "SRP Group vendor ko hatao"
    rf"^\s*(?P<name2>[a-z0-9].+?)\s+{_VENDOR_WORD}\s+(?:details?|info|record|ka|ki|ke|ko)\b", re.IGNORECASE)
_VERB_THEN_VENDOR = re.compile(rf"^\s*(?:please\s+)?\w+\s+(?:the\s+|a\s+)?{_VENDOR_WORD}\s", re.IGNORECASE)
# "vendor list", "list of vendors", "give me vendor list": the whole list.
_LIST_WORDS = re.compile(rf"\b{_VENDOR_WORD}\s+list\b|\blist\s+of\s+{_VENDOR_WORD}", re.IGNORECASE)
# "list vendor name", "vendor ke naam batao", "vendor contact numbers dikhao": nothing in the message names one
# vendor, only what to show for each, so it is the list (owner's chat 2026-12-10: "name" was searched as a vendor).
_LIST_ONLY_WORDS = frozenset({
    "name", "names", "naam", "naame", "number", "numbers", "no", "contact", "contacts", "phone", "phones", "mobile",
    "mobiles", "email", "emails", "id", "ids", "gst", "gstin", "list", "all", "every", "each", "and", "aur", "with",
    "their", "of", "ke", "ka", "ki", "sab", "sabhi", "saare", "sare", "batao", "dikhao", "do", "show", "give",
    "get", "display", "view", "tell", "me", "please", "pls", "the", "my", "our", "details", "detail", "info",
    "kya", "hai", "hain", "what", "are", "is",
})
_VENDOR_WORDS_RE = re.compile(rf"\b{_VENDOR_WORD}\b", re.IGNORECASE)
_VENDOR_THEN_NUMBER = re.compile(rf"\b{_VENDOR_WORD}\s+\d", re.IGNORECASE)


def _asks_only_for_the_list(question: str) -> bool:
    if _VENDOR_THEN_NUMBER.search(question):
        return False  # "show vendor 12 details" names one vendor by its ID
    words = re.findall(r"[a-z]+", _VENDOR_WORDS_RE.sub(" ", question).casefold())
    return bool(words) and all(w in _LIST_ONLY_WORDS for w in words)


_NAME_STOP = re.compile(
    r"\s+(?:details?|info|information|record|data|status|please|ko|ka|ki|ke|now|from|in\s+his|list)\b.*$|"
    r"\s+(?:as\s+)?(?:in)?active\b.*$|[?.!]+$",
    re.IGNORECASE)
_NOT_A_NAME = frozenset({"", "list", "all", "details", "detail", "master", "data", "record", "records", "please",
                         "the", "my", "our", "active", "inactive", "status", "info", "me", "us", "id", "show", "view",
                         "get", "give", "find", "display", "search", "this", "that", "it", "them", "one"})


@dataclass(frozen=True)
class _Field:
    key: str
    label: str
    field_type: str
    pattern: str


# Vendor Master fields a chat may change. Labels are the screen's own; validation reuses the guided form's rules.
_FIELDS = (
    _Field("contactNo", "Contact Number", "tel", r"contact(?:\s*(?:no|number))?|phone(?:\s*(?:no|number))?|"
                                                 r"mobile(?:\s*(?:no|number))?"),
    _Field("email", "Email", "email", r"e-?mail(?:\s*id)?"),
    _Field("gstinNo", "GSTIN", "text", r"gst(?:in)?(?:\s*(?:no|number))?"),
    _Field("dlno", "Drug Licence No.", "text", r"(?:drug\s+)?licen[cs]e(?:\s*(?:no|number))?|d\.?l\.?(?:\s*(?:no|number))?"),
    _Field("creditDays", "Credit Days", "number", r"credit\s*days?|credit\s+period"),
    _Field("pincode", "Pincode", "text", r"pin\s*code"),
    _Field("address", "Address", "text", r"address"),
    _Field("vendorName", "Vendor Name", "text", r"(?:vendor\s+)?name"),
)
_FIELD_ALT = "|".join(f"(?:{f.pattern})" for f in _FIELDS)
_EDIT_VERB = r"(?:update|change|edit|modify|set|correct)"
_TO = r"\s+(?:to|as|=|:|se)\s+"
# "change contact number of vendor Kashi Medicos to 9123456780"
_EDIT_FIELD_OF = re.compile(
    rf"\b{_EDIT_VERB}\s+(?:the\s+)?(?P<field>{_FIELD_ALT})\s+(?:of|for)\s+(?:the\s+)?(?:{_VENDOR_WORD}\s+)?"
    rf"(?P<name>.+?){_TO}(?P<value>.+)$", re.IGNORECASE)
# "update vendor Kashi Medicos gstin to 09AAACK1234A1Z7", "edit vendor SRP Group's email to a@b.in"
_EDIT_VENDOR_FIELD = re.compile(
    rf"\b{_EDIT_VERB}\s+(?:the\s+)?{_VENDOR_WORD}\s+(?P<name>.+?)(?:'s)?\s+(?P<field>{_FIELD_ALT}){_TO}(?P<value>.+)$",
    re.IGNORECASE)


@dataclass(frozen=True)
class VendorRequest:
    action: str  # list | show | field | edit | deactivate | activate
    name: str = ""
    vendor_id: int | None = None
    is_active: int | None = None
    field: _Field | None = None
    value: str = ""
    explicit: bool = False  # the message itself says "vendor" or gives a vendor ID


# Words that lead into the name without being part of it: "mujhe ... ka detail do", "give details of ..."
# (owner's vendor chat 2026-12-10: the whole lead-in was searched as the name and nothing was found).
_LEAD_IN = re.compile(
    r"^(?:(?:mujhe|muje|mjhe|hume|humein|me|please|pls|plz|kindly|give|show|get|send|tell|batao|dikhao|"
    r"details?|info|information|of|for|about|the|a|an)\s+)+",
    re.IGNORECASE)


def _clean_name(raw: str) -> str:
    name = _NAME_STOP.sub("", raw.strip()).strip(" '\"`,:-")
    name = _LEAD_IN.sub("", name)
    return "" if name.casefold() in _NOT_A_NAME else name[:_MAX_NAME_LEN]


def _name_in(question: str) -> str:
    """The vendor name in a request; an ID in it ("vendor ID 11 (SRP Group)") is read by ``_vendor_id_in``."""
    question = _VENDOR_ID.sub(" ", question)
    # "delete vendor ZZ Test Lab Supplier": the name follows the word, even when it contains "supplier" itself.
    before = None if _VERB_THEN_VENDOR.search(question) else _NAME_BEFORE.search(question)
    if before:
        return _clean_name((before.group("name") or before.group("name2")).strip(" ()"))
    after = _NAME_AFTER.search(question)
    return _clean_name(after.group("name").strip(" ()")) if after else ""


# Typos from the owner's chats (2026-12-11): "change creadit day 60 days", "change contect 8808805050".
_TYPOS = (
    (re.compile(r"\b(?:creadit|cradit|credt|crdit|credeit|kredit)\b", re.IGNORECASE), "credit"),
    (re.compile(r"\b(?:contect|contct|cantact|conatct|contack|contac|contat)\b", re.IGNORECASE), "contact"),
    (re.compile(r"\bmobil\b", re.IGNORECASE), "mobile"),
    (re.compile(r"\bgst\s+in\b", re.IGNORECASE), "gstin"),
    (re.compile(r"\bpin\s*cod\b", re.IGNORECASE), "pincode"),
)


def _fix_typos(text: str) -> str:
    for rx, word in _TYPOS:
        text = rx.sub(word, text)
    return " ".join(text.split())


def _vendor_id_in(question: str) -> int | None:
    m = _VENDOR_ID.search(question)
    return int(m.group(1) or m.group(2)) if m else None


def _field_for(text: str) -> _Field | None:
    return next((f for f in _FIELDS if re.fullmatch(f.pattern, text.strip(), re.IGNORECASE)), None)


_BARE_ID = re.compile(r"\d{1,9}")
_VENDOR_ID_ONLY = re.compile(rf"\b{_VENDOR_WORD}[\s,]+id\s*[:#]?\s*\d", re.IGNORECASE)


def parse_vendor_request(question: str) -> VendorRequest | None:
    """The vendor request in a message, or None when it is not one this desk answers in code."""
    request = _parse_vendor_request(question)
    # "change the contact number of vendor 12 to ...": a "name" that is only a number is the vendor's ID. Searched as
    # a name it matched nothing and went to the model, which refused instead of preparing the confirmation card
    # (owner's chat 2026-12-10). A name that only starts with a number ("24 Seven Pharma") stays a name.
    if request is not None and request.vendor_id is None and _BARE_ID.fullmatch(request.name):
        return replace(request, name="", vendor_id=int(request.name))
    return request


def _parse_vendor_request(question: str) -> VendorRequest | None:
    q = _fix_typos(question)
    if not _MENTIONS_VENDOR.search(q) or len(q) > 300:
        return None
    if _HOW_TO.search(q) and not _HOW_MANY.search(q):
        return None
    vendor_id = _vendor_id_in(q)
    if _EDIT.search(q):
        m = _EDIT_FIELD_OF.search(q) or _EDIT_VENDOR_FIELD.search(q)
        if m:
            name = _clean_name(_VENDOR_ID.sub("", m.group("name")).strip(" ()"))
            if m.re is _EDIT_FIELD_OF and vendor_id is None and not name:
                return None
            return VendorRequest("edit", name=name, vendor_id=vendor_id, field=_field_for(m.group("field")),
                                 value=m.group("value").strip())
        named = _NAMED_FIELD.search(q)
        if named and vendor_id is not None:
            # "update vendor id 15 mobile number": the field is known, so the reply asks only for its new value.
            return VendorRequest("edit", vendor_id=vendor_id, field=_field_for(named.group("field")),
                                 value=_followup_value(named.group("value") or ""))
        return VendorRequest("edit", name=_name_in(q), vendor_id=vendor_id)
    if _DEACTIVATE.search(q):
        return VendorRequest("deactivate", name=_name_in(q), vendor_id=vendor_id)
    if _ACTIVATE.search(q):
        return VendorRequest("activate", name=_name_in(q), vendor_id=vendor_id)
    if _ADD.search(q):
        return None  # the guided form adds vendors
    is_active = 0 if _INACTIVE_FILTER.search(q) else 1 if _ACTIVE_FILTER.search(q) else None
    if _LIST_WORDS.search(q) or (vendor_id is None and _asks_only_for_the_list(q)):
        return VendorRequest("list", is_active=is_active)
    if vendor_id is not None and _VENDOR_ID_ONLY.search(q):
        # "OPD, P vendor, ID 15" (voice): a vendor and its ID with no other task is a request to see it.
        return VendorRequest("show", vendor_id=vendor_id)
    if not _READ.search(q):
        return None
    name = _name_in(q)
    if vendor_id is not None or (name and not _PLURAL_OR_ALL.search(q)):
        return VendorRequest("show", name=name, vendor_id=vendor_id)
    return VendorRequest("list", is_active=is_active)


# ---------------- One field of a named vendor ----------------
# "What is the GSTIN of Guru Medico?", "Kashi Medicos ka GSTIN kya hai", "contact number of vendor 12": a lookup, not a
# question for the model (live test 2026-12-11: 14 s on the model for this).
_ASK_FIELDS = tuple(f for f in _FIELDS if f.key != "vendorName")
_ASK_FIELD_ALT = "|".join(f"(?:{f.pattern})" for f in _ASK_FIELDS)
# Only vendors have these in HIS, so "GSTIN of X" is about a vendor even without the word; "contact number of X" may
# be a patient or staff member and is answered here only when X is a vendor's name.
VENDOR_ONLY_FIELDS = frozenset({"gstinNo", "dlno", "creditDays"})
_FIELD_LEAD = (r"(?:(?:what(?:'s|\s+is|\s+are)|tell\s+me|give\s+me|show(?:\s+me)?|get|batao|bataiye|find)\s+)?"
               r"(?:the\s+)?")
_FIELD_OF_NAME = re.compile(
    rf"^\s*(?:please\s+)?{_FIELD_LEAD}(?P<field>{_ASK_FIELD_ALT})\s+(?:of|for)\s+(?:the\s+)?"
    rf"(?P<vendor>{_VENDOR_WORD}\s+)?(?P<name>.+?)\s*[?.!]*$", re.IGNORECASE)
_NAME_FIELD = re.compile(
    rf"^\s*(?:please\s+)?{_FIELD_LEAD}(?P<vendor>{_VENDOR_WORD}\s+)?(?P<name>.+?)(?:'s|\s+(?:ka|ki|ke))\s+"
    rf"(?P<field>{_ASK_FIELD_ALT})(?:\s+(?:kya\s+hai|kya\s+h|batao|bataiye|dikhao|do|please))*\s*[?.!]*$",
    re.IGNORECASE)
# "GSTIN of our hospital", "contact number of the patient": not a vendor's name.
_NOT_A_VENDOR = re.compile(
    r"^(?:our|my|your|this|that|its?|his|her|their|them|me|us|you)\b|"
    r"\b(?:hospital|branch|company|patient|doctor|staff|user|employee|clinic)s?$", re.IGNORECASE)


def parse_field_question(question: str) -> VendorRequest | None:
    """A question for one field of one vendor ("GSTIN of Kashi Medicos"), or None."""
    q = _fix_typos(question)
    if len(q) > 200 or _EDIT.search(q):
        return None
    m = _FIELD_OF_NAME.match(q) or _NAME_FIELD.match(q)
    if not m:
        return None
    raw = m.group("name").strip(" ()")
    vendor_id = _vendor_id_in(raw)
    name = _clean_name(_VENDOR_ID.sub(" ", raw).strip(" ()"))
    if vendor_id is None and _BARE_ID.fullmatch(name):
        vendor_id, name = int(name), ""
    if vendor_id is None and (not name or _NOT_A_VENDOR.search(name) or _MENTIONS_VENDOR.fullmatch(name)):
        return None
    return VendorRequest("field", name=name if vendor_id is None else "", vendor_id=vendor_id,
                         field=_field_for(m.group("field")), explicit=bool(m.group("vendor")) or vendor_id is not None)


# "update their mobile no to 8808805048" right after a vendor was shown: the vendor is the one just shown.
_PRONOUN = r"(?:their|its|his|her|this\s+vendor'?s?|the\s+vendor'?s?|uska|iska|is\s+vendor\s+ka)"
# "and update mobile no also", "update mobile number is 9305353353" (owner's chat 2026-12-12): a leading "and" and
# "is" / "hai" instead of "to". Only in follow-ups: in a named edit "is" could sit inside the vendor's name.
_LEAD = r"^\s*(?:(?:and|also|aur|then)\s+)?(?:please\s+)?"
_FOLLOW_TO = r"\s+(?:to|as|=|:|se|is|hai|ko)\s+"
_FOLLOW_EDIT = re.compile(
    rf"{_LEAD}{_EDIT_VERB}\s+(?:{_PRONOUN}\s+|the\s+)?(?P<field>{_FIELD_ALT}){_FOLLOW_TO}(?P<value>.+)$",
    re.IGNORECASE)
# "change contact 8808805050", "add pincode also 221405", "change credit day 60 days" (owner's chat 2026-12-11):
# no "to", so the value must start with a digit or look like a GSTIN / email.
_FOLLOW_SET = re.compile(
    rf"{_LEAD}(?:{_EDIT_VERB}|add|put|enter|fill)\s+(?:also\s+)?(?:{_PRONOUN}\s+|the\s+)?"
    rf"(?P<field>{_FIELD_ALT})(?:\s+(?:also|bhi|too))?\s*[:=]?\s+(?:to\s+|as\s+)?(?P<value>(?:\d|[\w.+-]+@)\S*.*)$",
    re.IGNORECASE)
# "change GSTIN number": the field with no value; the reply asks for it.
_FOLLOW_FIELD_ONLY = re.compile(
    rf"{_LEAD}{_EDIT_VERB}\s+(?:{_PRONOUN}\s+|the\s+)?(?P<field>{_FIELD_ALT})(?:\s+(?:also|bhi|too))?"
    rf"\s*[.!?]?\s*$", re.IGNORECASE)
_NAMED_FIELD = re.compile(
    rf"\b(?P<field>{'|'.join(f'(?:{f.pattern})' for f in _FIELDS if f.key != 'vendorName')})\b"
    rf"(?:\s+(?:to|as|=|:)?\s*(?P<value>(?:\d|[\w.+-]+@)\S*.*))?\s*[.!?]?$", re.IGNORECASE)
_THIS_ONE = r"(?:it|this|that|them|this\s+one|this\s+vendor|that\s+vendor|is\s+vendor\s+ko)"
_FOLLOW_DEACTIVATE = re.compile(
    rf"^\s*(?:please\s+)?(?:delete|remove|deactivate|disable|inactivate|mark\s+{_THIS_ONE}\s+inactive)"
    rf"(?:\s+{_THIS_ONE})?[.!]?\s*$", re.IGNORECASE)
_FOLLOW_ACTIVATE = re.compile(
    rf"^\s*(?:please\s+)?(?:activate|reactivate|enable|mark\s+{_THIS_ONE}\s+active)(?:\s+{_THIS_ONE})?[.!]?\s*$",
    re.IGNORECASE)
_SHOWN_ID = re.compile(r"\(ID (\d{1,9})\)")
_FOLLOW_UP_LOOKBACK = 3  # assistant messages back that a vendor counts as "just shown"
_MIN_SIMILARITY = 0.8


# "to this number 8808805045", "to the number ...": the words before the value are not part of it.
_VALUE_LEAD = re.compile(r"^(?:(?:this|the|new|a)\s+)?(?:number|no\.?|value)\s*:?\s+(?=\S)", re.IGNORECASE)


_UNIT_TAIL = re.compile(r"\s+(?:days?|din)\s*$", re.IGNORECASE)


def _followup_value(text: str) -> str:
    return _UNIT_TAIL.sub("", _VALUE_LEAD.sub("", text.strip()).rstrip(".!").strip()).strip()


def parse_vendor_followup(question: str) -> VendorRequest | None:
    """An edit or (de)activation that names no vendor ("update their mobile no to ..."), or None."""
    # "change contact number , to this number ..." (owner's chat 2026-12-11): stray commas are not words.
    q = _fix_typos(question.replace(",", " "))
    if len(q) > 200:
        return None
    if m := _FOLLOW_EDIT.match(q) or _FOLLOW_SET.match(q):
        return VendorRequest("edit", field=_field_for(m.group("field")), value=_followup_value(m.group("value")))
    if m := _FOLLOW_FIELD_ONLY.match(q):
        return VendorRequest("edit", field=_field_for(m.group("field")))
    if _FOLLOW_DEACTIVATE.match(q):
        return VendorRequest("deactivate")
    if _FOLLOW_ACTIVATE.match(q):
        return VendorRequest("activate")
    return None


_ASKED_FIELD = re.compile(r"new \*\*(?P<label>[^*]+)\*\* for \*\*|ka naya \*\*(?P<hi>[^*]+)\*\*")
_BARE_VALUE = re.compile(r"^\s*(?:it\s+is\s+|its\s+|it's\s+|ye\s+|yeh\s+)?(?P<value>[\w.+@/-]{2,64})"
                         r"(?:\s+(?:days?|din|hai|h))?\s*[.!]?\s*$", re.IGNORECASE)


def answers_vendor_question(question: str, history: list[dict[str, Any]] | None) -> VendorRequest | None:
    """A bare value ("09AAACS1234A1Z8") answering the vendor desk's "What's the new GSTIN for X?", or None.

    Owner's chat 2026-12-11: the model asked for the number again and again although the user had typed it.
    """
    replies = [m for m in history or [] if m.get("role") == "assistant"]
    if not replies or (replies[-1].get("metadata") or {}).get("provider") != "vendor_desk":
        return None
    asked = _ASKED_FIELD.search(str(replies[-1].get("content") or ""))
    value = _BARE_VALUE.match(question)
    if not asked or not value:
        return None
    label = asked.group("label") or asked.group("hi")
    field = next((f for f in _FIELDS if f.label == label), None)
    return VendorRequest("edit", field=field, value=value.group("value")) if field else None


def vendors_text(data: dict[str, Any], hinglish: bool) -> str:
    """A vendor lookup as staff read it: one vendor's details, or the list."""
    vendors = data.get("vendors") or []
    if len(vendors) == 1:
        return _details(vendors[0])
    return _list_reply(data, None, hinglish)[0]


# "change rrb pincode 221405", "update rrb's gstin to 09...", "rrb ka pincode 221405 kar do": a vendor named without
# the word "vendor". Only on Vendor Master or right after a vendor was shown (a patient also has a pincode).
_FIELDS_NO_NAME = "|".join(f"(?:{f.pattern})" for f in _FIELDS if f.key != "vendorName")
_NAME_TOKENS = r"[\w.&'-]+(?:\s+[\w.&'-]+){0,3}?"
_NAMED_EDIT = (
    re.compile(rf"^\s*(?:please\s+)?{_EDIT_VERB}\s+(?:the\s+)?(?P<name>{_NAME_TOKENS})(?:'s)?\s+"
               rf"(?P<field>{_FIELDS_NO_NAME})(?:{_TO}|\s+)(?P<value>\S.*?)\s*[.!]?$", re.IGNORECASE),
    re.compile(rf"^\s*(?P<name>{_NAME_TOKENS})\s+(?:ka|ki|ke)\s+(?P<field>{_FIELDS_NO_NAME})\s+(?P<value>\S+?)"
               rf"(?:\s+(?:kar\s+do|kardo|karo|kar\s+dijiye|set\s+karo))?\s*[.!]?$", re.IGNORECASE),
)


# ", contact to 98..." / " and credit days to 30" inside a named edit: the start of another change.
_MORE_CHANGE = re.compile(rf"\s*(?:,|\band\b|\baur\b)\s+(?:(?:the|its|their)\s+)?(?P<field>{_FIELDS_NO_NAME}){_TO}",
                          re.IGNORECASE)


_MORE_FOLLOW_CHANGE = re.compile(
    rf"\s*(?:,|\band\b|\baur\b)\s+(?:(?:the|its|their)\s+)?(?P<field>{_FIELDS_NO_NAME}){_FOLLOW_TO}", re.IGNORECASE)


def split_followup_changes(question: str) -> list[str] | None:
    """One command per change in "update mobile number is 93... and credit day is 45 days" (no vendor named), else None.

    Owner's chat 2026-12-12: right after a vendor was shown, this opened User Master.
    """
    q = _fix_typos(question.replace(",", " , "))
    m = _FOLLOW_EDIT.match(q)
    if not m or len(q) > 200:
        return None
    rest = m.group("value")
    hits = list(_MORE_FOLLOW_CHANGE.finditer(rest))
    if not hits:
        return None
    fields = [m.group("field")] + [h.group("field") for h in hits]
    starts = [0] + [h.end() for h in hits]
    ends = [h.start() for h in hits] + [len(rest)]
    values = [rest[a:b].strip(" ,.;") for a, b in zip(starts, ends, strict=True)]
    if not all(values):
        return None
    return [f"change {f.strip().casefold()} to {v}" for f, v in zip(fields, values, strict=True)]


def split_vendor_changes(question: str) -> list[str] | None:
    """One plain command per change in "update rrb email to a@b.in and credit days to 30", else None.

    Live 2026-12-12: the single-change parser took "a@b.in and credit days to 30" as the email. A field name must
    follow the "and"/comma with "to", so "address to Lanka and Sigra, Varanasi" stays one value.
    """
    m = _NAMED_EDIT[0].match(_fix_typos(question))
    if not m:
        return None
    name = _clean_name(m.group("name"))
    rest = m.group("value")
    hits = list(_MORE_CHANGE.finditer(rest))
    if not name or not hits:
        return None
    fields = [m.group("field")] + [h.group("field") for h in hits]
    starts = [0] + [h.end() for h in hits]
    ends = [h.start() for h in hits] + [len(rest)]
    values = [rest[a:b].strip(" ,.;") for a, b in zip(starts, ends, strict=True)]
    if not all(values):
        return None
    return [f"change {f.strip().casefold()} of vendor {name} to {v}" for f, v in zip(fields, values, strict=True)]


def parse_named_vendor_edit(question: str) -> VendorRequest | None:
    q = _fix_typos(question)
    for pattern in _NAMED_EDIT:
        m = pattern.match(q)
        if m:
            name = _clean_name(m.group("name"))
            if not name or name.lower() in {"it", "this", "that", "their", "its", "his", "her", "the"}:
                return None
            return VendorRequest("edit", name=name, field=_field_for(m.group("field")),
                                 value=_followup_value(m.group("value")))
    return None


def vendor_just_shown(history: list[dict[str, Any]] | None) -> int | None:
    """The one vendor a recent vendor-desk reply was about, or None (a list names many, so it names none)."""
    replies = [m for m in history or [] if m.get("role") == "assistant"][-_FOLLOW_UP_LOOKBACK:]
    for message in reversed(replies):
        if (message.get("metadata") or {}).get("provider") != "vendor_desk":
            continue
        ids = set(_SHOWN_ID.findall(str(message.get("content") or "")))
        if not ids:
            continue  # "Credit Days of rrb is already 60.": no ID, so the vendor before it is still in focus
        return int(ids.pop()) if len(ids) == 1 else None
    return None


def closest_vendors(name: str, vendors: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Vendors whose name is spelt almost like ``name`` ("Kashi Medicoss"), best first."""
    wanted = name.casefold()
    scored = sorted(((SequenceMatcher(None, wanted, str(v["vendorName"]).casefold()).ratio(), i)
                     for i, v in enumerate(vendors)), reverse=True)
    return [vendors[i] for score, i in scored if score >= _MIN_SIMILARITY]


# ---------------- Replies ----------------

def _t(hinglish: bool, en: str, hi: str) -> str:
    return hi if hinglish else en


def _label(vendor: dict[str, Any]) -> str:
    return f"vendor ID {vendor['vendorId']} ({vendor['vendorName']})"


def _details(vendor: dict[str, Any]) -> str:
    rows = [("Status", vendor.get("status")), ("Type", vendor.get("type")), ("Contact Number", vendor.get("contactNo")),
            ("Email", vendor.get("email")), ("Drug Licence No.", vendor.get("dlno")), ("GSTIN", vendor.get("gstinNo")),
            ("Credit Days", vendor.get("creditDays")), ("Address", vendor.get("address")),
            ("Pincode", vendor.get("pincode"))]
    lines = [f"- {label}: {value}" for label, value in rows if value not in (None, "")]
    return f"**{vendor['vendorName']}** (ID {vendor['vendorId']})\n" + "\n".join(lines)


def _list_reply(data: dict[str, Any], is_active: int | None, hinglish: bool) -> tuple[str, list[str]]:
    vendors = data.get("vendors") or []
    total = int(data.get("total") or 0)
    which = {0: "inactive ", 1: "active "}.get(is_active, "") if is_active is not None else ""
    if not total:
        return _t(hinglish, f"There are no {which}vendors in Vendor Master.",
                  f"Vendor Master mein koi {which}vendor nahi hai."), ["Add a new vendor"]
    head = _t(hinglish, f"There are {total} {which}vendors", f"Vendor Master mein {total} {which}vendors hain")
    if is_active is None:
        head += f" ({data.get('active', 0)} Active, {data.get('inactive', 0)} Inactive)"
    lines = [f"{i}. {v['vendorName']} (ID {v['vendorId']}) - {v['status']} - {v.get('contactNo') or '-'}"
             for i, v in enumerate(vendors[:_MAX_LISTED], start=1)]
    more = ""
    if total > len(lines):
        more = _t(hinglish, f"\n\nShowing the first {len(lines)}. Tell me a name to narrow it down.",
                  f"\n\nPehle {len(lines)} dikhaye hain. Naam batayein to search kar dungi.")
    follow_ups = [f"Show vendor ID {vendors[0]['vendorId']} details"]
    follow_ups.append("Show active vendors" if is_active == 0 else "Show inactive vendors")
    follow_ups.append("Add a new vendor")
    return f"{head}:\n" + "\n".join(lines) + more, follow_ups


def _choose_reply(action: str, matches: list[dict[str, Any]], name: str, hinglish: bool) -> tuple[str, list[str]]:
    verb = {"deactivate": "Deactivate", "activate": "Activate", "edit": "Edit"}.get(action, "Show")
    options = matches[:_MAX_CHOICES]
    lines = "\n".join(f"- {v['vendorName']} (ID {v['vendorId']}) - {v['status']}" for v in options)
    text = _t(hinglish, f"{len(matches)} vendors match \"{name}\". Which one do you mean?\n{lines}",
              f"\"{name}\" se {len(matches)} vendors milte hain. Kaunsa chahiye?\n{lines}")
    suffix = " details" if verb == "Show" else ""
    return text, [f"{verb} {_label(v)}{suffix}" for v in options]


def _on_screen_reply(vendor: dict[str, Any], label: str, value: str, hinglish: bool) -> str:
    """The change is typed into the open form; the user presses Update (owner decision 2026-12-11)."""
    return _t(hinglish,
              f"I've opened **{vendor['vendorName']}** (ID {vendor['vendorId']}) for editing and put **{value}** in "
              f"{label}. Check it and press **Update** to save.",
              f"Maine **{vendor['vendorName']}** (ID {vendor['vendorId']}) ko edit ke liye khola hai aur {label} mein "
              f"**{value}** bhar diya hai. Check karke **Update** dabaiye.")


def _status_reply(action: str, vendor: dict[str, Any], hinglish: bool) -> str:
    status = "Inactive" if action == "deactivate" else "Active"
    text = _on_screen_reply(vendor, "Status", status, hinglish)
    if action == "deactivate":
        return _t(hinglish,
                  "HIS has no delete for vendors: a vendor is removed by marking it Inactive. Its records and "
                  "purchase history stay, and you can activate it again later.\n\n",
                  "HIS mein vendor ka delete nahi hota (no delete): vendor ko Inactive mark kiya jaata hai. Uske "
                  "records aur purchase history rehti hai, baad mein dobara Active kar sakte hain.\n\n") + text
    return text


# Field labels on the Vendor Master form where they differ from the chat labels.
_SCREEN_LABELS = {"gstinNo": "GSTIN Number", "pincode": "PinCode"}


def screen_edit_actions(vendor: dict[str, Any], fields: dict[str, str]) -> list[dict[str, Any]]:
    """Open the vendor in the screen's own edit form and type the change; never Save or Update.

    Edit comes before the fill: the form adds a new vendor otherwise, so a fill without it could make Save create a
    duplicate. The panel stops filling when the Edit click fails and shows the deferred card instead.
    """
    name = str(vendor["vendorName"])
    return [{"type": "navigate", "route": VENDOR_ROUTE, "title": SCREEN_TITLE},
            {"type": "click_button", "label": "View Vendors"},
            {"type": "search_list", "query": name},
            {"type": "click_row_action", "match": name, "label": "Edit"},
            {"type": "fill_fields", "fields": fields}]


def _field_reply(field: _Field, matches: list[dict[str, Any]], name: str, hinglish: bool) -> tuple[str, list[str]]:
    def value(vendor: dict[str, Any]) -> str:
        found = vendor.get(field.key)
        return "-" if found in (None, "") else str(found)

    if len(matches) > 1:
        lines = "\n".join(f"- {v['vendorName']} (ID {v['vendorId']}): {field.label} {value(v)}"
                          for v in matches[:_MAX_CHOICES])
        text = _t(hinglish, f"{len(matches)} vendors match \"{name}\":\n{lines}",
                  f"\"{name}\" se {len(matches)} vendors milte hain:\n{lines}")
        return text, [f"Show {_label(v)} details" for v in matches[:_MAX_CHOICES]]
    vendor = matches[0]
    who = f"**{vendor['vendorName']}** (ID {vendor['vendorId']})"
    if value(vendor) == "-":
        text = _t(hinglish, f"No {field.label} is recorded for {who}.", f"{who} ka {field.label} record mein nahi hai.")
    else:
        text = _t(hinglish, f"{who} {field.label}: {value(vendor)}", f"{who} ka {field.label}: {value(vendor)}")
    return text, [f"Show {_label(vendor)} details", f"Edit {_label(vendor)}"]


def _validated(field: _Field, raw: str) -> tuple[Any, str]:
    """(value, error) for a new field value, with the Vendor Master screen's rules."""
    text = raw.strip().strip("'\"").strip().rstrip(".!?").rstrip()  # spoken values end with a full stop
    if field.key == "creditDays":
        if not re.fullmatch(r"\d{1,3}", text) or int(text) > _MAX_CREDIT_DAYS:
            return None, f"Credit Days must be a whole number from 0 to {_MAX_CREDIT_DAYS}."
        return int(text), ""
    if field.key == "vendorName" and len(text) < 2:
        return None, "Vendor Name needs at least 2 characters."
    value, error, _ = validate_answer(FormField(field.label, False, field.field_type, (), "", False), text)
    if value is None:
        return None, error
    if field.key == "pincode":
        return int(value), ""
    if field.key == "dlno":
        value = value.upper()
    return value, ""


# ---------------- The desk ----------------

class VendorDesk:
    def __init__(self, mcp: EnterpriseMcpRegistry, store: WorkspaceStore):
        self.mcp = mcp
        self.store = store

    async def handle(self, question: str, *, scope: ResolvedScope, scope_key: str,
                     hinglish: bool, history: list[dict[str, Any]] | None = None,
                     current_route: str | None = None) -> dict[str, Any] | None:
        """A finished reply for a vendor request, or None to let the agent answer.

        ``history`` is this conversation's recent messages: "update their mobile no" or "deactivate it" refers to
        the one vendor a recent reply was about. With no such vendor nothing is guessed.
        """
        shown = vendor_just_shown(history)
        request = parse_field_question(question) or parse_vendor_request(question)
        if request is None and shown is not None:
            request = parse_vendor_followup(question) or answers_vendor_question(question, history)
        if request is None and (shown is not None or current_route == VENDOR_ROUTE):
            request = parse_named_vendor_edit(question)
        if request is None:
            return None
        if (request.action != "list" and request.vendor_id is None and not request.name and shown is not None):
            request = replace(request, vendor_id=shown)
        if VENDOR_ROUTE not in scope.authorized_routes:
            if request.action == "field" and not request.explicit:
                return None  # "contact number of X" may not be about a vendor at all: the agent reads it
            return {"answer": _t(hinglish,
                                 f"Your current HIS role does not have access to {SCREEN_TITLE}, so I can't look up "
                                 "or change vendors for you. Please ask your HIS administrator to enable it in User "
                                 "Authorization.",
                                 f"Aapke current HIS role mein {SCREEN_TITLE} ka access nahi hai, isliye main vendors "
                                 "dekh ya badal nahi sakta. Admin se User Authorization mein access enable karwayein."),
                    "outcome": "denied", "provider": "rbac_policy", "follow_ups": ["Which screens can I open?"]}
        if request.action == "list":
            args: dict[str, Any] = {} if request.is_active is None else {"is_active": request.is_active}
            res, used = await self._read(args, scope)
            if not res.get("ok"):
                return None
            text, follow_ups = _list_reply(res["data"], request.is_active, hinglish)
            return self._reply(text, follow_ups, used)
        return await self._for_one_vendor(request, scope, scope_key, hinglish)

    async def _read(self, args: dict[str, Any], scope: ResolvedScope) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        res = await self.mcp.execute_read_or_calc("get_vendors", args, scope)
        return res, [{"tool": "get_vendors", "arguments": args, "result": res}]

    async def _for_one_vendor(self, request: VendorRequest, scope: ResolvedScope, scope_key: str,
                              hinglish: bool) -> dict[str, Any] | None:
        if request.vendor_id is None and not request.name:
            ask = _t(hinglish, "Which vendor? Tell me its name or ID.", "Kaunsa vendor? Naam ya ID batayein.")
            return self._reply(ask, ["Show all vendors"], [])
        args: dict[str, Any] = ({"vendor_id": request.vendor_id} if request.vendor_id is not None
                                else {"search": request.name})
        res, used = await self._read(args, scope)
        if not res.get("ok"):
            return None
        matches = res["data"].get("vendors") or []
        exact = [v for v in matches if str(v["vendorName"]).casefold() == request.name.casefold()]
        if len(exact) == 1:
            matches = exact
        if not matches and request.vendor_id is None:
            # A misspelt name ("Kashi Medicoss"): the closest names in the whole list, never a guess below 80%.
            everyone, more = await self._read({}, scope)
            if everyone.get("ok"):
                matches = closest_vendors(request.name, everyone["data"].get("vendors") or [])
                used += more
        if not matches and request.vendor_id is None and request.action == "field":
            if not request.explicit and request.field is not None and request.field.key not in VENDOR_ONLY_FIELDS:
                return None  # "contact number of Ramesh Kumar" may be a patient: the agent reads it
            text = _t(hinglish, f"There is no vendor named \"{request.name}\" in Vendor Master.",
                      f"Vendor Master mein \"{request.name}\" naam ka koi vendor nahi hai.")
            return self._reply(text, ["Show all vendors", "Add a new vendor"], used)
        if not matches and request.vendor_id is None:
            # The words read as a name may not be one ("list vendor name" searched for "name"). Rather than a wrong
            # "not found", the agent gets the question with the same RBAC-checked tools and reads it as a whole.
            return None
        if not matches:
            missing = f"ID {request.vendor_id}"
            text = _t(hinglish, f"I couldn't find a vendor matching {missing} in Vendor Master.",
                      f"Vendor Master mein {missing} se koi vendor nahi mila.")
            return self._reply(text, ["Show all vendors", "Add a new vendor"], used)
        if request.action == "field" and request.field is not None:
            return self._reply(*_field_reply(request.field, matches, request.name, hinglish), used)
        if len(matches) > 1:
            return self._reply(*_choose_reply(request.action, matches, request.name, hinglish), used)
        vendor = matches[0]
        if request.action == "show":
            toggle = "Activate" if vendor["status"] == "Inactive" else "Deactivate"
            return self._reply(_details(vendor), [f"Edit {_label(vendor)}", f"{toggle} {_label(vendor)}"], used)
        if request.action in ("deactivate", "activate"):
            wanted = 0 if request.action == "deactivate" else 1
            current = 1 if vendor["status"] == "Active" else 0
            if current == wanted:
                text = _t(hinglish, f"{vendor['vendorName']} (ID {vendor['vendorId']}) is already {vendor['status']}.",
                          f"{vendor['vendorName']} (ID {vendor['vendorId']}) pehle se {vendor['status']} hai.")
                return self._reply(text, [f"Show {_label(vendor)} details"], used)
            arguments = {"vendorId": vendor["vendorId"], "vendorName": vendor["vendorName"], "isActive": wanted}
            summary = (f"Mark vendor '{vendor['vendorName']}' (ID {vendor['vendorId']}) "
                       f"{'Inactive' if wanted == 0 else 'Active'}.")
            return self._propose("set_vendor_status", arguments, summary, _status_reply(request.action, vendor, hinglish),
                                 scope, scope_key, used, hinglish,
                                 screen=screen_edit_actions(vendor, {"Status": "Inactive" if wanted == 0 else "Active"}))
        return self._edit(request, vendor, scope, scope_key, used, hinglish)

    def _edit(self, request: VendorRequest, vendor: dict[str, Any], scope: ResolvedScope, scope_key: str,
              used: list[dict[str, Any]], hinglish: bool) -> dict[str, Any]:
        if request.field is not None and not request.value:
            text = _t(hinglish, f"What's the new **{request.field.label}** for **{vendor['vendorName']}** "
                                f"(ID {vendor['vendorId']})?",
                      f"**{vendor['vendorName']}** (ID {vendor['vendorId']}) ka naya **{request.field.label}** "
                      "kya hai?")
            return self._reply(text, [], used)
        if request.field is None or not request.value:
            text = _details(vendor) + _t(
                hinglish, f"\n\nWhat should I change? For example: \"change credit days of vendor ID "
                          f"{vendor['vendorId']} to 45\".",
                f"\n\nKya badalna hai? Jaise: \"change credit days of vendor ID {vendor['vendorId']} to 45\".")
            return self._reply(text, [], used)
        value, error = _validated(request.field, request.value)
        if value is None:
            return self._reply(error, [], used)
        if str(vendor.get(request.field.key) or "") == str(value):
            text = _t(hinglish, f"{request.field.label} of {vendor['vendorName']} is already {value}.",
                      f"{vendor['vendorName']} ka {request.field.label} pehle se {value} hai.")
            return self._reply(text, [], used)
        arguments = {"vendorId": vendor["vendorId"], "vendorName": vendor["vendorName"], request.field.key: value}
        if request.field.key == "vendorName":
            arguments["vendorName"] = value
        old = vendor.get(request.field.key)
        summary = (f"Change {request.field.label} of vendor '{vendor['vendorName']}' (ID {vendor['vendorId']}) "
                   f"from {old if old not in (None, '') else '(empty)'} to {value}.")
        text = _on_screen_reply(vendor, request.field.label, str(value), hinglish)
        return self._propose("create_update_vendor", arguments, summary, text, scope, scope_key, used, hinglish,
                             screen=screen_edit_actions(
                                 vendor, {_SCREEN_LABELS.get(request.field.key, request.field.label): str(value)}))

    def _propose(self, tool: str, arguments: dict[str, Any], summary: str, text: str, scope: ResolvedScope,
                 scope_key: str, used: list[dict[str, Any]], hinglish: bool,
                 screen: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        spec = self.mcp.get_spec(tool)
        if spec is None or not self.mcp.is_permitted(spec, scope):
            # Vendor Master is in the menu, so the branch's assistant writes are off (or the tool is disabled).
            text = _t(hinglish, "Changes through the assistant are turned off for this branch. Please make this change "
                                f"on the {SCREEN_TITLE} screen.",
                      f"Is branch mein assistant se changes band hain. Yeh change {SCREEN_TITLE} screen par karein.")
            return {"answer": text, "outcome": "denied", "provider": "rbac_policy", "follow_ups": [],
                    "tool_results": used}
        preview = self.store.create_approval_preview(
            scope_key=scope_key, branch_id=scope.branch_id, role_id=scope.role_id, tool_name=tool,
            arguments=arguments, summary=summary, risk=spec.risk)
        routes = set(scope.authorized_routes)
        if screen:
            ui_actions = sanitize_ui_actions(screen, routes)
            # The card is the fallback: the panel shows it only when the screen could not be filled.
            preview = preview | {"deferred": True}
        else:
            form = FORMS.get(tool)
            ui_actions = form.screen_actions(arguments, routes) if form else []
        return self._reply(text, [], used) | {"approval_preview": preview, "ui_actions": ui_actions}

    @staticmethod
    def _reply(text: str, follow_ups: list[str], used: list[dict[str, Any]]) -> dict[str, Any]:
        return {"answer": text, "outcome": "grounded", "provider": "vendor_desk", "follow_ups": follow_ups,
                "tool_results": used}
