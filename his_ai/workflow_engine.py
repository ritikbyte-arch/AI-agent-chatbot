"""Interactive multi-turn Human-in-the-Loop (HITL) workflow planner & live UI action builder."""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

import httpx

from . import guided_form
from .his_adapter import FieldChoiceError, HisAuthError, ResolvedScope
from .knowledge.calculators import calculate_dob_from_age
from .knowledge.catalog import Language
from .mcp_tools import EnterpriseMcpRegistry
from .model import ModelGateway
from .workspace_store import WorkspaceStore

# Disallow blindly auto-clicking final Save/Submit/Delete buttons in the browser DOM (HITL safety)
_BLOCKED_BUTTON_RE = re.compile(
    # "create" alone: a new-record form submits with "Create" (screen rules); opening one is "New / Add ...".
    r"\b(?:save|submit|create|update|delete|remove|post|approve|confirm|reject|cancel|pay)\b",
    re.IGNORECASE,
)
_SAFE_ROW_ACTION_RE = re.compile(
    r"\b(?:edit|view|open|select|map user|reschedule|show|active|inactive)\b",
    re.IGNORECASE,
)

USER_WORKFLOW_RE = re.compile(
    r"\b(?:new user|create(?: a)? user|register(?: a)? user|add(?: a)? user|user master|"
    r"user authorization|give(?: .*?)? acces{1,2}|assign(?: .*?)? role|grant(?: .*?)? acces{1,2})\b",
    re.IGNORECASE,
)
ROLE_WORKFLOW_RE = re.compile(
    r"\b(?:add|create|make|new|update|edit)\s+(?:a\s+|an\s+|new\s+)?role\b|"
    r"\brole\s+master\b",
    re.IGNORECASE,
)
USER_EDIT_RE = re.compile(
    r"\b(?:edit|update|modify|change|rename|activate|deactivate|enable|disable)\s+(?:the\s+)?(?:user|profile|staff|account)\b|"
    r"\b(?:user)\s+(?:edit|update|modify|rename|deactivate|activate)\b|"
    r"\b(?:update|change|rename)\s+(?:their|his|her)?\s*(?:user\s*name|username|first\s*name|name|email|contact|mobile|status)\b",
    re.IGNORECASE,
)
# "change contact number of vendor X": a vendor edit for the vendor desk, never a User Master edit (live 2026-12-11).
_NAMES_VENDOR_RE = re.compile(r"\b(?:vend[eao]rs?|suppliers?)\b", re.IGNORECASE)


_NAMES_USER_RE = re.compile(r"\b(?:users?|staff|account|profile|user\s*name|username)\b", re.IGNORECASE)


def is_user_edit(text: str, *, vendor_context: bool = False) -> bool:
    """A User Master edit. Right after a vendor was shown, only when the user says "user" (owner's chat 2026-12-12:
    "and update mobile no also" about the vendor opened User Master)."""
    if vendor_context and not _NAMES_USER_RE.search(text):
        return False
    return bool(USER_EDIT_RE.search(text)) and not _NAMES_VENDOR_RE.search(text)


PATIENT_WORKFLOW_RE = re.compile(
    r"\b(?:register(?:\s+(?:a|an|this|the|new))*\s+patient|new\s+patient\s+register|patient\s+(?:register|add)(?:\s+karo)?|"
    r"create(?:\s+(?:a|an|this|the|new))*\s+patient|fill(?:\s+(?:a|the|new))*\s+patient|"
    r"add(?:\s+(?:a|an|this|the|new))*\s+patient|"
    r"proceed\s+with\s+registering\b)",
    re.IGNORECASE,
)


# "vendor SRP Group contact 98... GSTIN 09..." with no "add": the details of a new vendor (doc 26 §2a; it went to the
# model, ~60 s, and filled nothing). Two or more field words and an ID-like value, no question, no change verb.
_NEW_VENDOR_DETAILS_RE = re.compile(
    r"^\s*(?:new\s+)?(?:vend[eao]r|supplier)\s+(?!(?:list|lists|details?|ka|ki|ke|ko|kaun|kaunsa|which|wala)\b)",
    re.IGNORECASE)
_DETAIL_WORD_RE = re.compile(r"\b(?:contact|mobile|phone|gst(?:in)?|dl|licen[cs]e|e-?mail)\b", re.IGNORECASE)
_NOT_NEW_DETAILS_RE = re.compile(
    r"\?|\b(?:kya|what|which|show|list|change|update|edit|set|correct|delete|deactivate|activate|batao|dikhao)\b",
    re.IGNORECASE)


def as_new_vendor_request(text: str) -> str:
    """'vendor X contact 98... gstin 09...' -> 'add new vendor X contact ...'; anything else unchanged."""
    detail_words = {m.group(0).casefold() for m in _DETAIL_WORD_RE.finditer(text)}
    if (_NEW_VENDOR_DETAILS_RE.match(text) and len(detail_words) >= 2
            and re.search(r"\d{6,}|\b\d{2}[A-Za-z]{5}\d", text) and not _NOT_NEW_DETAILS_RE.search(text)):
        return "add new " + re.sub(r"^\s*new\s+", "", text, flags=re.IGNORECASE)
    return text


def normalize_his_typos(text: str) -> str:
    """Normalize common staff spelling typos in hospital queries before routing."""
    replacements = (
        (r"\bpaitient\b|\bpateint\b|\bpatint\b|\bpaient\b", "patient"),
        (r"\bparmency\b|\bpharmecy\b|\bpharamcy\b", "pharmacy"),
        (r"\bapointment\b|\bappoinment\b", "appointment"),
        (r"\bdocter\b", "doctor"),
        (r"\brecieving\b", "receiving"),
        (r"\bvender\b|\bvendar\b", "vendor"),
        (r"\btechinician\b|\btechnitian\b", "technician"),
    )
    out = text
    for pat, sub in replacements:
        out = re.sub(pat, sub, out, flags=re.IGNORECASE)
    return as_new_vendor_request(out)
SKIP_STEP_RE = re.compile(r"^(?:skip|pass|next|none|n/a|skip this|chhodo|aage badho|skip optional)$", re.IGNORECASE)
FIELD_HELP_IN_WF_RE = re.compile(
    r"^(?:explain this field|what is this field|help|tell me about)\b|"
    r"\b(?:what is|what does|why is|why need|explain|kya hota|samjhao|about)\s+(?:this\s+field|title|first\s*name|middle\s*name|last\s*name|age|dob|gender|marital|relation|relative|id\s*proof|contact|mobile|email|address|pincode|role|password)\b",
    re.IGNORECASE,
)
APPOINTMENT_WORKFLOW_RE = re.compile(
    r"\b(?:(?:book|schedule)(?:\s+\w+){0,3}\s+appointment|appointment\s+(?:\w+\s+){0,3}(?:book|schedule))\b",
    re.IGNORECASE,
)
CANCEL_WORKFLOW_RE = re.compile(
    r"^(?:cancel|stop|abort|reset|exit)(?: workflow| form| task)?$",
    re.IGNORECASE,
)

# Normalize common natural-language/typo module names to HIS Role names
MODULE_ALIASES: tuple[tuple[str, str], ...] = (
    ("pharmacy", "Pharmacy"),
    ("parmency", "Pharmacy"),
    ("pharmecy", "Pharmacy"),
    ("pharma", "Pharmacy"),
    ("medicine store", "Medical Store"),
    ("medical store", "Medical Store"),
    ("laboratory", "Laboratory"),
    ("lab", "Laboratory"),
    ("pathology", "Laboratory"),
    ("radiology", "Radiology"),
    ("billing", "IPD Billing"),
    ("front office", "Front Office"),
    ("admin", "Admin"),
    ("emergency", "Emergency"),
    ("cardiology", "Cardiology"),
    ("nursing", "Nursing Ward"),
    ("ot", "Operation Theatre"),
    ("operation theatre", "Operation Theatre"),
    ("blood bank", "Blood Bank"),
)


@dataclass
class WorkflowOutcome:
    handled: bool
    answer: str = ""
    ui_actions: list[dict[str, Any]] | None = None
    task_state: dict[str, Any] | None = None
    approval_preview: dict[str, Any] | None = None
    tools_used: list[dict[str, Any]] | None = None
    follow_ups: list[str] | None = None
    suggested_routes: list[str] | None = None
    outcome: str = "grounded"


def sanitize_ui_actions(actions: list[dict[str, Any]] | None, authorized_routes: set[str]) -> list[dict[str, Any]]:
    """Verify every UI action stays within the user's HIS RBAC routes and HITL safety rules."""
    if not actions:
        return []
    safe: list[dict[str, Any]] = []
    # 12: a Purchase Order is navigate + vendor + up to 8 item rows (po_desk.MAX_ROWS).
    for act in actions[:12]:
        if not isinstance(act, dict):
            continue
        kind = str(act.get("type") or "").strip().lower()
        if kind == "navigate":
            route = str(act.get("route") or "").strip().lstrip("/")
            if route and route in authorized_routes:
                safe.append({"type": "navigate", "route": route, "title": str(act.get("title") or route)})
        elif kind == "click_button":
            label = str(act.get("label") or "").strip()[:80]
            if label and not _BLOCKED_BUTTON_RE.search(label):
                safe.append({"type": "click_button", "label": label})
        elif kind == "search_list":
            q = str(act.get("query") or "").strip()[:80]
            if q:
                safe.append({"type": "search_list", "query": q})
        elif kind == "click_row_action":
            match_txt = str(act.get("match") or "").strip()[:80]
            label = str(act.get("label") or "").strip()[:40]
            if match_txt and label and not _BLOCKED_BUTTON_RE.search(label) and _SAFE_ROW_ACTION_RE.search(label):
                safe.append({"type": "click_row_action", "match": match_txt, "label": label})
        elif kind == "fill_fields":
            raw_fields = act.get("fields")
            if isinstance(raw_fields, dict):
                cleaned: dict[str, str] = {}
                for k, v in list(raw_fields.items())[:25]:
                    key = str(k).strip()[:64]
                    if not key or "password" in key.casefold():
                        continue
                    val = str(v).strip()[:200]
                    if val:
                        cleaned[key] = val
                if cleaned:
                    safe.append({"type": "fill_fields", "fields": cleaned})
        elif kind == "fill_row":
            # One item row added through the screen's own item search, then its cells filled (never saved).
            item = str(act.get("item") or "").strip()[:80]
            raw_values = act.get("values")
            values: dict[str, str] = {}
            if isinstance(raw_values, dict):
                for k, v in list(raw_values.items())[:6]:
                    key = str(k).strip()[:40]
                    val = str(v).strip()[:20]
                    if key and val and "password" not in key.casefold():
                        values[key] = val
            if item:
                safe.append({"type": "fill_row", "item": item, "values": values})
    return safe


def _normalize_module_role(text: str) -> str:
    low = text.casefold()
    for alias, canonical in MODULE_ALIASES:
        if re.search(rf"\b{re.escape(alias)}\b", low):
            return canonical
    return ""


# Words after "doctor" that are not a name ("any available doctor for patient ...").
_NOT_A_NAME = r"(?:for|any|with|the|available|at|on|in|to|of|ko|se|ka|ki|ke|tomorrow|today|kal|aaj)\b"
_DOCTOR = re.compile(
    rf"\b(?:dr\.?|doctor)\s+(?!{_NOT_A_NAME})([A-Za-z][A-Za-z.]*(?:\s+(?!{_NOT_A_NAME})[A-Za-z][A-Za-z.]*){{0,3}})",
    re.IGNORECASE)


def appointment_fields(question: str, today: date | None = None) -> dict[str, str]:
    """Appointment details stated in one message. Only what is explicit; anything unclear is asked, never guessed."""
    out: dict[str, str] = {}
    if m := re.search(r"\bUHID\s*(?:is|=|:|no\.?|number)?\s*([A-Za-z0-9/-]{1,25})\b", question, re.IGNORECASE):
        out["UHID"] = m.group(1)
    if m := re.search(r"\b([6-9]\d{9}|\d{10})\b", question):
        out["Mobile"] = m.group(1)
    m = re.search(r"(?:patient(?:\s+name)?|for)\s+(?:is\s+)?([A-Z][a-z]{1,25}(?:\s+[A-Z][a-z]{1,25})?)", question)
    if m and m.group(1).casefold() not in {"appointment", "schedule", "opd", "doctor"}:
        out["Patient Name"] = m.group(1).strip()
    day = today or date.today()
    if m := re.search(r"\b(\d{4}-\d{2}-\d{2}|\d{1,2}[-/]\d{1,2}[-/]\d{4})\b", question):
        out["Appointment Date"] = _normalize_date(m.group(1))
    elif re.search(r"\btomorrow\b", question, re.IGNORECASE):
        out["Appointment Date"] = (day + timedelta(days=1)).isoformat()
    elif re.search(r"\b(?:today|aaj)\b", question, re.IGNORECASE):
        out["Appointment Date"] = day.isoformat()
    if m := _DOCTOR.search(question):
        out["Doctor"] = m.group(1).strip().rstrip(".,")
    return out


def _normalize_date(raw: str) -> str:
    s = raw.strip()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
        return s
    m = re.fullmatch(r"(\d{1,2})[-/](\d{1,2})[-/](\d{4})", s)
    if m:
        dd, mm, yyyy = m.groups()
        return f"{yyyy}-{int(mm):02d}-{int(dd):02d}"
    return s


def _extract_user_fields_regex(text: str) -> dict[str, Any]:
    out: dict[str, Any] = {}
    # Explicit labeled or conversational username/name
    for pat in (
        r"(?:user\s*name|username)\s*(?:is|=|:|-)?\s*([A-Za-z][A-Za-z0-9_.-]{1,35})",
        r"(?:named?|user)\s+(?:is\s+)?([A-Z][A-Za-z0-9_.-]{1,30})",
    ):
        m = re.search(pat, text, re.IGNORECASE)
        if m and m.group(1).casefold() not in {"register", "create", "master", "access", "role", "name"}:
            out["userName"] = m.group(1)
            break

    m_fn = re.search(r"first\s*name\s*(?:is|=|:)?\s*([A-Za-z]{2,40})", text, re.IGNORECASE)
    if m_fn:
        out["firstName"] = m_fn.group(1)
    elif "userName" in out and re.fullmatch(r"[A-Za-z]+", str(out["userName"])):
        out["firstName"] = out["userName"]

    m_mn = re.search(r"middle\s*name\s*(?:is|=|:)?\s*([A-Za-z]{1,40})", text, re.IGNORECASE)
    if m_mn:
        out["middleName"] = m_mn.group(1)

    m_ln = re.search(r"last\s*name\s*(?:is|=|:)?\s*([A-Za-z]{2,40})", text, re.IGNORECASE)
    if m_ln:
        out["lastName"] = m_ln.group(1)

    m_email = re.search(r"\b([A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,})\b", text)
    if m_email:
        out["email"] = m_email.group(1)

    m_phone = re.search(r"\b([6-9]\d{9}|\d{10})\b", text)
    if m_phone:
        out["contact"] = m_phone.group(1)

    m_gender = re.search(r"\b(Male|Female|Other)\b", text, re.IGNORECASE)
    if m_gender:
        out["gender"] = m_gender.group(1).capitalize()

    m_dob = re.search(
        r"(?:dob|date\s*of\s*birth|birth\s*date)?\s*(?:is|=|:)?\s*(\d{4}-\d{2}-\d{2}|\d{1,2}[-/]\d{1,2}[-/]\d{4})",
        text,
        re.IGNORECASE,
    )
    if m_dob:
        out["dob"] = _normalize_date(m_dob.group(1))

    m_emp = re.search(r"(?:employee\s*id|emp\s*id)\s*(?:is|=|:)?\s*([A-Za-z0-9_-]{2,24})", text, re.IGNORECASE)
    if m_emp:
        out["employeeID"] = m_emp.group(1)

    m_addr = re.search(r"address\s*(?:is|=|:)\s*([^,\n;]{4,120})", text, re.IGNORECASE)
    if m_addr:
        out["address"] = m_addr.group(1).strip()

    role_guess = _normalize_module_role(text)
    if role_guess:
        out["requestedRole"] = role_guess

    m_pwd = re.search(r"password\s*(?:is|=|:)?\s*(\S{6,32})", text, re.IGNORECASE)
    if m_pwd:
        out["password"] = m_pwd.group(1).rstrip(".,;")

    return out


def dedupe_name_parts(collected: dict[str, Any]) -> None:
    """Drop a middle name that repeats the first or last name: one word of a name fills only one field.

    The model's extraction and the regex both fill name fields, and the model sometimes repeats the surname as the
    middle name ("Raj vishwakarma" -> Middle "vishwakarma", Last "Vishwakarma").
    """
    middle = collected.get("Middle Name")
    if not isinstance(middle, str) or middle == "__skipped__":
        return
    others = {str(collected.get(k) or "").casefold() for k in ("First Name", "Last Name")}
    if middle.strip().casefold() in others:
        del collected["Middle Name"]


def _extract_patient_fields_regex(text: str) -> dict[str, Any]:
    out: dict[str, Any] = {}
    m_title = re.search(r"\b(?:title\s*(?:is|=|:)?\s*)?(Mr|Mrs|Miss|Ms|Baby|Dr|Master|Mx)\.?\b", text, re.IGNORECASE)
    if m_title:
        val = m_title.group(1).capitalize()
        if val == "Ms":
            val = "Miss"
        out["Title"] = f"{val}." if val in {"Mr", "Mrs", "Dr"} else val

    stop_words = {
        "patient", "registration", "register", "new", "add", "this", "the", "a", "an",
        "and", "their", "his", "her", "whose", "with", "for", "age", "is", "year", "years",
        "yrs", "old", "male", "female", "other", "dob", "mobile", "phone", "skip",
    }
    m_fn = re.search(
        r"(?:(?:add|register|create|fill)(?:\s+(?:a|an|this|the|new))*\s+patient(?:\s+name)?|first\s*name|patient\s*name|name)\s*(?:is|=|:)?(?:\s+(?:mr|mrs|miss|ms|dr|master|baby|mx)\b\.?)?\s+([A-Za-z]{2,40})(?:\s+([A-Za-z]{2,40}))?",
        text,
        re.IGNORECASE,
    )
    if m_fn and m_fn.group(1).casefold() not in stop_words:
        fn = m_fn.group(1)
        out["First Name"] = fn.capitalize() if fn.islower() else fn
        ln = m_fn.group(2)
        if ln and ln.casefold() not in stop_words:
            out["Last Name"] = ln.capitalize() if ln.islower() else ln

    m_gender = re.search(r"\b(Male|Female|Other)\b", text, re.IGNORECASE)
    if m_gender:
        out["Gender"] = m_gender.group(1).capitalize()

    m_age = re.search(r"\b(\d{1,3})\s*(?:yrs?|years?|saal)\b|\bage\s*(?:is|=|:)?\s*(\d{1,3})\b", text, re.IGNORECASE)
    if m_age:
        age_str = m_age.group(1) or m_age.group(2)
        if age_str and 0 <= int(age_str) <= 130:
            out["Age(yrs)"] = str(int(age_str))

    m_dob = re.search(r"(?:dob|date\s*of\s*birth)\s*(?:is|=|:)?\s*(\d{4}-\d{2}-\d{2}|\d{1,2}[-/]\d{1,2}[-/]\d{4})", text, re.IGNORECASE)
    if m_dob:
        out["Dob"] = _normalize_date(m_dob.group(1))
    elif "Age(yrs)" in out and "Dob" not in out:
        try:
            out["Dob"] = calculate_dob_from_age(years=int(out["Age(yrs)"]), months=0, days=0)
        except (ValueError, KeyError, TypeError):
            pass

    if re.search(r"\b(?:un-?married|single)\b", text, re.IGNORECASE):
        out["Marital Status"] = "Un-Married"
    elif re.search(r"\bmarried\b", text, re.IGNORECASE):
        out["Marital Status"] = "Married"

    m_rel = re.search(r"\b(?:relation(?:\s+type)?\s*(?:is|=|:)?\s*)?(Father|Mother|Spouse|Husband|Wife|Son|Daughter|Brother|Sister|Guardian)\b", text, re.IGNORECASE)
    if m_rel:
        out["Relation"] = m_rel.group(1).capitalize()

    m_rname = re.search(r"relative(?:\s+name)?\s*(?:is|=|:)\s*([A-Za-z][A-Za-z ]{1,45})", text, re.IGNORECASE)
    if m_rname:
        out["Relative Name"] = m_rname.group(1).strip().title()

    m_id = re.search(r"\b(Aadhaar(?:\s*Card)?|PAN(?:\s*Card)?|Passport|Voter\s*ID|Driving\s*Licen[cs]e)\b", text, re.IGNORECASE)
    if m_id:
        out["ID Proof Type"] = m_id.group(1)

    m_phone = re.search(r"\b([6-9]\d{9}|\d{10})\b", text)
    if m_phone:
        out["Contact No.(Self)"] = m_phone.group(1)

    m_pin = re.search(r"(?:pincode|pin)\s*(?:is|=|:)?\s*(\d{6})\b|\b(\d{6})\b", text, re.IGNORECASE)
    if m_pin and not m_phone:
        out["Pincode"] = m_pin.group(1) or m_pin.group(2)
    elif m_pin and m_pin.group(1):
        out["Pincode"] = m_pin.group(1)

    m_email = re.search(r"\b([A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,})\b", text)
    if m_email:
        out["Email"] = m_email.group(1)

    m_addr = re.search(r"address\s*(?:is|=|:)\s*([^,\n;]{3,120})", text, re.IGNORECASE)
    if m_addr:
        out["Address"] = m_addr.group(1).strip()

    return out


async def _llm_extract_fields(
    model: ModelGateway | None,
    *,
    question: str,
    workflow: str,
    target_schema: list[str],
    existing: dict[str, Any],
) -> dict[str, Any]:
    if model is None or len(question.strip().split()) <= 2:
        return {}
    prompt = (
        "Extract ONLY explicitly provided form field values from the user message as strict JSON.\n"
        f"Workflow: {workflow}\nAllowed JSON keys: {json.dumps(target_schema)}\n"
        f"Already collected: {json.dumps({k: v for k, v in existing.items() if 'password' not in k.lower()})}\n"
        "Rules: Normalize dates to YYYY-MM-DD, gender to Male/Female/Other, roles like 'parmency' to 'Pharmacy'. "
        "Do NOT guess or invent missing values. Return {} or {\"field\": \"value\"}.\n"
        f"User message: {question}"
    )
    try:
        raw = await model.generate(prompt)
        m = re.search(r"\{.*\}", raw, flags=re.DOTALL)
        if not m:
            return {}
        obj = json.loads(m.group(0))
        if not isinstance(obj, dict):
            return {}
        return {k: v for k, v in obj.items() if k in target_schema and v not in (None, "", [])}
    except (httpx.HTTPError, TimeoutError, ValueError, TypeError, KeyError, RuntimeError):
        return {}


def _bind_expected_user_field(expected: str, question: str, collected: dict[str, Any]) -> None:
    """Capture a concise single-value reply when the agent just asked for one specific mandatory field."""
    raw = question.strip()
    if not raw or not expected:
        return
    if expected == "password" and not collected.get("password") and re.fullmatch(r"\S{6,32}", raw):
        collected["password"] = raw
    elif expected == "firstName" and not collected.get("firstName"):
        words = [w for w in re.findall(r"[A-Za-z]+", raw) if w.casefold() not in {"name", "is", "my", "the"}]
        if 1 <= len(words) <= 3:
            collected["firstName"] = words[0]
            if len(words) >= 2 and not collected.get("lastName"):
                collected["lastName"] = words[-1]
            if not collected.get("userName"):
                collected["userName"] = words[0]
    elif expected == "userName" and not collected.get("userName") and re.fullmatch(r"[A-Za-z][A-Za-z0-9_.-]{1,35}", raw):
        collected["userName"] = raw
    elif expected == "requestedRole" and not collected.get("requestedRole"):
        guess = _normalize_module_role(raw) or (raw if 2 <= len(raw) <= 40 and not re.search(r"[@\d{4}]", raw) else "")
        if guess:
            collected["requestedRole"] = guess
    elif expected == "gender" and not collected.get("gender"):
        gmap = {"m": "Male", "male": "Male", "f": "Female", "female": "Female", "o": "Other", "other": "Other"}
        if raw.casefold() in gmap:
            collected["gender"] = gmap[raw.casefold()]
    elif expected == "contact" and not collected.get("contact"):
        digits = re.sub(r"\D", "", raw)
        if len(digits) == 12 and digits.startswith("91"):
            digits = digits[2:]
        if len(digits) == 10:
            collected["contact"] = digits


def _extract_edit_user_changes(question: str, active_target: str = "") -> tuple[str, dict[str, Any]]:
    """Extract target user lookup + requested field edits (e.g. 'edit user Ritik' / 'update name ritik to RitikVish')."""
    target = active_target
    updates: dict[str, Any] = {}

    m_target = re.search(
        r"\b(?:edit|update|modify|change|rename|activate|deactivate|enable|disable)\s+(?:the\s+)?(?:user|profile|staff|account)\s+(?:named?\s+)?([A-Za-z][A-Za-z0-9_.-]{1,35})\b",
        question,
        re.IGNORECASE,
    )
    if m_target and m_target.group(1).casefold() not in {"to", "name", "details", "status", "email", "contact", "role"}:
        target = m_target.group(1)

    m_rename = re.search(
        r"\b(?:update|change|rename)\s+(?:their|his|her|the)?\s*(?:user\s*name|username|first\s*name|name)\s+(?:of\s+|for\s+)?(?:([A-Za-z][A-Za-z0-9_.-]{1,35})\s+)?to\s+([A-Za-z][A-Za-z0-9_.-]{1,40})\b",
        question,
        re.IGNORECASE,
    )
    if m_rename:
        old_tok, new_tok = m_rename.group(1), m_rename.group(2)
        if old_tok and old_tok.casefold() not in {"their", "his", "her", "name", "username"} and not target:
            target = old_tok
        updates["userName"] = new_tok
        updates["firstName"] = new_tok
    else:
        m_rename2 = re.search(r"\b([A-Za-z][A-Za-z0-9_.-]{1,35})\s+to\s+([A-Za-z][A-Za-z0-9_.-]{1,40})\b", question, re.IGNORECASE)
        if m_rename2 and m_rename2.group(1).casefold() not in {"go", "navigate", "open", "switch", "name", "status", "role"}:
            if not target:
                target = m_rename2.group(1)
            new_tok = m_rename2.group(2)
            if new_tok.casefold() in {"active", "inactive"}:
                updates["isActive"] = 1 if new_tok.casefold() == "active" else 0
            else:
                updates["userName"] = new_tok
                updates["firstName"] = new_tok

    if re.search(r"\b(?:deactivate|disable|make\s+inactive|set\s+(?:status\s+)?inactive)\b", question, re.IGNORECASE):
        updates["isActive"] = 0
    elif re.search(r"\b(?:activate|enable|make\s+active|set\s+(?:status\s+)?active)\b", question, re.IGNORECASE):
        updates["isActive"] = 1

    rx = _extract_user_fields_regex(question)
    for k in ("email", "contact", "dob", "gender", "address", "employeeID", "password", "requestedRole"):
        if k in rx and rx[k] not in (None, ""):
            updates[k] = rx[k]
    if "firstName" in rx and not updates.get("firstName") and re.search(r"\bfirst\s*name\b", question, re.IGNORECASE):
        updates["firstName"] = rx["firstName"]
    if "lastName" in rx:
        updates["lastName"] = rx["lastName"]
    return target, updates


async def _synthesise_agentic_workflow_reply(
    model: ModelGateway | None,
    *,
    question: str,
    language: Language,
    workflow_label: str,
    step_heading: str,
    analysis_facts: list[str],
    filled_items: dict[str, Any],
    next_prompt: str,
    available_options: list[str],
    proactive_tips: list[str],
    fallback_answer: str,
    ready_to_confirm: bool = False,
) -> str:
    """Use live LLM reasoning to craft an analytical, proactive copilot reply grounded in verified facts."""
    if model is None:
        return fallback_answer
    # Skip extra LLM call on unit-test FakeLlm mocks whose responses are scripted JSON turns
    if type(model).__name__ == "FakeLlm":
        return fallback_answer
    lang_label = "everyday conversational Hinglish (easy Hindi+English in Latin script)" if language == "hinglish" else "clear, helpful everyday English"
    prompt = (
        f"You are an intelligent, proactive HIS Platform AI Copilot responding in {lang_label}.\n"
        f"Current workflow: {workflow_label} ({step_heading})\n"
        f"Staff message: {question}\n"
        f"What you verified in live HIS / on screen: {json.dumps(analysis_facts, ensure_ascii=False)}\n"
        f"Already filled on form: {json.dumps(filled_items, ensure_ascii=False)}\n"
        f"Next single input needed (if any): {next_prompt}\n"
        f"Live dropdown options: {json.dumps(available_options, ensure_ascii=False)}\n"
        f"Proactive insights / suggestions: {json.dumps(proactive_tips, ensure_ascii=False)}\n"
        f"Ready for Confirm & Execute right now?: {ready_to_confirm}\n\n"
        "Instructions:\n"
        "- Do NOT sound like a canned template. Analyze what just happened, mention live DB/screen checks briefly, "
        "show the filled values clearly in short bullets, ask ONLY the next question naturally with its options, "
        "and include 1 helpful proactive tip or suggestion.\n"
        "- Preserve the short heading if provided, NEVER use LaTeX ($/$$) or internal code names, NEVER invent facts.\n"
        "- Output clean Markdown directly (NO JSON wrapper)."
    )
    try:
        raw = await model.generate(prompt)
        cleaned = raw.strip()
        if not cleaned or cleaned.startswith("{"):
            return fallback_answer
        if len(cleaned) < 25:
            return fallback_answer
        return cleaned
    except (httpx.HTTPError, TimeoutError, ValueError, TypeError, KeyError, RuntimeError):
        return fallback_answer


def _looks_like_side_question_or_switch(question: str, active_state: dict[str, Any]) -> bool:
    """Detect when the user is asking an analytical/general question instead of answering the current form step."""
    q = question.strip()
    if not q:
        return False
    if SKIP_STEP_RE.match(q) or FIELD_HELP_IN_WF_RE.search(q) or CANCEL_WORKFLOW_RE.match(q):
        return False
    if guided_form.asks_about_expected_field(q, active_state):
        return False
    if re.match(r"^(?:save(?:\s*/\s*confirm(?:\s+now)?)?|confirm(?:\s+now)?|ready to save)$", q, re.IGNORECASE):
        return False
    wf = str(active_state.get("workflow") or "")
    collected = active_state.get("collectedFields") or {}
    expected = str(collected.get("__expectedField") or "")
    # Questions or investigative/analytical queries shouldn't be trapped by a step-by-step form state machine
    if "?" in q and len(q.split()) >= 3:
        return True
    if re.match(r"^(?:what|why|how|which|who|where|suggest|analyze|analyse|check|list|show|compare|tell me|can you)\b", q, re.IGNORECASE) and not (
        expected in {"requestedRole", "Title", "Gender"} and len(q.split()) <= 2
    ):
        return True
    return bool(wf == "create_user_and_access" and expected == "password" and len(q.split()) >= 2)


# A form request that points at details already given in the chat ("fill all above details", "add this").
_BACK_REFERENCE_RE = re.compile(
    r"\b(?:above|upar|earlier|previous|these|those|this|it|same|wahi|ye|yeh)\b|\ball\s+(?:the\s+)?(?:details?|data)\b",
    re.IGNORECASE,
)
_CARRY_HISTORY_MESSAGES = 16  # user + assistant messages, so about the last 8 things the user typed


# "How do I register a patient?" asks for guidance, not for a registration.
_HOW_TO_QUESTION_RE = re.compile(
    r"^\s*(?:how|what|why|where|when|which|can|explain|steps?)\b|\b(?:kaise|kya hota|samjhao|batao kaise)\b",
    re.IGNORECASE,
)


def requires_guided_form(question: str) -> bool:
    """True when the request starts patient registration, which must use the deterministic guided form.

    Mandatory fields (title, gender, mobile, state/district/city) are collected step by step and resolved
    against HIS masters, so even a tool-calling model cannot skip, guess or invent a value.
    """
    norm_q = normalize_his_typos(question)
    if "training" in norm_q.casefold() or _HOW_TO_QUESTION_RE.search(norm_q):
        return False
    if ROLE_WORKFLOW_RE.search(norm_q) or USER_EDIT_RE.search(norm_q) or USER_WORKFLOW_RE.search(norm_q):
        return False
    return bool(PATIENT_WORKFLOW_RE.search(norm_q))


def resumes_cancelled_form(question: str, cancelled_route: str | None, current_route: str | None,
                           ui_context: dict[str, Any] | None) -> bool:
    """True when a message brings back the form the user cancelled in this chat.

    Either the resume words ("Resume form", "continue") or a value for one of that open screen's fields
    ("add drug licence is 40G"), which after a cancel otherwise reached the model and was never filled.
    """
    if not cancelled_route:
        return False
    text = normalize_his_typos(question).strip()
    if guided_form.CONTINUE_RE.match(text):
        return True
    return cancelled_route == current_route and bool(
        guided_form.parse_labelled_values(text, guided_form.screen_fields(ui_context)))


def starts_guided_form(
    question: str,
    current_route: str | None,
    ui_context: dict[str, Any] | None,
    authorized_routes: dict[str, Any],
) -> bool:
    """True for patient registration and for "add / create <screen>" or "fill this form" on any other screen."""
    if requires_guided_form(question):
        return True
    norm_q = normalize_his_typos(question)
    if is_user_edit(norm_q) or any(rx.search(norm_q) for rx in (ROLE_WORKFLOW_RE, USER_WORKFLOW_RE,
                                                              APPOINTMENT_WORKFLOW_RE)):
        return False
    return guided_form.detect_form_target(norm_q, current_route, ui_context, authorized_routes) is not None


async def handle_interactive_workflow(
    *,
    question: str,
    language: Language,
    scope: ResolvedScope,
    scope_key: str,
    conv_id: str | None,
    ui_context: dict[str, Any] | None,
    store: WorkspaceStore,
    mcp: EnterpriseMcpRegistry,
    model: ModelGateway | None,
    intent: str,
    rag: Any = None,
    current_route: str | None = None,
    vendor_context: bool = False,
) -> WorkflowOutcome:
    """Detect or continue a multi-turn HITL UI + HIS execution workflow without trapping users."""
    norm_q = normalize_his_typos(question)
    active_state = store.get_workflow_state(conv_id, scope_key) if conv_id else None

    if active_state and CANCEL_WORKFLOW_RE.match(norm_q.strip()):
        # A screen form is kept as cancelled, not deleted: "Resume form" carries on where it stopped (owner's chat
        # 2026-12-10). The dedicated workflows read every message as a step answer, so they are still cleared.
        resumable = active_state.get("workflow") == guided_form.WORKFLOW
        if conv_id:
            if resumable:
                store.cancel_workflow_state(conv_id, scope_key)
            else:
                store.clear_workflow_state(conv_id, scope_key)
        if not resumable:
            msg = ("Workflow cancel kar diya gaya hai. Ab aap naya task ya sawaal poochh sakte hain."
                   if language == "hinglish" else
                   "Current interactive workflow has been cancelled. Let me know what you'd like to do next.")
            return WorkflowOutcome(handled=True, answer=msg, ui_actions=[], follow_ups=[])
        msg = (
            "Form cancel kar diya. Jo bhara tha woh yaad hai: wapas shuru karne ke liye **Resume form** likhein."
            if language == "hinglish"
            else "Cancelled. I've kept what you filled: say **Resume form** to carry on where you stopped."
        )
        return WorkflowOutcome(handled=True, answer=msg, ui_actions=[], follow_ups=["Resume form"])

    # "What fields are mandatory there?" about the form being filled: answered from the screen or its HIS rules,
    # never by the model guessing (QA 2026-12-09). The form's state is left as it is.
    if (active_state and active_state.get("workflow") == guided_form.WORKFLOW and active_state.get("targetRoute")
            and guided_form.ASKS_REQUIRED_FIELDS_RE.search(norm_q)):
        route = str(active_state["targetRoute"])
        title = str((active_state.get("collectedFields") or {}).get("__title") or route)
        answer = guided_form.required_fields_answer(
            guided_form.FormTarget(route, title), ui_context if current_route == route else None,
            mcp.screen_guides.get(route), language)
        return WorkflowOutcome(handled=True, answer=answer, ui_actions=[], follow_ups=["Continue", "Cancel workflow"],
                               suggested_routes=[route])

    # Form controls (Save / Skip / Confirm) belong to the open workflow even if they also read like training words.
    is_form_control = bool(active_state and (SKIP_STEP_RE.match(norm_q.strip()) or re.match(
        r"^(?:save(?:\s*/\s*confirm(?:\s+now)?)?|confirm(?:\s+now)?|ready to save|confirm\s*&\s*save|finish now)[.!]?$",
        norm_q.strip(), re.IGNORECASE)))
    # "add new vendor X ... gst 09..." reads as a GST calculation to the intent check; "add new" is a form request.
    is_add_request = bool(re.match(r"^\s*(?:please\s+)?add\s+new\b", norm_q, re.IGNORECASE))
    if intent in ("access_diagnostics", "calculation", "training") and not is_form_control and not is_add_request:
        return WorkflowOutcome(handled=False)

    workflow: str | None = None
    form_target: guided_form.FormTarget | None = None
    if ROLE_WORKFLOW_RE.search(norm_q) and "training" not in norm_q.casefold():
        workflow = "create_role"
    elif is_user_edit(norm_q, vendor_context=vendor_context):
        workflow = "edit_user"
    elif USER_WORKFLOW_RE.search(norm_q):
        workflow = "create_user_and_access"
    elif PATIENT_WORKFLOW_RE.search(norm_q) and "training" not in norm_q.casefold():
        workflow = "patient_registration"
    elif APPOINTMENT_WORKFLOW_RE.search(norm_q):
        workflow = "opd_appointment"
    elif (not active_state or len(norm_q.split()) > 3) and (
            form_target := guided_form.detect_form_target(norm_q, current_route, ui_context, scope.authorized_routes)):
        workflow = guided_form.WORKFLOW
    elif active_state and intent not in ("access_diagnostics", "calculation"):
        # A screen form whose screen is not open yet has no field to answer: it waits for "continue" (or for
        # the user to arrive on the screen) and lets every other message through (QA 2026-12-09).
        waiting_for_screen = (active_state.get("workflow") == guided_form.WORKFLOW
                              and active_state.get("targetRoute") != current_route)
        if re.match(r"^(?:continue|resume)\b", norm_q.strip(), re.IGNORECASE):
            workflow = str(active_state["workflow"])
        elif waiting_for_screen:
            pass
        elif not _looks_like_side_question_or_switch(norm_q, active_state):
            unrelated = re.search(
                r"\b(?:expir\w*|pharmacy\s+stock|dashboard|admit\s+hue|formula\s+master|staff\s+chat|training\s+mode|insurance\s+claim|stock\s+receiv\w*|billing|pending\s+dues)\b",
                norm_q,
                re.IGNORECASE,
            )
            if not unrelated:
                workflow = str(active_state["workflow"])

    if workflow is None:
        return WorkflowOutcome(handled=False)
    if workflow == guided_form.WORKFLOW:
        same_flow = bool(active_state and active_state.get("workflow") == guided_form.WORKFLOW)
        target = form_target
        if target is None and same_flow and active_state:
            route = str(active_state.get("targetRoute") or "")
            title = str((active_state.get("collectedFields") or {}).get("__title") or route)
            target = guided_form.FormTarget(route, title)
        if target is None:
            return WorkflowOutcome(handled=False)
        continuing = same_flow and active_state is not None and active_state.get("targetRoute") == target.route
        carried = ""
        if not continuing and conv_id and _BACK_REFERENCE_RE.search(norm_q):
            # "fill all above details": the values were typed earlier in this chat (owner's vendor chat, 2026-12-09).
            carried = "\n".join(
                str(m["content"]) for m in store.get_history(conv_id, scope_key, limit=_CARRY_HISTORY_MESSAGES)
                if m.get("role") == "user")
        return await _run_guided_form(
            question=norm_q,
            language=language,
            scope=scope,
            scope_key=scope_key,
            conv_id=conv_id,
            target=target,
            current_route=current_route,
            ui_context=ui_context,
            active=(active_state or {}).get("collectedFields") if continuing else None,
            store=store,
            model=model,
            screen_guides=mcp.screen_guides,
            carried_text=carried,
        )

    if workflow == "create_role":
        return await _run_role_workflow(
            question=norm_q,
            language=language,
            scope=scope,
            scope_key=scope_key,
            conv_id=conv_id,
            paused_state=active_state if active_state and active_state.get("workflow") != "create_role" else None,
            store=store,
            mcp=mcp,
            model=model,
        )
    if workflow == "edit_user":
        return await _run_edit_user_workflow(
            question=norm_q,
            language=language,
            scope=scope,
            scope_key=scope_key,
            conv_id=conv_id,
            active_state=active_state if active_state and active_state.get("workflow") == "edit_user" else None,
            store=store,
            mcp=mcp,
        )
    if workflow == "create_user_and_access":
        return await _run_user_workflow(
            question=norm_q,
            language=language,
            scope=scope,
            scope_key=scope_key,
            conv_id=conv_id,
            ui_context=ui_context,
            active_state=active_state if active_state and active_state.get("workflow") == "create_user_and_access" else None,
            store=store,
            mcp=mcp,
            model=model,
        )
    if workflow == "patient_registration":
        return await _run_patient_workflow(
            question=norm_q,
            language=language,
            scope=scope,
            scope_key=scope_key,
            conv_id=conv_id,
            ui_context=ui_context,
            active_state=active_state if active_state and active_state.get("workflow") == "patient_registration" else None,
            store=store,
            mcp=mcp,
            model=model,
            rag=rag,
        )
    if workflow == "opd_appointment":
        return await _run_appointment_workflow(
            question=norm_q,
            language=language,
            scope=scope,
            scope_key=scope_key,
            conv_id=conv_id,
            active_state=active_state if active_state and active_state.get("workflow") == "opd_appointment" else None,
            store=store,
            mcp=mcp,
        )
    return WorkflowOutcome(handled=False)


async def _run_guided_form(
    *,
    question: str,
    language: Language,
    scope: ResolvedScope,
    scope_key: str,
    conv_id: str | None,
    target: guided_form.FormTarget,
    current_route: str | None,
    ui_context: dict[str, Any] | None,
    active: dict[str, Any] | None,
    store: WorkspaceStore,
    model: ModelGateway | None,
    screen_guides: Mapping[str, Mapping[str, Any]],
    carried_text: str = "",
) -> WorkflowOutcome:
    """Guided filling for any authorised screen; see ``guided_form``. Values are only filled, never saved.

    ``carried_text`` holds the user's earlier messages in this chat when the request points back at them
    ("fill all above details"); their values are read like values typed in the request itself.
    """
    if target.route and target.route not in scope.authorized_routes:
        return WorkflowOutcome(handled=True, answer=f"Your HIS role cannot open `/{target.route}`.", outcome="denied")
    extracted: dict[str, Any] = {}
    fields = guided_form.screen_fields(ui_context) if current_route == target.route else []
    request = f"{carried_text}\n{question}" if carried_text and not active else question
    source = str((active or {}).get("__initialText") or ("" if active else request))
    if fields and source and guided_form.carries_values(source, target.title or target.route):
        # The private model only reads values the user typed in this chat; every value is validated after.
        extracted = await _llm_extract_fields(
            model, question=source, workflow=target.title or target.route,
            target_schema=[f.label for f in fields], existing={},
        )
        extracted = {**guided_form.parse_labelled_values(source, fields), **extracted}
    guide = screen_guides.get(target.route) or {}
    turn = guided_form.advance(
        # While the screen is still opening, the request (with any earlier values) is kept for when it opens.
        question=question if fields else request, language=language, target=target, current_route=current_route,
        ui_context=ui_context, active=active, extracted=extracted,
        # The screen's own HIS validation rules, so a value HIS would reject is caught while it is being asked.
        field_rules=guided_form.rules_for_fields(guide.get("rules"), fields),
    )
    if conv_id:
        if turn.state is None:
            store.clear_workflow_state(conv_id, scope_key)
        else:
            store.save_workflow_state(
                conv_id, scope_key, workflow=guided_form.WORKFLOW, target_route=target.route,
                collected_fields=turn.state, missing_fields=turn.missing, stage=turn.stage,
            )
    return WorkflowOutcome(
        handled=True,
        answer=turn.answer,
        ui_actions=sanitize_ui_actions(turn.ui_actions, set(scope.authorized_routes)),
        task_state=turn.task_state,
        follow_ups=turn.follow_ups,
        suggested_routes=[target.route] if target.route else [],
    )


async def _run_role_workflow(
    *,
    question: str,
    language: Language,
    scope: ResolvedScope,
    scope_key: str,
    conv_id: str | None,
    paused_state: dict[str, Any] | None,
    store: WorkspaceStore,
    mcp: EnterpriseMcpRegistry,
    model: ModelGateway | None,
) -> WorkflowOutcome:
    if "role-master" not in scope.authorized_routes:
        return WorkflowOutcome(
            handled=True,
            answer="Your current HIS role does not have access to Role Master (`/role-master`).",
            outcome="denied",
        )
    m_role = re.search(
        r"(?:add|create|make|new)\s+(?:a\s+|an\s+|new\s+)?role\s+(?:named?\s+|called\s+)?([A-Za-z0-9][A-Za-z0-9 &/_-]{1,40})",
        question,
        re.IGNORECASE,
    )
    role_name = m_role.group(1).strip().rstrip(".,") if m_role else ""

    tools_used: list[dict[str, Any]] = []
    res = await mcp.execute_read_or_calc("list_roles_and_users", {"search": role_name}, scope)
    tools_used.append({"tool": "list_roles_and_users", "arguments": {"search": role_name}, "result": res})
    roles = ((res.get("data") or {}).get("roles") or []) if res.get("ok") else []

    existing = (
        next((r for r in roles if role_name and role_name.casefold() == str(r.get("roleName") or "").strip().casefold()), None)
        or next((r for r in roles if role_name and role_name.casefold() in str(r.get("roleName") or "").strip().casefold()), None)
    )
    paused_user = str(((paused_state or {}).get("collectedFields") or {}).get("userName") or "")

    if not role_name:
        role_list = ", ".join(str(r.get("roleName")) for r in roles[:10] if r.get("roleName"))
        return WorkflowOutcome(
            handled=True,
            answer=(
                "### Role Master (`/role-master`)\n"
                "What **Role Name** would you like to add or check?\n\n"
                + (f"- **Existing Active Roles ({len(roles)}):** {role_list}\n" if role_list else "")
                + (f"- *Note:* Your draft for user `{paused_user}` is still paused." if paused_user else "")
            ),
            ui_actions=sanitize_ui_actions([{"type": "navigate", "route": "role-master", "title": "Role Master"}], set(scope.authorized_routes)),
            tools_used=tools_used,
            suggested_routes=["role-master"],
            follow_ups=["Add role AT Technician", "Add role Pharmacist", "Continue previous task"] if paused_user else ["Add role AT Technician"],
        )

    if existing:
        ex_name = str(existing.get("roleName"))
        ex_id = existing.get("roleId")
        return WorkflowOutcome(
            handled=True,
            answer=(
                f"### Role Already Exists: `{ex_name}` (ID `{ex_id}`)\n"
                f"I checked live Role Master and `{ex_name}` is already active in HIS.\n\n"
                + (f"- Since you were setting up user **{paused_user}**, say **Continue `{paused_user}`** or assign `{ex_name}` in User Authorization." if paused_user else "- You can map permissions for it in **User Authorization** (`/user-authorization`).")
            ),
            ui_actions=sanitize_ui_actions([{"type": "navigate", "route": "role-master", "title": "Role Master"}], set(scope.authorized_routes)),
            tools_used=tools_used,
            suggested_routes=["role-master", "user-authorization"],
            follow_ups=[f"Continue {paused_user}"] if paused_user else ["Open User Authorization"],
        )

    preview = store.create_approval_preview(
        scope_key=scope_key,
        branch_id=scope.branch_id,
        role_id=scope.role_id,
        tool_name="create_his_role",
        arguments={"roleId": 0, "roleName": role_name, "isActive": 1},
        summary=f"Create new HIS security role '{role_name}' (Active) in Role Master.",
        risk="high",
    )
    ui_actions = sanitize_ui_actions([
        {"type": "navigate", "route": "role-master", "title": "Role Master"},
        {"type": "click_button", "label": "Add Role"},
        {"type": "fill_fields", "fields": {"roleName": role_name, "isActive": "Active"}},
    ], set(scope.authorized_routes))
    role_sample = ", ".join(str(r.get("roleName")) for r in roles[:6] if r.get("roleName"))
    fallback_ans = (
        f"### Create Role: `{role_name}`\n"
        f"- **Checked Role Master:** `{role_name}` is not in your existing active roles ({role_sample or 'loaded live'}).\n"
        f"- **Prepared on screen:** I opened **Role Master** (`/role-master`), opened **Add Role**, and filled **Role Name = `{role_name}`** (`Active`).\n"
        f"- **Next:** Click **Confirm & Execute** below to save `{role_name}` (or pick a custom Role Icon directly in the drawer and click Create).\n"
        + (f"- *Proactive tip:* Your draft for user `{paused_user}` is preserved — after confirming, reply `Continue {paused_user}` to finish!" if paused_user else "")
    )
    answer = await _synthesise_agentic_workflow_reply(
        model,
        question=question,
        language=language,
        workflow_label="Role Master Creation",
        step_heading=f"Create Role: {role_name}",
        analysis_facts=[
            f"Checked live Role Master in GWT_HIS_API: '{role_name}' does not exist yet.",
            f"Existing active roles: {role_sample}",
            f"Opened /role-master -> Add Role and pre-filled roleName='{role_name}', isActive='Active'.",
        ],
        filled_items={"Role Name": role_name, "Status": "Active"},
        next_prompt="Review the preview and click Confirm & Execute (or pick an icon in the drawer).",
        available_options=[],
        proactive_tips=(
            [f"Remind staff that paused user draft '{paused_user}' can be resumed right after creating this role.", "Suggest mapping screen permissions in User Authorization after saving."]
            if paused_user
            else ["Suggest mapping screen/menu permissions for this role in User Authorization once created."]
        ),
        fallback_answer=fallback_ans,
        ready_to_confirm=True,
    )
    return WorkflowOutcome(
        handled=True,
        answer=answer,
        ui_actions=ui_actions,
        approval_preview=preview,
        tools_used=tools_used,
        suggested_routes=["role-master", "user-authorization"],
        follow_ups=[f"Continue {paused_user}"] if paused_user else ["Open User Authorization"],
    )


async def _run_edit_user_workflow(
    *,
    question: str,
    language: Language,
    scope: ResolvedScope,
    scope_key: str,
    conv_id: str | None,
    active_state: dict[str, Any] | None,
    store: WorkspaceStore,
    mcp: EnterpriseMcpRegistry,
) -> WorkflowOutcome:
    if "user-master" not in scope.authorized_routes:
        return WorkflowOutcome(
            handled=True,
            answer=(
                "Aapke current HIS role mein User Master edit karne ka access nahi hai."
                if language == "hinglish"
                else "Your current HIS role does not have permission to edit users in User Master."
            ),
            outcome="denied",
        )

    prev = dict((active_state or {}).get("collectedFields") or {})
    prev_target = str(prev.get("targetUserName") or "")
    target_lookup, new_updates = _extract_edit_user_changes(question, active_target=prev_target)

    tools_used: list[dict[str, Any]] = []
    res = await mcp.execute_read_or_calc("list_roles_and_users", {"search": target_lookup}, scope)
    tools_used.append({"tool": "list_roles_and_users", "arguments": {"search": target_lookup}, "result": res})
    masters = res.get("data") or {} if res.get("ok") else {}
    users = masters.get("users") or []
    roles = masters.get("roles") or []

    matched_user = None
    if prev.get("targetUserId"):
        matched_user = next((u for u in users if int(u.get("userId") or u.get("id") or 0) == int(prev["targetUserId"])), None)
    if matched_user is None and target_lookup:
        tlow = target_lookup.casefold()
        matched_user = (
            next((u for u in users if str(u.get("userName") or "").casefold() == tlow), None)
            or next((u for u in users if str(u.get("firstName") or "").casefold() == tlow), None)
            or (users[0] if users else None)
        )

    if matched_user is None or not (matched_user.get("userId") or matched_user.get("id")):
        sample_users = ", ".join(str(u.get("userName")) for u in users[:6] if u.get("userName"))
        return WorkflowOutcome(
            handled=True,
            answer=(
                f"User Master mein `{target_lookup or 'requested user'}` nahi mila. Kripya sahi User Name batayein."
                + (f"\nAvailable users: {sample_users}" if sample_users else "")
                if language == "hinglish"
                else f"I couldn't find user `{target_lookup or 'that user'}` in User Master. Please share their exact User Name."
                + (f"\nAvailable users: {sample_users}" if sample_users else "")
            ),
            tools_used=tools_used,
            ui_actions=sanitize_ui_actions([{"type": "navigate", "route": "user-master", "title": "User Master"}], set(scope.authorized_routes)),
            suggested_routes=["user-master"],
        )

    uid = int(matched_user.get("userId") or matched_user.get("id") or 0)
    uname = str(matched_user.get("userName") or target_lookup)
    full_name = str(matched_user.get("fullName") or uname)

    merged = dict(prev)
    merged["targetUserId"] = uid
    merged["targetUserName"] = uname
    for k, v in new_updates.items():
        if v not in (None, ""):
            merged[k] = v

    # Map changes to User Master Edit drawer controls
    dom_fields: dict[str, str] = {}
    for k in ("firstName", "lastName", "userName", "email", "contact", "dob", "gender", "address", "employeeID"):
        if merged.get(k):
            dom_fields[k] = str(merged[k])
    if "isActive" in merged:
        dom_fields["isActive"] = "Active" if int(merged["isActive"]) == 1 else "Inactive"

    # Build live UI automation: open User Master -> search user -> click Edit row button -> fill requested edits
    raw_actions: list[dict[str, Any]] = [
        {"type": "navigate", "route": "user-master", "title": "User Master"},
        {"type": "search_list", "query": uname},
        {"type": "click_row_action", "match": uname, "label": "Edit"},
    ]
    if dom_fields:
        raw_actions.append({"type": "fill_fields", "fields": dom_fields})
    ui_actions = sanitize_ui_actions(raw_actions, set(scope.authorized_routes))

    safe_state = {k: v for k, v in merged.items() if "password" not in k.casefold()}
    changed_summary = {
        k: v for k, v in safe_state.items() if k not in ("targetUserId", "targetUserName")
    }
    approval_preview = None
    follow_ups = ["Cancel workflow"]

    # Case 1: Role change -> User Authorization HITL preview
    if merged.get("requestedRole") and roles and "user-authorization" in scope.authorized_routes:
        req_role = str(merged["requestedRole"])
        matched_role = next((r for r in roles if req_role.casefold() in str(r.get("roleName") or "").casefold()), None)
        if matched_role:
            approval_preview = store.create_approval_preview(
                scope_key=scope_key,
                branch_id=scope.branch_id,
                role_id=scope.role_id,
                tool_name="assign_user_role_and_access",
                arguments={"userId": uid, "roleId": int(matched_role["roleId"]), "userName": uname, "roleName": matched_role["roleName"]},
                summary=f"Assign role '{matched_role['roleName']}' to user '{uname}' on Branch {scope.branch_id}.",
                risk="high",
            )
    # Case 2: Status-only change -> PATCH /Admin/UpdateUserMasterStatus HITL preview
    elif list(changed_summary.keys()) == ["isActive"]:
        new_status_val = int(merged["isActive"])
        new_status_lbl = "Active" if new_status_val == 1 else "Inactive"
        approval_preview = store.create_approval_preview(
            scope_key=scope_key,
            branch_id=scope.branch_id,
            role_id=scope.role_id,
            tool_name="update_user_status",
            arguments={"userId": uid, "userName": uname, "isActive": new_status_val},
            summary=f"Set HIS user '{uname}' status to {new_status_lbl}.",
            risk="high",
        )
    # Case 3: Profile fields updated + password provided -> update_his_user HITL preview
    elif changed_summary and merged.get("password"):
        args: dict[str, Any] = {"userId": uid, "password": str(merged["password"])}
        for k in ("firstName", "lastName", "userName", "email", "contact", "dob", "gender", "isActive"):
            if k in merged:
                args[k] = merged[k]
        approval_preview = store.create_approval_preview(
            scope_key=scope_key,
            branch_id=scope.branch_id,
            role_id=scope.role_id,
            tool_name="update_his_user",
            arguments=args,
            summary=f"Save profile updates for HIS user '{uname}' (ID {uid}).",
            risk="high",
        )
        approval_preview["arguments"] = {
            k: ("********" if "password" in k.casefold() else v)
            for k, v in approval_preview["arguments"].items()
        }

    if conv_id:
        store.save_workflow_state(
            conv_id,
            scope_key,
            workflow="edit_user",
            target_route="user-master",
            collected_fields=safe_state,
            missing_fields=[] if (approval_preview or not changed_summary) else ["Review on form or confirm password"],
            stage="awaiting_confirmation" if approval_preview else "editing_user",
        )

    friendly_map = {
        "firstName": "First Name",
        "lastName": "Last Name",
        "userName": "User Name",
        "email": "Email",
        "contact": "Contact Number",
        "dob": "Date of Birth",
        "gender": "Gender",
        "isActive": "Status",
        "requestedRole": "Role Access",
    }
    if approval_preview:
        answer = (
            f"### Edit User `{uname}` — Confirm Changes\n"
            f"Maine User Master par **{full_name}** ka Edit drawer open karke updates apply kar diye hain. "
            f"Niche **Confirm & Execute** par click karein taaki change save ho jaye."
            if language == "hinglish"
            else f"### Edit User `{uname}` — Ready to Save\n"
                 f"I opened **Update Existing User** for **{full_name}** and applied your changes on screen. Click **Confirm & Execute** below to save in HIS."
        )
        follow_ups = ["Confirm & Execute", "Cancel workflow"]
    elif changed_summary:
        edit_lines = "\n".join(f"- **{friendly_map.get(k, k)}:** {('Active' if int(v) == 1 else 'Inactive') if k == 'isActive' else v}" for k, v in changed_summary.items())
        answer = (
            f"### Edit User `{uname}` — Changes Filled on Screen\n"
            f"Maine **User Master** par **{full_name}** ka **Edit** drawer open karke ye changes bhar diye hain:\n\n"
            f"{edit_lines}\n\n"
            f"Ab form par **Update User** button click karke save karein *(ya yahan apna confirmation Password likhein taaki main **Confirm & Execute** se save kar doon)*."
            if language == "hinglish"
            else f"### Edit User `{uname}` — Changes Applied on Form\n"
                 f"I opened **Edit** for **{full_name}** in User Master and filled your requested changes live:\n\n"
                 f"{edit_lines}\n\n"
                 f"Click **Update User** on the open drawer to save immediately *(or reply with a confirmation password if you want me to save via Confirm & Execute)*."
        )
    else:
        answer = (
            f"### Editing User: {full_name} (`{uname}`)\n"
            f"Maine **User Master** par **{full_name}** ka **Update Existing User** drawer open kar diya hai.\n\n"
            f"Aap kya badalna chahte hain? *(jaise: Name/Username badalna, Email/Contact update karna, ya Active/Inactive karna)*"
            if language == "hinglish"
            else f"### Editing User: {full_name} (`{uname}`)\n"
                 f"I opened the **Update Existing User** drawer for **{full_name}** in User Master.\n\n"
                 f"What would you like to change? *(for example: update Name / Username, change Email / Contact, or set Active / Inactive)*"
        )
        follow_ups = [f"Set status of {uname} inactive", "Cancel workflow"]

    return WorkflowOutcome(
        handled=True,
        answer=answer,
        ui_actions=ui_actions,
        task_state={
            "workflow": "edit_user",
            "targetRoute": "user-master",
            "collectedFields": safe_state,
            "missingRequiredFields": ["What would you like to change?"] if not changed_summary else [],
            "readyToSubmit": bool(approval_preview),
            "stage": "awaiting_confirmation" if approval_preview else "editing_user",
        },
        approval_preview=approval_preview,
        tools_used=tools_used,
        follow_ups=follow_ups,
        suggested_routes=["user-master", "user-authorization"],
    )


async def _run_user_workflow(
    *,
    question: str,
    language: Language,
    scope: ResolvedScope,
    scope_key: str,
    conv_id: str | None,
    ui_context: dict[str, Any] | None = None,
    active_state: dict[str, Any] | None,
    store: WorkspaceStore,
    mcp: EnterpriseMcpRegistry,
    model: ModelGateway | None,
) -> WorkflowOutcome:
    has_user_master = "user-master" in scope.authorized_routes
    has_user_auth = "user-authorization" in scope.authorized_routes
    if not (has_user_master or has_user_auth):
        msg = (
            "Aapke current HIS role mein `/user-master` ya `/user-authorization` ka access nahi hai. Admin se User Master / Authorization permission assign karwayein."
            if language == "hinglish"
            else "Your current HIS role does not have access to User Master (`/user-master`) or User Authorization (`/user-authorization`)."
        )
        return WorkflowOutcome(handled=True, answer=msg, outcome="denied")

    collected: dict[str, Any] = dict((active_state or {}).get("collectedFields") or {})
    expected_before = str(collected.pop("__expectedField", "") or "")
    regex_extracted = _extract_user_fields_regex(question)
    llm_extracted = await _llm_extract_fields(
        model,
        question=question,
        workflow="Create HIS User & Grant Module/Role Access",
        target_schema=[
            "userName", "firstName", "middleName", "lastName", "gender",
            "dob", "email", "contact", "address", "employeeID", "requestedRole", "department",
        ],
        existing=collected,
    )
    for src in (llm_extracted, regex_extracted):
        for k, v in src.items():
            if v not in (None, "", []):
                collected[k] = v
    if active_state and expected_before:
        _bind_expected_user_field(expected_before, question, collected)

    # Query live HIS roles, departments & users via RBAC MCP tool
    tools_used: list[dict[str, Any]] = []
    masters: dict[str, Any] = {}
    res = await mcp.execute_read_or_calc("list_roles_and_users", {"search": str(collected.get("userName") or "")}, scope)
    tools_used.append({"tool": "list_roles_and_users", "arguments": {"search": str(collected.get("userName") or "")}, "result": res})
    if res.get("ok"):
        masters = res.get("data") or {}

    roles = masters.get("roles") or []
    users = masters.get("users") or []

    # Match requestedRole -> exact live HIS roleId/roleName (e.g., Pharmacy -> roleId=5)
    req_role = str(collected.get("requestedRole") or "")
    matched_role = None
    if req_role and roles:
        matched_role = next(
            (r for r in roles if req_role.casefold() in str(r.get("roleName") or "").casefold()),
            None,
        )
        if matched_role:
            collected["userRoleId"] = int(matched_role["roleId"])
            collected["userRole"] = str(matched_role["roleName"]).strip()
        elif not collected.get("userRole"):
            collected["userRole"] = req_role

    # Check if userName already exists in GWT_HIS_API
    uname = str(collected.get("userName") or "").strip()
    existing_user = next((u for u in users if str(u.get("userName") or "").casefold() == uname.casefold()), None) if uname else None

    # Case A: Existing user -> User Authorization role assignment
    if existing_user and matched_role and has_user_auth:
        preview = store.create_approval_preview(
            scope_key=scope_key,
            branch_id=scope.branch_id,
            role_id=scope.role_id,
            tool_name="assign_user_role_and_access",
            arguments={
                "userId": int(existing_user["userId"]),
                "roleId": int(matched_role["roleId"]),
                "userName": existing_user["userName"],
                "roleName": matched_role["roleName"],
            },
            summary=f"Assign role '{matched_role['roleName']}' (ID {matched_role['roleId']}) to existing user '{existing_user['userName']}' (ID {existing_user['userId']}) on Branch {scope.branch_id}.",
            risk="high",
        )
        ui_actions = sanitize_ui_actions([
            {"type": "navigate", "route": "user-authorization", "title": "User Authorization"},
        ], set(scope.authorized_routes))
        if conv_id:
            store.clear_workflow_state(conv_id, scope_key)
        answer = (
            f"### Existing User Found: `{existing_user['userName']}`\n"
            f"HIS mein user `{existing_user['userName']}` (`userId={existing_user['userId']}`) pehle se maujood hai. "
            f"Maine **User Authorization** (`/user-authorization`) open kar diya hai.\n\n"
            f"Niche **Confirm & Execute** par click karein taaki `{matched_role['roleName']}` role assign kiya ja sake."
            if language == "hinglish"
            else f"### Existing User Found: `{existing_user['userName']}`\n"
                 f"User `{existing_user['userName']}` (`userId={existing_user['userId']}`) already exists in HIS. "
                 f"I opened **User Authorization** (`/user-authorization`). Click **Confirm & Execute** below to assign the `{matched_role['roleName']}` role."
        )
        return WorkflowOutcome(
            handled=True,
            answer=answer,
            ui_actions=ui_actions,
            task_state={
                "workflow": "create_user_and_access",
                "targetRoute": "user-authorization",
                "collectedFields": {k: v for k, v in collected.items() if "password" not in k.casefold()},
                "missingRequiredFields": [],
                "readyToSubmit": True,
                "stage": "awaiting_confirmation",
            },
            approval_preview=preview,
            tools_used=tools_used,
            suggested_routes=["user-authorization"],
        )

    # Case B: Register new user on User Master + fill DOM fields live!
    required_spec: tuple[tuple[str, str, str, str], ...] = (
        ("firstName", "First Name", "What is the new staff member's **First Name**?", "Naye staff ka **First Name** kya hai?"),
        ("userName", "User Name", "What **User Name** (login ID) should we set?", "Login ke liye **User Name** kya rakhna hai?"),
        ("userRole", "Role / Access", "Which **Role / Module Access** do they need (for example: Front Office, Pharmacy, Lab, Billing)?", "Inhe kaunsa **Role / Module Access** chahiye (jaise: Front Office, Pharmacy, Lab, Billing)?"),
        ("gender", "Gender", "What is their **Gender**?", "Inka **Gender** kya hai?"),
        ("dob", "Date of Birth", "What is their **Date of Birth**? *(for example: `1995-05-10` or `10-05-1995`)*", "Inki **Date of Birth** kya hai? *(jaise: `1995-05-10` ya `10-05-1995`)*"),
        ("email", "Email", "What is their **Email address**?", "Inka **Email address** kya hai?"),
        ("contact", "Contact Number", "What is their **10-digit Mobile / Contact number**?", "Inka **10-digit Mobile / Contact number** kya hai?"),
    )
    missing_items = [(k, lbl, q_en, q_hi) for k, lbl, q_en, q_hi in required_spec if not str(collected.get(k) or "").strip()]
    missing = [lbl for _, lbl, _, _ in missing_items]
    has_password = bool(str(collected.get("password") or "").strip())
    all_missing = missing + ([] if has_password else ["Password"])

    next_key = ""
    next_q_en = ""
    next_q_hi = ""
    if missing_items:
        next_key, _, next_q_en, next_q_hi = missing_items[0]
        if next_key == "userRole":
            next_key = "requestedRole"
    elif not has_password:
        next_key = "password"
        next_q_en = "Last step! Please enter a **Password** (6–15 chars) here — or type it directly into the **Password** and **Confirm Password** boxes on screen."
        next_q_hi = "Aakhri step! Kripya **Password** (6–15 characters) yahan likhein — ya screen par **Password** aur **Confirm Password** box mein directly enter karein."

    # Map collected fields to exact FormComponent `fieldId`s
    dom_fields: dict[str, str] = {"isActive": "Active"}
    field_map = {
        "firstName": "firstName",
        "middleName": "middleName",
        "lastName": "lastName",
        "gender": "gender",
        "dob": "dob",
        "email": "email",
        "contact": "contact",
        "address": "address",
        "userName": "userName",
        "employeeID": "employeeID",
        "userRole": "userRoleId",
        "department": "userDepartmentId",
    }
    live_role_opts = _live_dropdown_options(ui_context, "User Role", "userRoleId")
    for src_k, dom_k in field_map.items():
        if collected.get(src_k):
            val = str(collected[src_k])
            if (
                dom_k == "userRoleId"
                and live_role_opts
                and not any(val.casefold() in o.casefold() for o in live_role_opts if o.casefold() != "none")
            ):
                continue
            dom_fields[dom_k] = val

    ui_actions = sanitize_ui_actions([
        {"type": "navigate", "route": "user-master", "title": "User Master"},
        {"type": "click_button", "label": "Add New User"},
        {"type": "fill_fields", "fields": dom_fields},
    ], set(scope.authorized_routes))

    stage = "awaiting_confirmation" if not all_missing else "collecting_fields"
    state_to_save = dict(collected)
    if next_key:
        state_to_save["__expectedField"] = next_key
    if conv_id:
        store.save_workflow_state(
            conv_id,
            scope_key,
            workflow="create_user_and_access",
            target_route="user-master",
            collected_fields=state_to_save,
            missing_fields=all_missing,
            stage=stage,
        )

    safe_collected = {k: v for k, v in collected.items() if "password" not in k.casefold() and k != "__expectedField"}
    role_names = [str(r["roleName"]).strip() for r in roles if r.get("roleName")] or ["Pharmacy", "Front Office", "Admin"]
    role_hint = ", ".join(role_names[:8])
    subject = str(collected.get("firstName") or collected.get("userName") or "new user")

    friendly_labels = {
        "firstName": "First Name",
        "middleName": "Middle Name",
        "lastName": "Last Name",
        "userName": "User Name",
        "gender": "Gender",
        "dob": "Date of Birth",
        "email": "Email",
        "contact": "Contact Number",
        "address": "Address",
        "employeeID": "Employee ID",
        "userRole": "Role / Module Access",
        "department": "Department",
    }
    filled_bullets = "\n".join(
        f"- **{friendly_labels.get(k, k)}:** {v}"
        for k, v in safe_collected.items()
        if k not in ("userRoleId", "requestedRole")
    )
    approval_preview = None
    step_follow_ups: list[str] = ["Cancel workflow"]

    role_sync_note = (
        f"Role '{collected.get('userRole')}' matched HIS Role ID {collected.get('userRoleId')} and will be mapped via User Authorization on save."
        if matched_role
        else (
            f"Requested role '{req_role}' was not found in active Role Master ({role_hint}); we can still add it in Role Master anytime."
            if req_role
            else f"Active HIS roles loaded: {role_hint}."
        )
    )
    analysis_facts = [
        f"Live User Master check: userName '{uname}' is {'already taken' if existing_user else 'available (not taken)'}." if uname else "User Master checked live.",
        role_sync_note,
    ]
    filled_for_llm = {
        friendly_labels.get(k, k): v
        for k, v in safe_collected.items()
        if k not in ("userRoleId", "requestedRole") and v not in (None, "")
    }

    if not missing and has_password:
        approval_preview = store.create_approval_preview(
            scope_key=scope_key,
            branch_id=scope.branch_id,
            role_id=scope.role_id,
            tool_name="create_his_user",
            arguments={
                "firstName": str(collected["firstName"]),
                "middleName": str(collected.get("middleName") or ""),
                "lastName": str(collected.get("lastName") or ""),
                "userName": str(collected["userName"]),
                "email": str(collected["email"]),
                "contact": str(collected["contact"]),
                "dob": str(collected["dob"]),
                "gender": str(collected["gender"]),
                "userRoleId": int(collected.get("userRoleId") or 0),
                "userRole": str(collected.get("userRole") or ""),
                "isActive": 1,
                "password": str(collected["password"]),
                "confirmPassword": str(collected["password"]),
            },
            summary=f"Create HIS user '{collected['userName']}' ({collected['firstName']}) with role '{collected.get('userRole', 'Default')}' on Branch {scope.branch_id}.",
            risk="high",
        )
        approval_preview["arguments"] = {
            k: ("********" if "password" in k.casefold() else v)
            for k, v in approval_preview["arguments"].items()
        }
        fallback_answer = (
            f"### User Ready to Create — Confirm Action\n"
            f"Maine **Add New User** par saari zaroori details bhar di hain:\n\n"
            f"{filled_bullets}\n\n"
            f"Kripya details check karein aur **Confirm & Execute** par click karein taaki **{collected['userName']}** create ho aur **{collected.get('userRole', '')}** access assign ho."
            if language == "hinglish"
            else f"### User Ready to Create — Confirm Action\n"
                 f"All mandatory fields are ready for **{collected['userName']}**:\n\n{filled_bullets}\n\n"
                 f"Please review and click **Confirm & Execute** below to create **{collected['userName']}** with **{collected.get('userRole', '')}** access."
        )
        answer = await _synthesise_agentic_workflow_reply(
            model,
            question=question,
            language=language,
            workflow_label="User Master Onboarding",
            step_heading="Ready to Confirm",
            analysis_facts=analysis_facts,
            filled_items=filled_for_llm,
            next_prompt="Review details and click Confirm & Execute below.",
            available_options=[],
            proactive_tips=["Mention that User Authorization role mapping runs automatically right after User Master creation."],
            fallback_answer=fallback_answer,
            ready_to_confirm=True,
        )
        step_follow_ups = ["Confirm & Execute", "Open User Authorization"]
    else:
        total_mandatory = 8
        done_count = total_mandatory - len(all_missing)
        step_no = min(total_mandatory, done_count + 1)
        role_note = (
            f"\n\n**Available Roles:** {role_hint}"
            if next_key == "requestedRole"
            else ""
        )
        fallback_answer = (
            f"### User Master — Step {step_no} of {total_mandatory}\n"
            + (f"Abhi tak bhari gayi details:\n{filled_bullets}\n\n" if filled_bullets else "")
            + f"**Agla sawaal ({subject}):** {next_q_hi}{role_note}\n\n"
            + "Tip: Aap chahein toh ek saath multiple details bhi likh sakte hain."
            if language == "hinglish"
            else f"### User Master — Step {step_no} of {total_mandatory}\n"
                 + (f"Filled so far:\n{filled_bullets}\n\n" if filled_bullets else "")
                 + f"**Next Question ({subject}):** {next_q_en}{role_note}\n\n"
                 + "Tip: Answer this single question now, or type multiple details at once."
        )
        next_opts = (
            ["Male", "Female", "Other"]
            if next_key == "gender"
            else (role_names[:5] if next_key == "requestedRole" else [])
        )
        proactive_tips = [
            f"Remember to map '{collected.get('userRole')}' cleanly or mention staff can also add a new role in Role Master if needed."
            if req_role and not matched_role
            else "Staff can answer one field at a time, give multiple details together, or ask a question anytime."
        ]
        answer = await _synthesise_agentic_workflow_reply(
            model,
            question=question,
            language=language,
            workflow_label="User Master Onboarding",
            step_heading=f"Step {step_no} of {total_mandatory}",
            analysis_facts=analysis_facts,
            filled_items=filled_for_llm,
            next_prompt=next_q_hi if language == "hinglish" else next_q_en,
            available_options=next_opts,
            proactive_tips=proactive_tips,
            fallback_answer=fallback_answer,
            ready_to_confirm=False,
        )
        if next_key == "gender":
            step_follow_ups = ["Male", "Female", "Other", "Cancel workflow"]
        elif next_key == "requestedRole":
            step_follow_ups = [*role_names[:3], "Cancel workflow"]

    return WorkflowOutcome(
        handled=True,
        answer=answer,
        ui_actions=ui_actions,
        task_state={
            "workflow": "create_user_and_access",
            "targetRoute": "user-master",
            "collectedFields": safe_collected,
            "missingRequiredFields": all_missing,
            "readyToSubmit": len(all_missing) == 0,
            "stage": stage,
        },
        approval_preview=approval_preview,
        tools_used=tools_used,
        follow_ups=step_follow_ups,
        suggested_routes=[r for r in ("user-master", "user-authorization") if r in scope.authorized_routes],
    )


PATIENT_FIELD_STEPS: tuple[tuple[str, str, str, bool, list[str], str, str], ...] = (
    ("Title", "Title", "Title", True, ["Mr.", "Mrs.", "Miss", "Dr.", "Master"],
     "Patient's salutation prefix (`Mr.`, `Mrs.`, `Miss`, `Dr.`, `Master`). Choosing `Mr.`/`Mrs.`/`Miss` also aligns Gender automatically on the form.",
     "Patient ka salutation (`Mr.`, `Mrs.`, `Miss`, `Dr.`, `Master`). `Mr.`/`Mrs.`/`Miss` chunne par Gender screen par apne aap set ho jaata hai."),
    ("First Name", "First Name", "First Name", True, [],
     "Patient's required first name printed on UHID cards, OPD slips, and bills.",
     "Patient ka zaroori pehla naam, jo UHID card aur bill par aata hai."),
    ("Middle Name", "Middle Name", "Middle Name", False, [],
     "Optional middle name between First Name and Last Name. Click Skip if none.",
     "Optional beech ka naam; agar nahi hai toh Skip click karein."),
    ("Last Name", "Last Name", "Last Name", False, [],
     "Optional family / last name. Click Skip if the patient uses a single name.",
     "Optional surname / last name; agar nahi hai toh Skip click karein."),
    ("Age(yrs)", "Age (in years) or Date of Birth", "Umar (saal mein) ya DOB", True, [],
     "Required age in years (0–130) or Date of Birth (`YYYY-MM-DD`). Entering Age automatically calculates DOB on screen.",
     "Zaroori umar (0–130 saal) ya Date of Birth. Umar dalne par DOB screen par apne aap calculate ho jaati hai."),
    ("Gender", "Gender", "Gender", True, ["Male", "Female", "Other"],
     "Required patient gender (`Male`, `Female`, or `Other`) used for clinical rules and room allocation.",
     "Patient ka Gender (`Male`, `Female`, ya `Other`) registration aur clinical rules ke liye zaroori hai."),
    ("Marital Status", "Marital Status", "Marital Status", False, ["Un-Married", "Married"],
     "Optional marital status (`Un-Married` or `Married`). Click Skip to leave blank.",
     "Optional Marital Status (`Un-Married` ya `Married`); Skip click karke aage badh sakte hain."),
    ("Relation", "Relation", "Relation", False, ["Father", "Mother", "Spouse", "Son", "Daughter", "Other"],
     "Optional relationship of the patient's attendant or next of kin (e.g., Father, Mother, Spouse). Click Skip if not needed.",
     "Patient ke attendant/relative ka rishta (jaise Father, Mother, Spouse). Optional hai — Skip kar sakte hain."),
    ("Relative Name", "Relative Name", "Relative Name", False, [],
     "Optional full name of the father/mother/spouse/attendant selected above. Click Skip if not needed.",
     "Chune gaye rishtedaar/attendant ka naam; optional hai, Skip click kar sakte hain."),
    ("ID Proof Type", "ID Proof Type", "ID Proof Type", False, ["Aadhaar Card", "PAN Card", "Passport", "Voter ID", "Driving License"],
     "Optional identity document type. Choosing one lets you enter its ID number on screen; click Skip to proceed.",
     "Optional ID Proof document (Aadhaar, PAN, Passport aadi); chhodne ke liye Skip click karein."),
    ("Contact No.(Self)", "Contact No. (Self) (10-digit mobile)", "Mobile Number (10 digit)", True, [],
     "Required 10-digit mobile number for SMS alerts and duplicate patient lookup in HIS.",
     "10-digit mobile number (required) — HIS isse duplicate patient check aur SMS alert bhejta hai."),
    ("Email", "Email", "Email", False, [],
     "Optional email address for digital receipts and lab reports. Click Skip if unavailable.",
     "Receipts ya lab reports bhejne ke liye optional Email; Skip bhi kar sakte hain."),
    ("Address", "Address", "Address", False, [],
     "Optional residential street/house address. Click Skip to move ahead.",
     "Patient ka ghar ka pata (Address); optional hai — Skip click kar sakte hain."),
    ("Pincode", "Pincode (6 digits)", "Pincode (6 digit)", False, [],
     "Optional 6-digit postal Pincode used to auto-suggest City, District, and State. Click Skip or confirm to finish.",
     "Optional 6-digit Pincode; isse City, District aur State auto-fill karne mein madad milti hai."),
    ("Location", "State / District / City", "State / District / City", True, [],
     ("Required State, District and City from the HIS masters. Choose the branch default, or type the city "
     "(e.g. `Sarnath`) or `State, District, City`."),
     ("Zaroori State, District aur City (HIS master se). Branch default chunein, ya city ka naam "
     "(jaise `Sarnath`) ya `State, District, City` likhein.")),
)

_LOCATION_KEYS = ("CountryId", "Country", "StateId", "State", "DistrictId", "District", "CityId", "City",
                  "InsuranceCompanyId", "InsuranceCompany", "CorporateId", "Corporate")


def _bind_location_answer(raw: str, collected: dict[str, Any]) -> None:
    """Read 'State, District, City', 'District, City', a city name, or 'default' into the collected fields."""
    text = raw.strip()
    if not text or text.casefold() == "different location":
        return
    if re.fullmatch(r"(?:yes|ok|okay|haan|default|use (?:the )?(?:branch )?default|same)\.?", text, re.IGNORECASE):
        collected.update({"State": "default", "District": "default", "City": "default"})
        return
    parts = [part.strip() for part in re.split(r"[,/>›]+", text) if part.strip()][:3]
    keys = {3: ("State", "District", "City"), 2: ("District", "City"), 1: ("City",)}[len(parts)]
    for key in ("State", "District", "City"):
        collected.pop(key, None)
    collected.update(dict(zip(keys, parts, strict=True)))

_PATIENT_DOM_KEY_MAP = {
    "Title": "Title",
    "First Name": "FirstName",
    "Middle Name": "MiddleName",
    "Last Name": "LastName",
    "Age(yrs)": "AgeYears",
    "Gender": "Gender",
    "Marital Status": "MaritalStatus",
    "Relation": "Relation",
    "Relative Name": "RelativeName",
    "ID Proof Type": "IdProofName",
    "Contact No.(Self)": "SelfContactNumber",
    "Email": "Email",
    "Address": "Address",
    "Pincode": "Pincode",
}


def _live_dropdown_options(ui_context: dict[str, Any] | None, *labels: str) -> list[str]:
    if not ui_context:
        return []
    targets = {re.sub(r"[^a-z0-9]", "", lb.lower()) for lb in labels}
    for fld in ui_context.get("visibleFields") or []:
        norm_lbl = re.sub(r"[^a-z0-9]", "", str(fld.get("label") or "").lower())
        if norm_lbl in targets and isinstance(fld.get("options"), list) and fld["options"]:
            return [str(o) for o in fld["options"][:10] if str(o).strip()]
    return []


def _bind_expected_patient_field(
    expected: str,
    question: str,
    collected: dict[str, Any],
    live_options: list[str],
) -> None:
    raw = question.strip()
    if not raw or not expected:
        return
    if SKIP_STEP_RE.match(raw):
        spec = next((s for s in PATIENT_FIELD_STEPS if s[0] == expected), None)
        if spec and not spec[3]:
            collected[expected] = "__skipped__"
            if expected == "Relation":
                collected["Relative Name"] = "__skipped__"
        return
    if expected == "Title" and not collected.get("Title"):
        opts = live_options or ["Mr.", "Mrs.", "Miss", "Dr.", "Master", "Mx", "B/o"]
        low = raw.casefold().rstrip(".")
        matched = next((o for o in opts if o.casefold().rstrip(".") == low or low in o.casefold()), None)
        if matched:
            collected["Title"] = matched
            if matched.casefold().rstrip(".") == "mr" and not collected.get("Gender"):
                collected["Gender"] = "Male"
            elif matched.casefold().rstrip(".") in {"mrs", "miss", "ms"} and not collected.get("Gender"):
                collected["Gender"] = "Female"
    elif expected in {"First Name", "Middle Name", "Last Name", "Relative Name"} and not collected.get(expected):
        words = [w for w in re.findall(r"[A-Za-z]+", raw) if w.casefold() not in {"name", "is", "my", "the", "skip"}]
        if 1 <= len(words) <= 4:
            val = " ".join(w.capitalize() if w.islower() else w for w in words)
            collected[expected] = val
    elif expected == "Age(yrs)" and not collected.get("Age(yrs)"):
        m_num = re.search(r"\b(\d{1,3})\b", raw)
        if m_num and 0 <= int(m_num.group(1)) <= 130:
            collected["Age(yrs)"] = str(int(m_num.group(1)))
            try:
                collected["Dob"] = calculate_dob_from_age(years=int(collected["Age(yrs)"]), months=0, days=0)
            except (ValueError, KeyError, TypeError):
                pass
    elif expected == "Gender" and not collected.get("Gender"):
        gmap = {"m": "Male", "male": "Male", "f": "Female", "female": "Female", "o": "Other", "other": "Other"}
        if raw.casefold() in gmap:
            collected["Gender"] = gmap[raw.casefold()]
    elif expected in {"Marital Status", "Relation", "ID Proof Type"} and not collected.get(expected):
        opts = live_options
        matched = next((o for o in opts if raw.casefold() in o.casefold()), None)
        collected[expected] = matched or raw[:60]
    elif expected == "Contact No.(Self)" and not collected.get("Contact No.(Self)"):
        digits = re.sub(r"\D", "", raw)
        if len(digits) == 12 and digits.startswith("91"):
            digits = digits[2:]
        if len(digits) == 10:
            collected["Contact No.(Self)"] = digits
    elif expected == "Email" and "@" in raw and not collected.get("Email"):
        collected["Email"] = raw[:100]
    elif expected == "Address" and len(raw) >= 2 and not collected.get("Address"):
        collected["Address"] = raw[:200]
    elif expected == "Pincode" and not collected.get("Pincode"):
        digits = re.sub(r"\D", "", raw)
        if len(digits) == 6:
            collected["Pincode"] = digits
    elif expected == "Location" and not collected.get("Location"):
        _bind_location_answer(raw, collected)


def _user_facing_choice(choice: FieldChoiceError, language: Language) -> str:
    """Resolver messages are phrased for the model; staff see a direct prompt instead."""
    if choice.field == "State, District and City" and choice.options:
        default = choice.options[0].replace(", ", " / ")
        return (
            f"State, District aur City zaroori hain. Branch default **{default}** chunein, "
            "ya patient ki location likhein (State, District, City)."
            if language == "hinglish"
            else f"State, District and City are mandatory. Choose the branch default **{default}**, "
            "or type the patient's location (State, District, City)."
        )
    return re.sub(r"\s*Ask the user[^.]*\.", "", choice.message).strip()


def _next_patient_step(collected: dict[str, Any]) -> tuple[Any, ...] | None:
    """Next field to ask: every mandatory field first, then optional ones (skippable or saved past)."""
    empty = [s for s in PATIENT_FIELD_STEPS if not str(collected.get(s[0]) or "").strip()]
    return next((s for s in empty if s[3]), empty[0] if empty else None)


async def _run_patient_workflow(
    *,
    question: str,
    language: Language,
    scope: ResolvedScope,
    scope_key: str,
    conv_id: str | None,
    ui_context: dict[str, Any] | None,
    active_state: dict[str, Any] | None,
    store: WorkspaceStore,
    mcp: EnterpriseMcpRegistry | None = None,
    model: ModelGateway | None = None,
    rag: Any = None,
) -> WorkflowOutcome:
    if "patient-registration" not in scope.authorized_routes:
        return WorkflowOutcome(
            handled=True,
            answer="Aapke current HIS role mein `/patient-registration` ka access nahi hai.",
            outcome="denied",
        )
    collected: dict[str, Any] = dict((active_state or {}).get("collectedFields") or {})
    # Migrate legacy "Mobile" key cleanly if present
    if collected.get("Mobile") and not collected.get("Contact No.(Self)"):
        collected["Contact No.(Self)"] = collected.pop("Mobile")
    expected_before = str(collected.pop("__expectedField", "") or "")
    save_now_requested = bool(
        re.match(
            r"^(?:save(?:\s*/\s*confirm(?:\s+now)?)?|confirm(?:\s+now)?|ready to save|confirm\s*&\s*save|finish now)[.!]?$",
            question.strip(),
            re.IGNORECASE,
        )
    )
    wants_field_help = bool(active_state and FIELD_HELP_IN_WF_RE.search(question.strip()))
    # Step replies use the exact deterministic text: a small model re-wording them invented checks and
    # "Yes / No" prompts that the form does not have, and added ~15 s per step (owner test 2026-12-08).
    reply_model: ModelGateway | None = None

    # Handle "proceed with registering Gabru Singh now" follow-ups cleanly
    m_proc = re.search(r"proceed\s+with\s+registering\s+([A-Za-z]{2,30})(?:\s+([A-Za-z]{2,30}))?", question, re.IGNORECASE)
    if m_proc and not collected.get("First Name"):
        collected["First Name"] = m_proc.group(1).capitalize()
        if m_proc.group(2) and m_proc.group(2).casefold() != "now":
            collected["Last Name"] = m_proc.group(2).capitalize()

    if not wants_field_help and not save_now_requested:
        for src in (
            await _llm_extract_fields(
                model,
                question=question,
                workflow="Patient Registration",
                target_schema=[s[0] for s in PATIENT_FIELD_STEPS] + ["Dob"],
                existing={k: v for k, v in collected.items() if v != "__skipped__"},
            ),
            _extract_patient_fields_regex(question),
        ):
            for k, v in src.items():
                if v not in (None, "", []):
                    collected[k] = v
        dedupe_name_parts(collected)
        if active_state and expected_before:
            live_opts = _live_dropdown_options(ui_context, expected_before)
            _bind_expected_patient_field(expected_before, question, collected, live_opts)

    if collected.get("Title") and not collected.get("Gender"):
        t_low = str(collected["Title"]).casefold().rstrip(".")
        if t_low in {"mr", "master"}:
            collected["Gender"] = "Male"
        elif t_low in {"mrs", "miss", "ms"}:
            collected["Gender"] = "Female"

    if collected.get("Age(yrs)") and not collected.get("Dob"):
        try:
            collected["Dob"] = calculate_dob_from_age(years=int(collected["Age(yrs)"]), months=0, days=0)
        except (ValueError, KeyError, TypeError):
            pass

    # Proactive live duplicate check against GWT_HIS_API when starting or receiving phone/name
    tools_used: list[dict[str, Any]] = []
    dup_patients: list[dict[str, Any]] = []
    # Duplicate check runs once, on the turn the mobile number arrives: a name-only search proves nothing.
    mobile = str(collected.get("Contact No.(Self)") or "")
    mobile_before = str(((active_state or {}).get("collectedFields") or {}).get("Contact No.(Self)") or "")
    checked_mobile = ""
    newly_given = re.fullmatch(r"\d{10}", mobile) and (not active_state or mobile != mobile_before)
    if mcp is not None and newly_given and "search_patients" in {t.name for t in mcp.permitted_tools(scope)}:
        s_args: dict[str, Any] = {"contact_number": mobile}
        pres = await mcp.execute_read_or_calc("search_patients", s_args, scope)
        tools_used.append({"tool": "search_patients", "arguments": s_args, "result": pres})
        if pres.get("ok"):
            checked_mobile = mobile
            dup_patients = (pres.get("data") or {}).get("patients") or []

    if save_now_requested:
        for k, _, _, is_req, *_ in PATIENT_FIELD_STEPS:
            if not is_req and not collected.get(k):
                collected[k] = "__skipped__"

    location_choice: FieldChoiceError | None = None
    pending = _next_patient_step(collected)
    pending_step = pending[0] if pending else None
    if pending_step == "Location" and mcp is not None:
        try:
            resolved = await mcp.adapter.resolve_patient_location(scope, {
                k: collected.get(k) for k in ("State", "District", "City", "Pincode", "Corporate")
                if collected.get(k) not in (None, "__skipped__")})
        except FieldChoiceError as exc:
            location_choice = exc
        except (HisAuthError, httpx.HTTPError, TimeoutError):
            location_choice = FieldChoiceError("State, District and City", "HIS master lists are unavailable right now.", [])
        else:
            collected.update(resolved)
            collected["Location"] = f"{resolved['State']} / {resolved['District']} / {resolved['City']}"

    mandatory_keys = [k for k, _, _, is_req, *_ in PATIENT_FIELD_STEPS if is_req]
    missing_mandatory = [
        k for k in mandatory_keys
        if not str(collected.get(k) or "").strip() or collected.get(k) == "__skipped__"
    ]
    next_step = _next_patient_step(collected)

    dom_fields: dict[str, str] = {}
    for k, dom_k in _PATIENT_DOM_KEY_MAP.items():
        val = collected.get(k)
        if val and val != "__skipped__":
            dom_fields[dom_k] = str(val)
    if collected.get("Location"):
        dom_fields.update({k: str(collected[k]) for k in _LOCATION_KEYS if collected.get(k) not in (None, "")})

    ui_actions = sanitize_ui_actions([
        {"type": "navigate", "route": "patient-registration", "title": "Patient Registration"},
        {"type": "fill_fields", "fields": dom_fields},
    ], set(scope.authorized_routes))

    next_key = next_step[0] if next_step else ""
    state_to_save = dict(collected)
    if next_key:
        state_to_save["__expectedField"] = next_key

    mandatory_ready = len(missing_mandatory) == 0
    approval_preview = None
    if next_step is None and mandatory_ready:
        stage = "awaiting_confirmation"
        approval_preview = store.create_approval_preview(
            scope_key=scope_key,
            branch_id=scope.branch_id,
            role_id=scope.role_id,
            tool_name="register_his_patient",
            arguments={
                "Title": str(collected.get("Title") or "Mr."),
                "FirstName": str(collected["First Name"]),
                "MiddleName": "" if collected.get("Middle Name") in (None, "__skipped__") else str(collected["Middle Name"]),
                "LastName": "" if collected.get("Last Name") in (None, "__skipped__") else str(collected["Last Name"]),
                "AgeYears": int(collected.get("Age(yrs)") or 0),
                "AgeMonths": 0,
                "AgeDays": 0,
                "Dob": str(collected.get("Dob") or ""),
                "Gender": str(collected.get("Gender") or "Male"),
                "MaritalStatus": "" if collected.get("Marital Status") in (None, "__skipped__") else str(collected["Marital Status"]),
                "Relation": "" if collected.get("Relation") in (None, "__skipped__") else str(collected["Relation"]),
                "RelativeName": "" if collected.get("Relative Name") in (None, "__skipped__") else str(collected["Relative Name"]),
                "IdProofName": "" if collected.get("ID Proof Type") in (None, "__skipped__") else str(collected["ID Proof Type"]),
                "SelfContactNumber": str(collected["Contact No.(Self)"]),
                "Email": "" if collected.get("Email") in (None, "__skipped__") else str(collected["Email"]),
                "Address": "" if collected.get("Address") in (None, "__skipped__") else str(collected["Address"]),
                **{k: collected[k] for k in _LOCATION_KEYS if collected.get(k) not in (None, "")},
            },
            summary=(
                f"Register patient {collected.get('Title', '')} {collected.get('First Name', '')} "
                f"{'' if collected.get('Last Name') in (None, '__skipped__') else collected.get('Last Name', '')}".strip()
                + f" ({collected.get('Gender', '')}, Age {collected.get('Age(yrs)', '')}, Mobile {collected.get('Contact No.(Self)', '')}, "
                  f"{collected.get('Location', '')}, {collected.get('Corporate', '')})"
            ),
            risk="high",
        )
    else:
        stage = "collecting_fields"

    if conv_id:
        store.save_workflow_state(
            conv_id, scope_key, workflow="patient_registration",
            target_route="patient-registration", collected_fields=state_to_save,
            missing_fields=missing_mandatory if missing_mandatory else ([next_step[0]] if next_step else []),
            stage=stage,
        )

    filled_lines = "\n".join(
        f"- **{k}:** {v}"
        for k, v in collected.items()
        if k not in ("__expectedField", "Dob", *_LOCATION_KEYS) and v not in (None, "", "__skipped__")
    )
    if collected.get("Dob"):
        filled_lines += (f"\n- **Calculated DOB:** {collected['Dob']}" if filled_lines else f"- **Calculated DOB:** {collected['Dob']}")

    field_help_block = ""
    if wants_field_help and expected_before:
        help_spec = next((s for s in PATIENT_FIELD_STEPS if s[0] == expected_before), None)
        if help_spec:
            rag_note = ""
            if rag is not None:
                hits = rag.search(f"Patient Registration {expected_before} {question}", authorized_routes={"patient-registration"}, language=language, current_route="patient-registration", top_k=1)
                if hits:
                    rag_note = f"\n- **HIS Rule:** {hits[0].chunk.text[:240]}"
            field_help_block = (
                f"**About `{help_spec[0]}`:** {help_spec[6] if language == 'hinglish' else help_spec[5]}{rag_note}\n\n"
            )

    safe_collected = {k: v for k, v in collected.items() if k != "__expectedField" and v != "__skipped__"}
    dup_note = ""
    if dup_patients:
        matches_txt = ", ".join(f"{p.get('patientName', '')} ({p.get('uhid', '')})" for p in dup_patients[:3])
        dup_note = f"Duplicate check: {len(dup_patients)} existing patient(s) with mobile {mobile}: {matches_txt}. Open the existing record instead if it is the same person."
    elif checked_mobile:
        dup_note = f"No existing patient in HIS with mobile {checked_mobile}."

    analysis_facts = [x for x in (dup_note, f"Field guide: {field_help_block.strip()}" if field_help_block else "") if x]
    filled_for_llm = {k: v for k, v in safe_collected.items()}
    next_p_followups: list[str] = []

    if next_step is not None:
        key, lbl_en, lbl_hi, is_req, fallback_opts, desc_en, desc_hi = next_step
        required_total = len(mandatory_keys)
        if is_req:
            step_label = f"Required field {required_total - len(missing_mandatory) + 1} of {required_total}"
        else:
            step_label = "Optional details" if language != "hinglish" else "Optional details (Skip ya Save karein)"
        live_opts = _live_dropdown_options(ui_context, key, lbl_en) or list(fallback_opts)
        if key == "Location" and location_choice is not None:
            live_opts = list(location_choice.options)
            choice_text = _user_facing_choice(location_choice, language)
            field_help_block = f"{field_help_block}{choice_text}\n\n"
            analysis_facts.append(choice_text)
        req_tag = ("Required" if is_req else "Optional — click Skip if not needed") if language != "hinglish" else ("Zaroori" if is_req else "Optional — chhodne ke liye Skip click karein")
        opts_hint = f"\n- **Available Options:** {', '.join(live_opts)}" if live_opts else ""
        dup_banner = f"- **Live Duplicate Check:** {dup_note}\n" if dup_note else ""
        fallback_answer = (
            f"### Patient Registration — {step_label}\n"
            f"{field_help_block}"
            f"{dup_banner}"
            + (f"Abhi tak bhari gayi details:\n{filled_lines}\n\n" if filled_lines else "")
            + f"**Agla Input ({lbl_hi} · {req_tag}):** Patient ka **{lbl_hi}** batayein ya niche se chunein.{opts_hint}"
            if language == "hinglish"
            else f"### Patient Registration — {step_label}\n"
                 f"{field_help_block}"
                 f"{dup_banner}"
                 + (f"Filled on form so far:\n{filled_lines}\n\n" if filled_lines else "")
                 + f"**Next Input ({lbl_en} · {req_tag}):** Please share or choose the patient's **{lbl_en}**.{opts_hint}"
        )
        if wants_field_help:
            # Preserve exact deterministic About `<field>` block when explaining a field mid-flow
            answer = fallback_answer
        else:
            proactive_tips = [
                desc_hi if language == "hinglish" else desc_en,
                "Staff can provide multiple fields at once (e.g. Title + Mobile), click Skip on optional fields, or click Save / Confirm Now once mandatory fields are complete.",
            ]
            answer = await _synthesise_agentic_workflow_reply(
                reply_model,
                question=question,
                language=language,
                workflow_label="Patient Registration",
                step_heading=step_label,
                analysis_facts=analysis_facts,
                filled_items=filled_for_llm,
                next_prompt=f"{lbl_en} ({req_tag})",
                available_options=live_opts,
                proactive_tips=proactive_tips,
                fallback_answer=fallback_answer,
                ready_to_confirm=mandatory_ready,
            )
        if live_opts:
            next_p_followups.extend(live_opts[:5])
        if not is_req:
            next_p_followups.append("Skip")
        if mandatory_ready:
            next_p_followups.append("Save / Confirm Now")
        next_p_followups.extend(["Explain this field", "Cancel workflow"])
    else:
        next_p_followups = ["Cancel workflow"]
        fallback_answer = (
            f"### Patient Registration Ready to Save\n"
            f"Sabhi zaroori aur chuni gayi details screen par bhar di gayi hain:\n{filled_lines}\n\n"
            f"Niche **Confirm & Execute** click karke seedha HIS database mein save karein (ya screen par **State / District / City** aur **Corporate** verify karke **Create** dabayein)."
            if language == "hinglish"
            else f"### Patient Registration Ready to Save\n"
                 f"All required and selected patient fields are filled live on screen:\n{filled_lines}\n\n"
                 f"Click **Confirm & Execute** below to save directly in HIS, or verify **State / District / City** & **Corporate** and click **Create** on the form."
        )
        answer = await _synthesise_agentic_workflow_reply(
            reply_model,
            question=question,
            language=language,
            workflow_label="Patient Registration",
            step_heading="Ready to Confirm",
            analysis_facts=analysis_facts,
            filled_items=filled_for_llm,
            next_prompt="Click Confirm & Execute below to save this patient to HIS.",
            available_options=[],
            proactive_tips=["Suggest booking an OPD Appointment right after saving registration."],
            fallback_answer=fallback_answer,
            ready_to_confirm=True,
        )

    return WorkflowOutcome(
        handled=True,
        answer=answer,
        ui_actions=ui_actions,
        task_state={
            "workflow": "patient_registration",
            "targetRoute": "patient-registration",
            "collectedFields": safe_collected,
            "missingRequiredFields": missing_mandatory if missing_mandatory else ([next_step[0]] if next_step else []),
            "readyToSubmit": mandatory_ready,
            "stage": stage,
        },
        approval_preview=approval_preview,
        tools_used=tools_used,
        suggested_routes=["patient-registration"],
        follow_ups=next_p_followups,
    )


async def _run_appointment_workflow(
    *,
    question: str,
    language: Language,
    scope: ResolvedScope,
    scope_key: str,
    conv_id: str | None,
    active_state: dict[str, Any] | None,
    store: WorkspaceStore,
    mcp: EnterpriseMcpRegistry,
) -> WorkflowOutcome:
    if "opd-appointment" not in scope.authorized_routes:
        return WorkflowOutcome(
            handled=True,
            answer="Aapke current HIS role mein `/opd-appointment` ka access nahi hai.",
            outcome="denied",
        )
    collected: dict[str, Any] = dict((active_state or {}).get("collectedFields") or {})
    collected.update(appointment_fields(question))

    tools_used: list[dict[str, Any]] = []
    doctors: list[dict[str, Any]] = []
    slots: list[dict[str, Any]] = []
    patients: list[dict[str, Any]] = []
    permitted = {t.name: t for t in mcp.permitted_tools(scope)}

    if (collected.get("UHID") or collected.get("Mobile") or collected.get("Patient Name")) and "search_patients" in permitted:
        s_args: dict[str, Any] = {}
        if collected.get("UHID"):
            s_args["uhid"] = collected["UHID"]
        elif collected.get("Mobile"):
            s_args["contact_number"] = collected["Mobile"]
        elif collected.get("Patient Name"):
            s_args["first_name"] = str(collected["Patient Name"]).split()[0]
        pres = await mcp.execute_read_or_calc("search_patients", s_args, scope)
        tools_used.append({"tool": "search_patients", "arguments": s_args, "result": pres})
        if pres.get("ok"):
            patients = (pres.get("data") or {}).get("patients") or []
            if len(patients) == 1 and patients[0].get("uhid"):
                collected["UHID"] = str(patients[0]["uhid"])

    if "get_doctors" in permitted:
        dres = await mcp.execute_read_or_calc("get_doctors", {}, scope)
        tools_used.append({"tool": "get_doctors", "arguments": {}, "result": dres})
        if dres.get("ok"):
            doctors = (dres.get("data") or {}).get("doctors") or []

    matched_doc = None
    if collected.get("Doctor") and doctors:
        doc_needle = str(collected["Doctor"]).casefold()
        matched_doc = next((d for d in doctors if doc_needle in str(d.get("doctorName") or "").casefold()), None)
        if matched_doc and matched_doc.get("doctorId") and collected.get("Appointment Date") and "get_doctor_slots" in permitted:
            sl_args = {"doctor_id": int(matched_doc["doctorId"]), "appointment_date": str(collected["Appointment Date"])}
            sl_res = await mcp.execute_read_or_calc("get_doctor_slots", sl_args, scope)
            tools_used.append({"tool": "get_doctor_slots", "arguments": sl_args, "result": sl_res})
            if sl_res.get("ok"):
                slots = (sl_res.get("data") or {}).get("available") or []

    missing = [lbl for k, lbl in (("UHID", "Patient UHID / Search Old Patient"), ("Doctor", "Doctor Name"), ("Appointment Date", "Appointment Date (YYYY-MM-DD)")) if not collected.get(k)]
    missing.extend(["Time Slot", "Source Type", "Visit Type"])

    ui_actions = sanitize_ui_actions([
        {"type": "navigate", "route": "opd-appointment", "title": "OPD Appointment"},
        {"type": "fill_fields", "fields": {k: str(v) for k, v in collected.items()}},
    ], set(scope.authorized_routes))
    if conv_id:
        store.save_workflow_state(
            conv_id, scope_key, workflow="opd_appointment",
            target_route="opd-appointment", collected_fields=collected,
            missing_fields=missing, stage="collecting_fields",
        )
    doc_preview = ", ".join(str(d.get("doctorName")) for d in doctors[:6] if d.get("doctorName"))
    slot_preview = ", ".join(str(s.get("time")) for s in slots[:8] if s.get("time"))
    pat_preview = ", ".join(f"{p.get('patientName', '')} ({p.get('uhid', '')})" for p in patients[:3])
    filled = "\n".join(f"- **{k}:** {v}" for k, v in collected.items())
    miss = "\n".join(f"- {m}" for m in missing)
    answer = (
        f"### OPD Appointment Screen Open\n"
        f"{filled or '- Screen open kar di gayi hai'}\n\n"
        + (f"**Matching Patients Found:** {pat_preview}\n\n" if pat_preview else "")
        + f"**Appointment schedule karne ke liye ye details batayein / select karein:**\n{miss}\n\n"
        + (f"**Available Branch Doctors ({len(doctors)} total):** {doc_preview}\n" if doc_preview else "")
        + (f"**Available Slots:** {slot_preview}" if slot_preview else "")
        if language == "hinglish"
        else f"### OPD Appointment Screen Opened\n"
             f"{filled or '- Screen opened'}\n\n"
             + (f"**Matching Patients Found:** {pat_preview}\n\n" if pat_preview else "")
             + f"**Please provide or select these required fields to schedule:**\n{miss}\n\n"
             + (f"**Available Branch Doctors ({len(doctors)} total):** {doc_preview}\n" if doc_preview else "")
             + (f"**Available Slots:** {slot_preview}" if slot_preview else "")
    )
    return WorkflowOutcome(
        handled=True,
        answer=answer,
        ui_actions=ui_actions,
        task_state={
            "workflow": "opd_appointment",
            "targetRoute": "opd-appointment",
            "collectedFields": collected,
            "missingRequiredFields": missing,
            "readyToSubmit": False,
            "stage": "collecting_fields",
        },
        tools_used=tools_used,
        suggested_routes=["opd-appointment"],
        follow_ups=["Cancel workflow"],
    )
