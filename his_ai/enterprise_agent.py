"""Multi-turn, RBAC-scoped, Hybrid-RAG + MCP LangGraph Enterprise HIS Agent."""

from __future__ import annotations

import asyncio
import logging
import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from typing import Any, Literal, NotRequired, TypedDict, cast

import httpx
from langchain_core.runnables import RunnableConfig
from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime
from langsmith import tracing_context

from . import guided_form, training
from .agent_loop import (
    AGENT_MAX_MODEL_CALLS,
    FINAL_ANSWER,
    StreamGate,
    assistant_message,
    build_messages,
    execute_calls,
    final_from_call,
    history_window,
    text_tool_calls,
    tool_definitions,
)
from .capabilities import asks_capabilities, capability_answer, screen_hints
from .conversation_guard import (
    is_repeated_noise,
    noise_reply,
    small_talk_reply,
    unclear_reply,
)
from .field_glossary import meaning_answer
from .his_adapter import ResolvedScope
from .intent import (
    INTENT_TIMEOUT_S,
    Intent,
    IntentUnavailable,
    desk_commands,
    extract_intent,
    worth_understanding,
)
from .knowledge.catalog import Language
from .knowledge.hybrid_rag import PlatformHybridRAG, SearchHit
from .knowledge.workflow_catalog import WorkflowRelease
from .mcp_tools import EnterpriseMcpRegistry, McpToolSpec
from .memory import current_task, earlier_topics, memory_answer, parse_memory_command
from .model import (
    ChatModel,
    ChatTurn,
    ModelGateway,
    ToolArgsStreamingModel,
    ToolCall,
    is_usage_limit,
    streams_tool_args,
)
from .model_queue import ModelBusy
from .navigation import navigation_reply, navigation_target
from .phi import redact_text
from .po_desk import (
    parse_po_request,
    parse_po_source,
    po_reply,
    po_source_reply,
    po_source_stated,
)
from .proactive_checks import ProactiveChecks
from .screen_review import asks_screen_review, review_screen
from .vendor_desk import (
    VENDOR_ROUTE,
    VendorDesk,
    answers_vendor_question,
    parse_named_vendor_edit,
    parse_vendor_followup,
    split_followup_changes,
    split_vendor_changes,
    vendor_just_shown,
    vendors_text,
)
from .workflow_engine import (
    ROLE_WORKFLOW_RE,
    USER_EDIT_RE,
    USER_WORKFLOW_RE,
    WorkflowOutcome,
    handle_interactive_workflow,
    normalize_his_typos,
    resumes_cancelled_form,
    starts_guided_form,
)
from .workspace_store import WorkspaceStore

IntentKind = Literal[
    "access_diagnostics",
    "calculation",
    "live_data",
    "navigation",
    "training",
    "write_proposal",
    "knowledge",
]


class EnterpriseState(TypedDict):
    question: str
    language: Language
    current_route: str | None
    conversation_id: NotRequired[str | None]
    ui_context: NotRequired[dict[str, Any] | None]
    history: list[dict[str, Any]]
    scope: ResolvedScope
    scope_key: str
    published: tuple[str, WorkflowRelease] | None
    intent: NotRequired[IntentKind]
    unauthorized_routes: NotRequired[list[str]]
    rag_hits: NotRequired[list[SearchHit]]
    candidate_tools: NotRequired[list[McpToolSpec]]
    tool_results: NotRequired[list[dict[str, Any]]]
    approval_preview: NotRequired[dict[str, Any] | None]
    ui_actions: NotRequired[list[dict[str, Any]]]
    task_state: NotRequired[dict[str, Any] | None]
    answer_text: NotRequired[str]
    citations: NotRequired[list[dict[str, Any]]]
    suggested_routes: NotRequired[list[str]]
    training_route: NotRequired[str | None]
    training_hub: NotRequired[str | None]
    thinking_steps: NotRequired[list[str]]
    follow_ups: NotRequired[list[str]]
    provider_used: NotRequired[str]
    outcome: NotRequired[str]
    done: NotRequired[bool]
    messages: NotRequired[list[dict[str, Any]]]
    pending_calls: NotRequired[tuple[ToolCall, ...]]
    # Options for a form field the agent is asking about (e.g. State/District/City from HIS masters).
    choice_options: NotRequired[list[str]]
    model_calls: NotRequired[int]
    loop_status: NotRequired[Literal["continue", "error", "exhausted"]]
    model_limited: NotRequired[bool]  # the provider's usage limit, not a busy model
    next_step: NotRequired[Literal["understand", "agent", "fallback"]]
    # Set once the request was read into structured intent, so a desk command never goes through it again.
    understood: NotRequired[bool]


@dataclass(frozen=True)
class EnterpriseRuntime:
    rag: PlatformHybridRAG
    mcp: EnterpriseMcpRegistry
    store: WorkspaceStore
    # Private chat model with native tool calling; None means the deterministic path only.
    chat_model: ChatModel | None
    # Private text model used by guided workflows for field extraction.
    workflow_model: ModelGateway | None
    # Legacy per-workflow state machines run only without a private chat model (none configured, or the model
    # is external). With a private model, the agent collects form fields itself (see forms.py).
    legacy_workflows: bool = True
    # Live progress for streaming clients: status, queued, tool, delta and reset events.
    events: Callable[[dict[str, Any]], None] | None = None
    # Which provider answered (local, gemini, openai, anthropic); shown to the user and kept in the audit log.
    provider_label: str = "private"

    def emit(self, event: dict[str, Any]) -> None:
        if self.events is not None:
            self.events(event)


log = logging.getLogger(__name__)

LIVE_HINTS = re.compile(
    r"\b(?:how many|how much|today|aaj|kitne|kitni|count|total|admitted|admissions|discharges|"
    r"expir(?:e|ing|y)|batches|available slots|slots for|available beds|vacant beds|"
    r"search patient|find patient|uhid|dues|pending|worklist|tat|conversations|contacts|"
    r"briefing|operational status|hospital status|full overview|poora report|live summary)\b",
    re.IGNORECASE,
)
_FIELD_OR_RULE_QUESTION = re.compile(
    r"\b(?:what is|what does|explain|field|validation|discount|formula|calculate|how does|how is work|kaise work)\b",
    re.IGNORECASE,
)
ACCESS_HINTS = re.compile(
    r"\b(?:access|permission|why can't|why cannot|not visible|not showing|kyun nahi|rights|"
    r"allowed|am i allowed|can i use|can i access)\b",
    re.IGNORECASE,
)
CALC_HINTS = re.compile(
    r"\b(?:calculate|calculation|formula|gst|discount|net amount|unit cost|mrp|round off|hisab|"
    r"age from dob|dob from age|lab formula|obs\()\b",
    re.IGNORECASE,
)
TRAINING_HINTS = re.compile(
    r"\b(?:walk me through|walkthrough|train me|training|tutorial|step by step|sikhao|practice|training mode)\b",
    re.IGNORECASE,
)
TRAINING_ROUTE_ALIASES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("patient-registration", re.compile(r"\b(?:patient(?: registration)?|register(?:ing)? (?:a )?(?:new )?patient|uhid)\b", re.IGNORECASE)),
    ("opd-appointment", re.compile(r"\b(?:opd appointment|appointment|slot booking)\b", re.IGNORECASE)),
    ("stock-receiving", re.compile(r"\b(?:stock receiving|grn|goods receipt|pharmacy receiving)\b", re.IGNORECASE)),
    ("staff-chat", re.compile(r"\b(?:staff chat|chat)\b", re.IGNORECASE)),
    ("opd-billing", re.compile(r"\b(?:opd billing|outpatient bill|billing module|complete billing)\b", re.IGNORECASE)),
    ("ipd-billing", re.compile(r"\b(?:ipd billing|inpatient bill)\b", re.IGNORECASE)),
    ("ipd-admission", re.compile(r"\b(?:ipd admission|admit patient|admission)\b", re.IGNORECASE)),
)
WRITE_HINTS = re.compile(
    r"\b(?:mark\s+.*?\bread|create\s+.*?\bconversation|start\s+.*?\bchat\s+with|"
    r"(?:book|schedule)\s+.*?\bappointment|appointment\s+.*?\b(?:book|schedule)|"
    r"create\s+.*?\bpurchase\s+request)\b",
    re.IGNORECASE,
)


# "How do I approve a pending request?" asks for steps, even though "pending" or "admitted" also appear in data questions.
_HOW_TO = re.compile(
    r"\b(?:how (?:do|can|should|would) (?:i|we|you)|how to|what are the steps|steps (?:to|for)|procedure|"
    r"kaise (?:karein|kare|karte|karna|banate|banayein|lein|le|dein|add))\b",
    re.IGNORECASE,
)
# ...unless the question also asks for figures or records from live data.
_LIVE_ASK = re.compile(
    r"\b(?:how many|how much|kitne|kitni|count|total|list|show me|which (?:patients?|medicines?|items?|batches|beds?)|"
    r"briefing|expir(?:e|ing|y)|vacant|available beds)\b",
    re.IGNORECASE,
)


def classify_intent(question: str) -> IntentKind:
    norm_q = normalize_his_typos(question)
    if ACCESS_HINTS.search(norm_q):
        return "access_diagnostics"
    if TRAINING_HINTS.search(norm_q):
        return "training"
    if USER_WORKFLOW_RE.search(norm_q) or USER_EDIT_RE.search(norm_q) or ROLE_WORKFLOW_RE.search(norm_q):
        return "write_proposal"
    if WRITE_HINTS.search(norm_q):
        return "write_proposal"
    if CALC_HINTS.search(norm_q) and re.search(r"\d", norm_q):
        return "calculation"
    if LIVE_HINTS.search(norm_q) and not (_HOW_TO.search(norm_q) and not _LIVE_ASK.search(norm_q)):
        return "live_data"
    if re.match(r"^(?:open|go to|navigate to|where is|where can i find)\b", norm_q.strip(), re.IGNORECASE):
        return "navigation"
    return "knowledge"


# An access question about a named screen ("Why can't I see the Payroll screen?"), not about an action or a file.
_NAMES_A_SCREEN = re.compile(r"\b(?:screen|page|module|menu|tab)\b", re.IGNORECASE)


def _format_access_check(data: dict[str, Any], language: Language) -> str:
    """Explain an access check in words staff can act on, by outcome."""
    role = data.get("activeRole") or {}
    role_label = str(role.get("roleName") or f"role {role.get('roleId')}")
    screens = data.get("matchedAuthorizedScreens") or []
    status = data.get("status")
    hinglish = language == "hinglish"
    lines = [f"### HIS Access Check (Branch {data.get('branchId')}, {role_label})"]
    if status == "available":
        names = ", ".join(f"**{s['title']}** (`/{s['route']}`)" for s in screens[:8])
        lines.append(
            f"Aapke current role mein yeh screen hai: {names}." if hinglish
            else f"Your current role has this screen: {names}."
        )
        lines.append(
            "Agar phir bhi nahi dikh rahi, to sahi branch aur role select karke dobara login karein; "
            "issue rahe to HIS admin se User Authorization check karwayein." if hinglish
            else "If you still cannot see it, confirm the selected branch and role, then sign out and back in; "
            "if it persists, ask your HIS admin to check User Authorization."
        )
    elif status == "screen_unconfirmed":
        lines.append(
            f"Yeh screen {role_label} ke menu mein nahi hai, isliye aap ise open nahi kar sakte." if hinglish
            else f"That screen is not in the {role_label} menu, so this role cannot open it."
        )
        lines.append(
            "HIS admin se **User Authorization** mein is role ko access dene ko kahein, ya woh role select karein jismein yeh access ho."
            if hinglish
            else "Ask your HIS admin to grant it to this role in **User Authorization**, or switch to a role that has it."
        )
    elif status == "capability_unconfirmed":
        lines.append(
            "Staff Chat menu mein hai, lekin chat permission confirm nahi ho saki. Admin se chat access check karwayein."
            if hinglish
            else "Staff Chat is in your menu, but the chat permission could not be confirmed. Ask your HIS admin to check chat access."
        )
    else:
        lines.append(
            f"Aapke role mein **{data.get('totalAuthorizedScreens', 0)}** screens hain. "
            f"Staff Chat: {'Haan' if data.get('canUseStaffChat') else 'Nahi'}." if hinglish
            else f"Your role has **{data.get('totalAuthorizedScreens', 0)}** screens. "
            f"Staff Chat: {'Yes' if data.get('canUseStaffChat') else 'No'}."
        )
    return "\n\n".join(lines)


def _format_tool_data_markdown(tool_name: str, result: dict[str, Any], language: Language) -> str:
    if not result.get("ok"):
        err = result.get("error", "UNAVAILABLE")
        if err == "TOOL_ACCESS_DENIED":
            req = ", ".join(result.get("required_routes") or [])
            return (
                f"Aapke current HIS role mein `{tool_name}` ke liye required access ({req}) nahi hai."
                if language == "hinglish"
                else f"Your current HIS role does not have permission for `{tool_name}` (requires: `{req}`)."
            )
        return f"Live HIS tool `{tool_name}` returned `{err}`."
    data = result.get("data") or {}
    if tool_name == "get_dashboard_summary":
        if not data.get("available"):
            return str(data.get("message") or "Dashboard metrics are currently unavailable.")
        return (
            f"### Branch Dashboard Summary (Branch {data.get('branchId')})\n"
            f"| Metric | Count |\n|---|---:|\n"
            f"| OPD Visits / Appointments | {data.get('opdAppointmentsOrVisits', 0)} |\n"
            f"| New admissions today | {data.get('newAdmissionsToday', 0)} |\n"
            f"| Discharges today | {data.get('dischargesToday', 0)} |\n"
        )
    if tool_name == "check_my_access":
        return _format_access_check(data, language)
    if tool_name == "get_pharmacy_stock_and_expiry":
        batches = data.get("batches") or []
        items = data.get("items") or []
        note = f"\n\n**Note:** {data['note']}" if data.get("note") else ""
        if batches:
            rows = ["### Pharmacy Batch & Expiry Summary", "| Item | Batch | Expiry | Days Left | Qty | MRP |", "|---|---|---|---:|---:|---:|"]
            for b in batches[:10]:
                qty = b.get("currentStock", b.get("availableQty", b.get("qty", "-")))
                rows.append(
                    f"| {b.get('itemName', b.get('itemId', '-'))} | {b.get('batchNo', '-')} | "
                    f"{str(b.get('expiryDate') or b.get('expiry') or '-')[:10]} | {b.get('daysToExpiry', '-')} | "
                    f"{qty} | {b.get('mrp', '-')} |"
                )
            return "\n".join(rows) + note
        return f"Found **{len(items)}** matching pharmacy items, with **{len(batches)}** expiring batch records." + note
    if tool_name == "get_ipd_beds_and_admissions":
        ipd_note = f"\n\n**Note:** {data['note']}" if data.get("note") else ""
        return (
            "### IPD Beds & Admissions\n"
            "| Metric | Count |\n|---|---:|\n"
            f"| Available beds | {data.get('availableBedsCount', 0)} |\n"
            f"| Admitted patients | {data.get('admittedPatientsCount', 0)} |"
            + ipd_note
        )
    if tool_name == "get_billing_and_dues":
        records = data.get("records") or data.get("dues") or []
        total_due = data.get("totalPendingAmount", data.get("totalDue"))
        header = "### Billing & Pending Dues"
        if total_due is not None:
            return f"{header}\n- **Pending Records:** {len(records)}\n- **Total Pending Dues:** ₹ {total_due}"
        return f"{header}\n- **Matching Billing Records:** {len(records)}"
    if tool_name == "calculate_his_values":
        calc_res = data.get("result") or {}
        lines = [f"### HIS Calculation Result (`{data.get('formula_type')}`)"]
        for k, v in calc_res.items():
            lines.append(f"- **{k}:** `{v}`")
        return "\n".join(lines)
    if tool_name == "get_screen_guide" and data.get("title"):
        summary_key = "summaryHinglish" if language == "hinglish" and data.get("summaryHinglish") else "summary"
        return f"### {data['title']}\n{str(data.get(summary_key) or '')[:900]}".rstrip()
    return _readable_result(tool_name, data)


_MAX_RESULT_LINES = 12


def _readable_result(tool_name: str, data: Any) -> str:
    """Any other tool result as short text: values shown plainly, lists as counts (never a raw JSON dump)."""
    if tool_name == "get_vendors" and isinstance(data, dict) and isinstance(data.get("vendors"), list):
        # Vendors read as names and details, never "Vendors: 1 record(s)" (owner's chat 2026-12-11).
        return vendors_text(data, hinglish=False)
    title = f"### Live HIS Result ({tool_name.replace('_', ' ')})"
    if not isinstance(data, dict):
        return f"{title}\n{str(data)[:400]}"
    lines = [title]
    for key, value in data.items():
        label = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", str(key)).replace("_", " ").capitalize()
        if isinstance(value, list):
            lines.append(f"- **{label}:** {len(value)} record(s)")
        elif isinstance(value, dict):
            lines.append(f"- **{label}:** {len(value)} detail(s)")
        elif value not in (None, ""):
            lines.append(f"- **{label}:** {str(value)[:160]}")
        if len(lines) > _MAX_RESULT_LINES:
            break
    return "\n".join(lines)


def _detect_training_route(
    question: str,
    current_route: str | None,
    authorized_routes: dict[str, Any],
    unauthorized_routes: set[str] | frozenset[str] = frozenset(),
) -> str | None:
    if not TRAINING_HINTS.search(question):
        return None
    names_unavailable_screen = bool(unauthorized_routes)
    for route, pattern in TRAINING_ROUTE_ALIASES:
        if pattern.search(question):
            if route in authorized_routes:
                return route
            names_unavailable_screen = True
    low_q = " ".join(re.findall(r"[a-z0-9]+", question.casefold()))
    best_match: tuple[int, str] | None = None
    for route, page in authorized_routes.items():
        title = getattr(page, "title", "") if not isinstance(page, dict) else str(page.get("title") or "")
        norm_title = " ".join(re.findall(r"[a-z0-9]+", title.casefold()))
        norm_route = " ".join(re.findall(r"[a-z0-9]+", route.casefold()))
        for candidate in (norm_title, norm_route):
            if candidate and len(candidate) >= 5 and candidate in low_q and (best_match is None or len(candidate) > best_match[0]):
                best_match = (len(candidate), route)
    if best_match is not None:
        return best_match[1]
    # Fall back to the open screen only when the question names no other screen. A screen outside the user's
    # role must get the access refusal alone, never a walkthrough of whatever happens to be open.
    if not names_unavailable_screen and current_route and current_route in authorized_routes:
        return current_route
    return None


def route_node(state: EnterpriseState, runtime: Runtime[EnterpriseRuntime]) -> dict[str, Any]:
    ctx = runtime.context
    question = normalize_his_typos(state["question"])
    scope = state["scope"]
    intent = classify_intent(question)
    unauthorized = ctx.rag.mentioned_unauthorized_routes(question, set(scope.authorized_routes))
    hub = training.match_training_hub(question)
    training_route = None if hub else _detect_training_route(
        question, state["current_route"], scope.authorized_routes, set(unauthorized))
    return {"intent": intent, "unauthorized_routes": unauthorized, "training_route": training_route,
            "training_hub": hub}


# A short message that points back ("after that", "uske baad", "and for IPD?") only makes sense with the last question.
_FOLLOW_UP = re.compile(
    r"\b(?:that|this|it|its|those|them|then|same|above|previous|next step|after that|and for|what about|"
    r"uske|iske|isme|usme|woh|wo|ye|yeh|phir|aage)\b",
    re.IGNORECASE,
)
FOLLOW_UP_MAX_WORDS = 9


def retrieval_query(question: str, history: list[dict[str, Any]]) -> str:
    """The text to search knowledge with: the question, plus the previous user question when this is a follow-up."""
    if len(question.split()) > FOLLOW_UP_MAX_WORDS or not _FOLLOW_UP.search(question):
        return question
    previous = next((str(turn.get("content") or "") for turn in reversed(history) if turn.get("role") == "user"), "")
    return f"{previous[:300]} {question}".strip() if previous else question


def retrieve_node(state: EnterpriseState, runtime: Runtime[EnterpriseRuntime]) -> dict[str, Any]:
    ctx = runtime.context
    scope = state["scope"]
    authorized = set(scope.authorized_routes)
    hits = ctx.rag.search(
        retrieval_query(state["question"], list(state.get("history") or [])),
        authorized_routes=authorized,
        language=state["language"],
        current_route=state["current_route"],
        published=state["published"],
        top_k=5,
    )
    tools = ctx.mcp.select_tools_for_query(state["question"], scope, max_tools=6)
    if state["intent"] == "access_diagnostics" and not any(t.name == "check_my_access" for t in tools):
        tools = [t for t in ctx.mcp.permitted_tools(scope) if t.name == "check_my_access"] + tools
    if state["intent"] == "write_proposal" and "appointment" in state["question"].casefold():
        existing = {t.name for t in tools}
        extra = [t for t in ctx.mcp.permitted_tools(scope) if t.name in ("get_doctors", "search_patients") and t.name not in existing]
        tools = extra + tools
    if state["intent"] == "live_data":
        if re.search(r"\b(?:briefing|operational status|hospital status|full overview|poora report|live summary)\b", state["question"], re.IGNORECASE):
            brief_names = ("get_dashboard_summary", "get_pharmacy_stock_and_expiry", "get_ipd_beds_and_admissions", "get_billing_and_dues")
            existing = {t.name for t in tools}
            extra = [t for t in ctx.mcp.permitted_tools(scope) if t.name in brief_names and t.name not in existing]
            tools = extra + tools
        if not tools:
            # Ensure relevant read tools are available even if keywords were phrased differently
            tools = [t for t in ctx.mcp.permitted_tools(scope) if t.kind in ("read", "diagnostic")][:6]
    return {"rag_hits": hits, "candidate_tools": tools[:6]}


_NUMBER = r"(\d+(?:\.\d+)?)"
_GST_ON_AMOUNT = (
    # "12% GST on 1500", "gst 12% of Rs 1500"
    re.compile(rf"(?:{_NUMBER}\s*%\s*gst|gst\s*(?:of\s*)?{_NUMBER}\s*%)\s*(?:on|of|for|par)\s*(?:rs\.?|inr|₹)?\s*{_NUMBER}",
               re.IGNORECASE),
    # "1500 par 18% GST", "on 1500 what is 12% gst"
    re.compile(rf"(?:rs\.?|inr|₹)?\s*{_NUMBER}\s*(?:par|pe|on|ka|ke|ki)\b\D{{0,20}}?{_NUMBER}\s*%\s*gst", re.IGNORECASE),
)


def _gst_on_amount(question: str) -> tuple[float, float] | None:
    """(GST %, amount) when the question asks for GST on a plain amount, else None."""
    m = _GST_ON_AMOUNT[0].search(question)
    if m:
        rate, amount = float(m.group(1) or m.group(2)), float(m.group(3))
    else:
        m = _GST_ON_AMOUNT[1].search(question)
        if not m:
            return None
        amount, rate = float(m.group(1)), float(m.group(2))
    return (rate, amount) if 0 < rate <= 28 and amount > 0 else None


def _gst_answer(rate: float, amount: float, result: dict[str, Any], hinglish: bool) -> str:
    split = result.get("tax_split") or {}

    def rs(value: Any) -> str:
        return f"₹{float(value):,.2f}".replace(".00", "")

    title = f"{rate:g}% GST {'par' if hinglish else 'on'} {rs(amount)}"
    return (
        f"### {title}\n| | Amount |\n|---|---:|\n"
        f"| {'Amount (GST se pehle)' if hinglish else 'Amount before GST'} | {rs(result['taxable_amount'])} |\n"
        f"| CGST ({rate / 2:g}%) | {rs(split.get('cgst', 0))} |\n"
        f"| SGST ({rate / 2:g}%) | {rs(split.get('sgst', 0))} |\n"
        f"| **GST** | **{rs(result['gst_amount'])}** |\n"
        f"| **{'Total (GST ke saath)' if hinglish else 'Total with GST'}** | **{rs(result['net_amount'])}** |\n\n"
        + ("Intra-state split (CGST + SGST). Inter-state bill par poora GST IGST hota hai."
           if hinglish else "Shown as an intra-state split (CGST + SGST). For an inter-state bill the whole GST is IGST.")
    )


_DOB_WORDS = re.compile(r"\b(?:dob|date\s+of\s+birth|birth\s*date|janam\s*(?:tithi|din|date)|janm\w*)\b", re.IGNORECASE)
_AGE_WORDS = re.compile(r"\b(?:age|umar|umr|aayu)\b", re.IGNORECASE)
_AGE_PART = re.compile(
    r"\b(\d{1,3})\s*(years?|yrs?|y|saal|sal|varsh|months?|mahine|mahina|mths?|days?|din)\b", re.IGNORECASE)
_AGE_ONLY = re.compile(r"\bage\s*(?:is|of|=|:)?\s*(\d{1,3})\b", re.IGNORECASE)
_DATE_IN_TEXT = re.compile(r"\b(\d{4}-\d{2}-\d{2}|\d{1,2}[-/.]\d{1,2}[-/.]\d{4})\b")


def _age_dob_request(question: str) -> tuple[str, dict[str, Any]] | None:
    """("age_from_dob" | "dob_from_age", params) when the question gives the numbers to convert, else None."""
    if not _DOB_WORDS.search(question):
        return None
    when = _DATE_IN_TEXT.search(question)
    if when and _AGE_WORDS.search(question):
        iso = guided_form.normalize_date(when.group(1))
        return ("age_from_dob", {"dob": iso}) if iso else None
    if when:
        return None
    parts = {"years": 0, "months": 0, "days": 0}
    for number, unit in _AGE_PART.findall(question):
        u = unit.casefold()
        key = "months" if u.startswith(("mon", "mah", "mth")) else "days" if u.startswith(("day", "din")) else "years"
        parts[key] = int(number)
    if not any(parts.values()):
        m = _AGE_ONLY.search(question)
        if not m:
            return None
        parts["years"] = int(m.group(1))
    return "dob_from_age", {k: v for k, v in parts.items() if v}


def _age_dob_answer(formula: str, params: dict[str, Any], result: dict[str, Any], hinglish: bool) -> str:
    today = date.today().strftime("%d-%m-%Y")
    if formula == "dob_from_age":
        dob = date.fromisoformat(str(result["dob"])).strftime("%d-%m-%Y")
        age = " ".join(f"{params[k]} {k if params[k] != 1 else k[:-1]}" for k in ("years", "months", "days")
                       if params.get(k))
        return (f"### Age {age} → DOB **{dob}**\nAaj ({today}) se calculate kiya. Patient Registration mein age "
                "daalne par HIS yahi DOB khud bhar deta hai; asli janam tithi pata ho to woh daalein."
                if hinglish else
                f"### Age {age} → date of birth **{dob}**\nCalculated from today ({today}). Patient Registration "
                "fills this DOB when you type the age; if the real date of birth is known, enter that instead.")
    dob = date.fromisoformat(str(params["dob"])).strftime("%d-%m-%Y")
    y, m, d = result["age_years"], result["age_months"], result["age_days"]
    return (f"### DOB {dob} → age **{y} saal {m} mahine {d} din**\nAaj ({today}) ke hisaab se."
            if hinglish else
            f"### DOB {dob} → age **{y} years {m} months {d} days**\nAs of today ({today}).")


async def _try_deterministic_tool_call(
    state: EnterpriseState,
    ctx: EnterpriseRuntime,
) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
    """Run direct deterministic tool calls when intent and parameters are unambiguous."""
    q = state["question"]
    intent = state["intent"]
    scope = state["scope"]
    tools = {t.name: t for t in state.get("candidate_tools", [])}
    executed: list[dict[str, Any]] = []
    preview: dict[str, Any] | None = None

    gst = _gst_on_amount(q)
    if intent == "access_diagnostics" and "check_my_access" in tools:
        res = await ctx.mcp.execute_read_or_calc("check_my_access", {"feature_name": q[:80]}, scope)
        executed.append({"tool": "check_my_access", "arguments": {"feature_name": q[:80]}, "result": res})
    elif gst and "calculate_his_values" in tools:
        # "12% GST on 1500": the HIS line formula with qty 1 and rate = MRP = amount, as the tool describes.
        rate, amount = gst
        calc_args = {"formula_type": "grn_line", "params": {"qty": 1, "rate": amount, "mrp": amount, "gst_per": rate}}
        res = await ctx.mcp.execute_read_or_calc("calculate_his_values", calc_args, scope)
        executed.append({"tool": "calculate_his_values", "arguments": calc_args, "result": res})
    elif intent == "live_data":
        if re.search(r"\b(?:briefing|operational status|hospital status|full overview|poora report|live summary)\b", q, re.IGNORECASE):
            brief_calls: list[tuple[str, dict[str, Any]]] = []
            for tool_name, call_args in (
                ("get_dashboard_summary", {}),
                ("get_pharmacy_stock_and_expiry", {"search": "", "expiring_within_days": 60}),
                ("get_ipd_beds_and_admissions", {}),
                ("get_billing_and_dues", {}),
            ):
                if tool_name in tools:
                    brief_calls.append((tool_name, call_args))
            if brief_calls:
                results = await asyncio.gather(
                    *(ctx.mcp.execute_read_or_calc(name, call_args, scope) for name, call_args in brief_calls),
                    return_exceptions=True,
                )
                for (name, call_args), res_item in zip(brief_calls, results, strict=True):
                    if isinstance(res_item, dict):
                        executed.append({"tool": name, "arguments": call_args, "result": res_item})
        elif "get_dashboard_summary" in tools and re.search(r"\b(?:admit|admission|discharge|visit|dashboard|today|aaj)\b", q, re.IGNORECASE):
            res = await ctx.mcp.execute_read_or_calc("get_dashboard_summary", {}, scope)
            executed.append({"tool": "get_dashboard_summary", "arguments": {}, "result": res})
        elif (
            "get_pharmacy_stock_and_expiry" in tools
            and not (_FIELD_OR_RULE_QUESTION.search(q) and not re.search(r"\b(?:expir\w*|batch\w*|near\s*expiry)\b", q, re.IGNORECASE))
            and re.search(r"\b(?:medicine|pharmacy|expir\w*|batches|current stock|stock check)\b", q, re.IGNORECASE)
        ):
            pharm_args: dict[str, Any] = {"search": ""}
            if (window := expiry_window(q)) is not None:
                pharm_args["expiring_within_days"] = window
            res = await ctx.mcp.execute_read_or_calc("get_pharmacy_stock_and_expiry", pharm_args, scope)
            executed.append({"tool": "get_pharmacy_stock_and_expiry", "arguments": pharm_args, "result": res})
        elif "get_ipd_beds_and_admissions" in tools and re.search(r"\b(?:bed|ward|ipd|admitted)\b", q, re.IGNORECASE):
            res = await ctx.mcp.execute_read_or_calc("get_ipd_beds_and_admissions", {}, scope)
            executed.append({"tool": "get_ipd_beds_and_admissions", "arguments": {}, "result": res})
        elif "get_lab_tat_summary" in tools and re.search(r"\b(?:lab|tat|sample|pathology)\b", q, re.IGNORECASE):
            res = await ctx.mcp.execute_read_or_calc("get_lab_tat_summary", {}, scope)
            executed.append({"tool": "get_lab_tat_summary", "arguments": {}, "result": res})
        elif "get_staff_chat_overview" in tools and re.search(r"\b(?:staff chat|conversation|contacts)\b", q, re.IGNORECASE):
            res = await ctx.mcp.execute_read_or_calc("get_staff_chat_overview", {}, scope)
            executed.append({"tool": "get_staff_chat_overview", "arguments": {}, "result": res})
    elif intent == "write_proposal" and "appointment" in q.lower() and "get_doctors" in tools:
        res = await ctx.mcp.execute_read_or_calc("get_doctors", {}, scope)
        executed.append({"tool": "get_doctors", "arguments": {}, "result": res})
    return executed, preview


def _response(answer_text: str, *, outcome: str, provider: str, follow_ups: list[str] | None = None,
              **extra: Any) -> dict[str, Any]:
    return {
        "tool_results": [], "approval_preview": None, "ui_actions": [], "task_state": None, "citations": [],
        "suggested_routes": [], "answer_text": answer_text, "follow_ups": follow_ups or [], "provider_used": provider,
        "outcome": outcome, "done": True,
    } | extra


_MASH_MIN_LETTERS = 4
_MASH_MAX_VOWEL_SHARE = 0.25
_MASH_MAX_WORDS = 4


def looks_like_keyboard_mash(question: str, rag: PlatformHybridRAG | None) -> bool:
    """Random key presses ("asdfgh qwerty"): a few long, nearly vowel-free words the platform knowledge never uses.

    Kept narrow on purpose: names ("Gaurav Maurya") have vowels, and codes (GRN, OPD, UHID) are short or known.
    """
    words = question.split()
    if not words or len(words) > _MASH_MAX_WORDS or rag is None:
        return False
    for word in words:
        if not word.isalpha() or len(word) < _MASH_MIN_LETTERS or rag.knows_word(word):
            return False
        vowels = sum(ch in "aeiouAEIOU" for ch in word)
        if vowels / len(word) >= _MASH_MAX_VOWEL_SHARE:
            return False
    return True


async def guard_node(state: EnterpriseState, runtime: Runtime[EnterpriseRuntime]) -> dict[str, Any]:
    """Deterministic steps that must run before any model: guided workflows and screen-access refusals."""
    ctx = runtime.context
    scope = state["scope"]
    language = state["language"]
    conv_id = state.get("conversation_id")
    command = parse_memory_command(state["question"])
    if command is not None:
        # Remember / recall / forget are handled in code so the note is stored exactly and only for this scope.
        changed = 0
        if command[0] == "remember":
            ctx.store.add_memory(state["scope_key"], command[1])
        elif command[0] == "forget":
            changed = ctx.store.forget_memory(state["scope_key"], command[1])
        memories = ctx.store.list_memory(state["scope_key"])
        follow_ups = ["What do you remember about me?"] if command[0] != "recall" else []
        return _response(memory_answer(command, memories, changed=changed, hinglish=language == "hinglish"),
                         outcome="grounded", provider="memory", follow_ups=follow_ups)
    hinglish = language == "hinglish"
    in_form = bool(conv_id and ctx.store.get_workflow_state(conv_id, state["scope_key"]))
    talk = None if in_form else small_talk_reply(state["question"], hinglish=hinglish)
    if talk is not None:
        # "Thank you." got a Write Off Generation SOP from the knowledge search (owner's chat 2026-12-11).
        return _response(talk[0], outcome="grounded", provider="small_talk", follow_ups=talk[1])
    if not in_form and asks_capabilities(state["question"]):
        # "What can you do?" is answered from the role's menu and the capability registry, never guessed.
        screens = {route: page.title for route, page in scope.authorized_routes.items()}
        data_titles = [s.title for s in ctx.mcp.permitted_tools(scope) if s.kind in _INTENT_TOOL_KINDS]
        cap_text, cap_follow = capability_answer(screens, data_titles, state.get("current_route"), hinglish=hinglish)
        return _response(cap_text, outcome="grounded", provider="capabilities", follow_ups=cap_follow)
    if is_repeated_noise(state["question"]):
        # "OPD, OPD, OPD ...": the microphone repeating noise is not a request for the dashboard.
        return _response(noise_reply(state["question"], hinglish=hinglish), outcome="grounded", provider="guard")
    if conv_id and resumes_cancelled_form(state["question"],
                                          ctx.store.cancelled_workflow_route(conv_id, state["scope_key"]),
                                          state.get("current_route"), state.get("ui_context")):
        ctx.store.resume_workflow_state(conv_id, state["scope_key"])
    vendor_shown = vendor_just_shown(state.get("history")) is not None
    several = (split_vendor_changes(state["question"])
               or (split_followup_changes(state["question"]) if vendor_shown else None)) if (
        not state.get("understood") and (vendor_shown or state["current_route"] == VENDOR_ROUTE)) else None
    if several:
        # "update rrb email to a@b.in and credit days to 30": each change through the vendor desk, one screen edit.
        replies = [await guard_node(cast(EnterpriseState, {**state, "question": c, "understood": True}), runtime)
                   for c in several]
        if all(r.get("done") for r in replies):
            return _merge_fills(replies[0], replies[1:])
    if (vendor_shown and (
            parse_vendor_followup(state["question"]) is not None
            or answers_vendor_question(state["question"], state.get("history")) is not None)) or (
            (vendor_shown or state["current_route"] == VENDOR_ROUTE)
            and parse_named_vendor_edit(state["question"]) is not None):
        # "change contact no to ..." right after a vendor was shown is about that vendor, not a User Master edit
        # (owner's chat 2026-12-11: the user workflow took it and answered "couldn't find user `that user`").
        vendor = await VendorDesk(ctx.mcp, ctx.store).handle(
            state["question"], scope=scope, scope_key=state["scope_key"], hinglish=language == "hinglish",
            history=state.get("history"), current_route=state["current_route"])
        if vendor is not None:
            return _response(vendor.pop("answer"), **vendor)
    po_source = parse_po_source(state["question"])
    if po_source is not None:
        # "check low stock and prepare a PO": the screen's own ROL / PR buttons pick the items (Phase 4).
        po = po_source_reply(po_source[0], po_source[1], scope, hinglish=language == "hinglish")
        return _response(po.pop("answer"), **po)
    po_request = parse_po_request(state["question"])
    if po_request is not None:
        # "create PO for vendor rrb: paracetamol 100": rows typed into the screen in code; the user presses Save.
        po = po_reply(po_request, scope, hinglish=language == "hinglish")
        return _response(po.pop("answer"), **po)
    targets = navigation_target(state["question"], scope.authorized_routes)
    if targets:
        # "Open Patient Registration": the user's menu answers it in code; only their own screens can match. Before the
        # guided workflows: "open User Master" is not "create a user" (voice test 2026-12-12).
        nav = navigation_reply(targets, scope.authorized_routes, hinglish=language == "hinglish")
        return _response(nav.answer, outcome="grounded", provider="navigation",
                         follow_ups=nav.follow_ups, ui_actions=nav.ui_actions,
                         suggested_routes=targets)
    run_legacy = (
        ctx.legacy_workflows
        or bool(conv_id and ctx.store.get_workflow_state(conv_id, state["scope_key"]))
        or starts_guided_form(state["question"], state.get("current_route"), state.get("ui_context"),
                              scope.authorized_routes)
    )
    wf = WorkflowOutcome(handled=False) if not run_legacy else await handle_interactive_workflow(
        question=state["question"],
        language=language,
        scope=scope,
        scope_key=state["scope_key"],
        conv_id=state.get("conversation_id"),
        ui_context=state.get("ui_context"),
        store=ctx.store,
        mcp=ctx.mcp,
        # Guided workflows collect patient and user details, so they only ever use the private model (or none).
        model=ctx.workflow_model,
        intent=str(state.get("intent") or "knowledge"),
        rag=ctx.rag,
        current_route=state.get("current_route"),
        vendor_context=vendor_shown,
    )
    if wf.handled:
        if wf.outcome == "denied":
            return _response(wf.answer, outcome="denied", provider="rbac_policy",
                             follow_ups=["Check my HIS permissions"])
        return _response(
            wf.answer, outcome="grounded", provider="private" if ctx.workflow_model else "workflow_agent",
            follow_ups=wf.follow_ups or [], tool_results=wf.tools_used or [], approval_preview=wf.approval_preview,
            ui_actions=wf.ui_actions or [], task_state=wf.task_state, suggested_routes=wf.suggested_routes or [],
        )


    vendor = await VendorDesk(ctx.mcp, ctx.store).handle(state["question"], scope=scope, scope_key=state["scope_key"],
                                                          hinglish=language == "hinglish",
                                                          history=state.get("history"),
                                                          current_route=state["current_route"])
    if vendor is not None:
        # List / view / edit / (de)activate a vendor in code: a lookup and a short reply, not a 45-120 s model loop.
        return _response(vendor.pop("answer"), **vendor)

    explained = meaning_answer(state["question"], language)
    if explained is not None:
        # "What is drug licence?": a reviewed meaning at once, not a 20 s model answer that may guess.
        return _response(explained, outcome="grounded", provider="glossary")

    if looks_like_keyboard_mash(state["question"], ctx.rag):
        # Nothing to look up: asking again is instant, a model loop over it took 73 s (QA 2026-12-09).
        rephrase = ("Mujhe yeh samajh nahi aaya. Kya aap dobara likh sakte hain? Jaise screen, kaam ya record ka naam."
                 if language == "hinglish" else
                 "I couldn't understand that. Could you rephrase it? For example, name the screen, task or record.")
        return _response(rephrase, outcome="grounded", provider="guard",
                         follow_ups=["What can you help me with?", "Which screens can I open?",
                                     "Give me today's dashboard summary"])

    # With a model that can read intent, "medicines going to expire soon" is understood first; the "did you mean"
    # reply is only for what it could not read (understand_node).
    can_understand = (ctx.chat_model is not None and getattr(ctx.chat_model, "supports_json", False)
                      and not state.get("understood") and worth_understanding(state["question"]))
    unclear = None if can_understand else unclear_reply(state["question"], scope.authorized_routes,
                                                        hinglish=language == "hinglish")
    if unclear is not None:
        # "Vendor may be around here.": a screen but no task. Asking beats a guessed task (owner's chat 2026-12-11).
        return _response(unclear[0], outcome="grounded", provider="guard", follow_ups=unclear[1],
                         suggested_routes=unclear[2])

    gst = _gst_on_amount(state["question"])
    if gst and "calculate_his_values" in {t.name for t in ctx.mcp.permitted_tools(scope)}:
        # Money is calculated in code: given the tool, the model left out the MRP and asked staff for it.
        rate, amount = gst
        calc_args = {"formula_type": "grn_line", "params": {"qty": 1, "rate": amount, "mrp": amount, "gst_per": rate}}
        res = await ctx.mcp.execute_read_or_calc("calculate_his_values", calc_args, scope)
        if res.get("ok"):
            return _response(_gst_answer(rate, amount, res["data"]["result"], language == "hinglish"),
                             outcome="grounded", provider="calculator",
                             tool_results=[{"tool": "calculate_his_values", "arguments": calc_args, "result": res}])

    age_dob = _age_dob_request(state["question"])
    if age_dob and "calculate_his_values" in {t.name for t in ctx.mcp.permitted_tools(scope)}:
        # Dates are calculated in code: the model guessed "1979-01-01 (example)" from a wrong today (UI test 2026-12-09).
        formula, params = age_dob
        calc_args = {"formula_type": formula, "params": params}
        res = await ctx.mcp.execute_read_or_calc("calculate_his_values", calc_args, scope)
        if res.get("ok"):
            return _response(_age_dob_answer(formula, params, res["data"]["result"], language == "hinglish"),
                             outcome="grounded", provider="calculator",
                             tool_results=[{"tool": "calculate_his_values", "arguments": calc_args, "result": res}])

    if state["intent"] == "access_diagnostics" and "check_my_access" in {t.name for t in ctx.mcp.permitted_tools(scope)}:
        # The role's menu answers this exactly; the model guessed the role instead of checking (UI test 2026-12-09).
        access_args = {"feature_name": state["question"][:80]}
        res = await ctx.mcp.execute_read_or_calc("check_my_access", access_args, scope)
        data = res.get("data") or {}
        if res.get("ok") and (data.get("status") == "available" or (
                data.get("status") == "screen_unconfirmed" and _NAMES_A_SCREEN.search(state["question"]))):
            return _response(_format_access_check(data, language), outcome="grounded", provider="access_check",
                             tool_results=[{"tool": "check_my_access", "arguments": access_args, "result": res}])

    hub = state.get("training_hub")
    if hub:
        # Process and catalog training opens the Training Center; locked stages are listed, never linked.
        reply = training.hub_answer(hub, scope.authorized_routes, ctx.mcp.screen_guides, language == "hinglish")
        if reply is not None:
            return _response(reply[0], outcome="grounded", provider="training_engine", follow_ups=reply[1])

    ui_context = state.get("ui_context") or {}
    if ui_context.get("visibleFields") and asks_screen_review(state["question"]):
        # Reviewing the open form is deterministic: on-screen errors, empty required fields, rules, next step.
        answer, follow_ups = review_screen(state.get("current_route"), ui_context, scope.authorized_routes,
                                           ctx.mcp.screen_guides, hinglish=language == "hinglish")
        return _response(answer, outcome="grounded", provider="screen_review", follow_ups=follow_ups)

    unauthorized = state.get("unauthorized_routes") or []
    if unauthorized and state["intent"] != "access_diagnostics":
        names = ", ".join(f"`/{r}`" for r in unauthorized[:4])
        msg = (
            f"Aapke current HIS role (Branch {scope.branch_id}, Role {scope.role_id}) mein {names} ka access nahi hai. "
            "Admin se User Authorization mein menu/rights assign karwayein."
            if language == "hinglish"
            else f"Your current HIS role (Branch {scope.branch_id}, Role {scope.role_id}) does not have access to {names}. "
                 "Please ask your HIS administrator to enable this screen in User Authorization."
        )
        return _response(msg, outcome="denied", provider="rbac_policy",
                         follow_ups=["Why don't I have access to this screen?", "Which screens can I open?"])
    if ctx.chat_model is None:
        next_step = "fallback"
    elif can_understand:
        next_step = "understand"
    else:
        next_step = "agent"
    return {"done": False, "tool_results": [], "approval_preview": None, "model_calls": 0, "next_step": next_step}


_INTENT_TOOL_KINDS = ("read", "diagnostic")


def _tool_summary(spec: McpToolSpec) -> str:
    first = re.split(r"(?<=[.!?])\s", spec.description.strip(), maxsplit=1)[0]
    return f"{spec.title}. {first}"[:160]


def _merge_fills(first: dict[str, Any], others: list[dict[str, Any]]) -> dict[str, Any]:
    """One screen edit with several changes: the later desk replies' values join the first reply's fill."""
    fills = [a for a in first.get("ui_actions") or [] if a.get("type") == "fill_fields"]
    if not fills:
        return first
    refused: list[str] = []
    for other in others:
        other_fills = [a for a in other.get("ui_actions") or [] if a.get("type") == "fill_fields"]
        for action in other_fills:
            fills[-1]["fields"] = dict(fills[-1].get("fields") or {}) | dict(action.get("fields") or {})
        if not other_fills and other.get("answer_text"):
            refused.append(str(other["answer_text"]))  # e.g. an invalid phone: say why it was not filled
    labels = ", ".join(f"**{k}**" for k in fills[-1]["fields"])
    extra = "".join(f"\n\n{text}" for text in refused)
    first["answer_text"] = f"{first.get('answer_text', '')}\n\nFilled on screen: {labels}.{extra}".strip()
    return first


DEFAULT_EXPIRY_WINDOW_DAYS = 90  # "expiring soon" with no number
MAX_EXPIRY_WINDOW_DAYS = 730  # get_pharmacy_stock_and_expiry's schema maximum
_EXPIRY_SPAN_RE = re.compile(
    r"\b(\d{1,3})\s*(days?|din|weeks?|hafte|haftay|months?|mahine|mahina|years?|saal)\b", re.IGNORECASE)
_EXPIRY_UNIT_DAYS = {"d": 1, "w": 7, "h": 7, "m": 30, "y": 365, "s": 365}


def expiry_window(question: str) -> int | None:
    """Days ahead to look for expiring batches: the number the user said ("in 3 weeks" = 21), else 90 when they ask
    about expiry, else None (a plain stock question shows every batch)."""
    span = _EXPIRY_SPAN_RE.search(question)
    if span:
        unit = span.group(2).casefold()
        days = int(span.group(1)) * (1 if unit.startswith("din") else _EXPIRY_UNIT_DAYS[unit[0]])
        return max(1, min(days, MAX_EXPIRY_WINDOW_DAYS))
    if re.search(r"expir", question, re.IGNORECASE):
        return DEFAULT_EXPIRY_WINDOW_DAYS
    return None


async def _answer_live_data(state: EnterpriseState, ctx: EnterpriseRuntime, intent: Intent) -> dict[str, Any] | None:
    """Run the read tools the request named and answer from HIS data in code; None if none of them worked."""
    scope = state["scope"]
    results: list[dict[str, Any]] = []
    for name in intent.tools:
        spec = ctx.mcp.get_spec(name)
        if spec is None or spec.kind not in _INTENT_TOOL_KINDS or not ctx.mcp.is_permitted(spec, scope):
            continue
        props = (spec.input_schema or {}).get("properties") or {}
        args: dict[str, Any] = {}
        days_key = next((k for k in props if "days" in k), None)
        # The window is the user's own number (or the expiry default), never one the model filled in: the local
        # model put 30 for "expiring soon" and 7 for "show medicine stock" (live 2026-12-12), hiding batches.
        if days_key and (window := expiry_window(state["question"])) is not None:
            args[days_key] = window
        if name == "check_my_access":
            args = {"feature_name": state["question"][:80]}
        ctx.emit({"type": "tool", "name": spec.name, "title": spec.title})
        res = await ctx.mcp.execute_read_or_calc(name, args, scope)
        if res.get("ok"):
            results.append({"tool": name, "arguments": args, "result": res})
    if not results:
        return None
    return _deterministic_answer(state, results, None, "intent")


async def understand_node(state: EnterpriseState, runtime: Runtime[EnterpriseRuntime]) -> dict[str, Any]:
    """Read the request into structured intent (one short model call) and let code act on it.

    Desk intents become the plain commands the vendor / PO / navigation / form desks already parse, so their
    validation, RBAC and "the user presses Save" rules apply unchanged. Anything else continues to the agent.
    """
    ctx = runtime.context
    scope = state["scope"]
    model = ctx.chat_model
    to_agent: dict[str, Any] = {"understood": True, "next_step": "agent"}
    if model is None:
        return to_agent
    screens = {route: page.title for route, page in scope.authorized_routes.items()}
    tools = {s.name: _tool_summary(s) for s in ctx.mcp.permitted_tools(scope) if s.kind in _INTENT_TOOL_KINDS}
    ctx.emit({"type": "status", "stage": "thinking"})
    try:
        intent = await extract_intent(cast(Any, model), state["question"], screens=screens, tools=tools,
                                      hints=screen_hints(screens),
                                      current_task=current_task(list(state.get("history") or [])),
                                      current_screen=state.get("current_route"),
                                      # RequestModel limits generation itself, after the queue (native_workspace).
                                      timeout=None if hasattr(model, "queue") else INTENT_TIMEOUT_S)
    except IntentUnavailable as exc:
        # The model is busy or down: asking the agent would wait for the same model again, and the guide fallback
        # answered "correct the postal code of rrb" with an IPD Billing SOP (live 2026-12-12). The chat endpoint turns
        # ModelBusy into WORKSPACE_MODEL_BUSY: the panel says "HIS AI is busy" and keeps the question for a retry.
        raise ModelBusy from exc
    hinglish = state["language"] == "hinglish"
    if intent is None or intent.intent == "unclear":
        unclear = unclear_reply(state["question"], scope.authorized_routes, hinglish=hinglish)
        if unclear is not None:
            return _response(unclear[0], outcome="grounded", provider="guard", follow_ups=unclear[1],
                             suggested_routes=unclear[2]) | to_agent
        return to_agent
    if intent.intent == "navigate" and intent.screen:
        # Opened directly: re-sending "open User Master" let the guided user workflow read it as "create a user"
        # (live 2026-12-12 on Groq). extract_intent already limited the screen to the user's own menu.
        nav = navigation_reply([intent.screen], scope.authorized_routes, hinglish=hinglish)
        return _response(nav.answer, outcome="grounded", provider="navigation", follow_ups=nav.follow_ups,
                         ui_actions=nav.ui_actions, suggested_routes=[intent.screen]) | to_agent
    if intent.intent == "training" and intent.screen:
        title = screens[intent.screen]
        text = (f"**{title}** ki training shuru kar rahi hoon." if hinglish else f"Starting the **{title}** training.")
        return _response(text, outcome="grounded", provider="intent", training_route=intent.screen) | to_agent
    if intent.intent == "live_data" and intent.tools:
        answered = await _answer_live_data(state, ctx, intent)
        if answered is not None:
            return answered | to_agent
        return to_agent
    if intent.source and not po_source_stated(state["question"], intent.source):
        intent = intent.model_copy(update={"source": None})  # a screen button press needs the user's own words
    commands = desk_commands(intent, screens)
    if not commands:
        return to_agent
    replies: list[dict[str, Any]] = []
    for command in commands:
        reply = await guard_node(cast(EnterpriseState, {**state, "question": command, "understood": True}), runtime)
        if not reply.get("done"):
            return to_agent
        replies.append(reply)
    return _merge_fills(replies[0], replies[1:]) | to_agent


async def agent_node(state: EnterpriseState, runtime: Runtime[EnterpriseRuntime]) -> dict[str, Any]:
    """One call to the private chat model. It either answers or requests tool calls."""
    ctx = runtime.context
    assert ctx.chat_model is not None
    calls_made = state.get("model_calls", 0)
    if calls_made >= AGENT_MAX_MODEL_CALLS:
        return {"loop_status": "exhausted"}
    scope = state["scope"]
    messages = list(state.get("messages") or [])
    if not messages:
        conv_id = state.get("conversation_id")
        messages = build_messages(
            question=state["question"],
            language=state["language"],
            history=state.get("history", []),
            current_route=state["current_route"],
            training_route=state.get("training_route"),
            ui_context=state.get("ui_context"),
            recent_activity=ctx.store.recent_activity_logs(limit=6, scope_key=state["scope_key"]),
            paused_workflow=ctx.store.get_workflow_state(conv_id, state["scope_key"]) if conv_id else None,
            hits=state.get("rag_hits") or [],
            scope=scope,
            memories=[m["text"] for m in ctx.store.list_memory(state["scope_key"])],
            earlier=earlier_topics(state.get("history", []),
                                   keep_last=len(history_window(state.get("history", [])))),
        )
    specs = ctx.mcp.permitted_tools(scope)
    tool_names = {s.name for s in specs} | {FINAL_ANSWER}
    gate = StreamGate(lambda text: ctx.emit({"type": "delta", "text": text}), tool_names)

    ctx.emit({"type": "status", "stage": "thinking"})
    try:
        if ctx.events is not None:
            if streams_tool_args(ctx.chat_model):
                turn = await cast(ToolArgsStreamingModel, ctx.chat_model).chat(
                    messages, tool_definitions(specs), on_text=gate.feed, on_tool_args=gate.tool_args)
            else:
                turn = await ctx.chat_model.chat(messages, tool_definitions(specs), on_text=gate.feed)
            gate.flush()
        else:
            turn = await ctx.chat_model.chat(messages, tool_definitions(specs))
    except (httpx.HTTPError, TimeoutError, ValueError) as exc:
        # Type and HTTP status only: the message or response body may echo the question.
        status_code = exc.response.status_code if isinstance(exc, httpx.HTTPStatusError) else None
        log.warning("Answer model call failed (%s, status %s); using the deterministic answer",
                    type(exc).__name__, status_code)
        if gate.sent or gate.answer_sent:
            ctx.emit({"type": "reset"})
        return {"loop_status": "error", "model_calls": calls_made + 1, "model_limited": is_usage_limit(exc)}
    if not turn.tool_calls and turn.content:
        written = text_tool_calls(turn.content, tool_names)
        if written:  # the model wrote its tool call as text; run it like a native call
            turn = ChatTurn(content="", tool_calls=tuple(written))
    # A streamed final_answer is the answer itself; anything else streamed before tool calls is withdrawn.
    answer_shown = gate.answer_sent and any(
        c.name == FINAL_ANSWER and c.error is None and final_from_call(c, set()) is not None for c in turn.tool_calls)
    if (gate.sent and (turn.tool_calls or not turn.content)) or (gate.answer_sent and not answer_shown):
        ctx.emit({"type": "reset"})  # text before tool calls is the model thinking aloud, not the answer
    if not turn.tool_calls:
        if not turn.content:
            log.warning("Answer model returned neither text nor a tool call; using the deterministic answer")
            return {"loop_status": "error", "model_calls": calls_made + 1}
        return _final(state, turn.content, [], [], ctx.provider_label)
    messages.append(assistant_message(turn.content, turn.tool_calls))
    return {"messages": messages, "pending_calls": turn.tool_calls, "model_calls": calls_made + 1,
            "loop_status": "continue"}


async def tools_node(state: EnterpriseState, runtime: Runtime[EnterpriseRuntime]) -> dict[str, Any]:
    ctx = runtime.context
    for call in state.get("pending_calls") or ():
        spec = ctx.mcp.get_spec(call.name)
        if spec is not None:
            ctx.emit({"type": "tool", "name": spec.name, "title": spec.title})
    step = await execute_calls(state.get("pending_calls") or (), mcp=ctx.mcp, scope=state["scope"],
                               store=ctx.store, scope_key=state["scope_key"],
                               prior_results=list(state.get("tool_results") or []))
    tool_results = list(state.get("tool_results") or []) + step.tool_results
    if step.final is not None:
        return _final(state | {"tool_results": tool_results}, step.final["answer"], step.final["follow_ups"],
                      step.final["ui_actions"], ctx.provider_label)
    if step.approval_preview is not None:
        preview = step.approval_preview
        answer = (f"### Confirmation Required\n{preview['summary']}\n\n"
                  "Review the details below and click **Confirm & Execute** to run this operation in HIS.")
        return _finalize_response(answer_text=answer, hits=state.get("rag_hits") or [], tool_results=tool_results,
                                  current_route=state.get("current_route") or "", question=state["question"],
                                  approval_preview=preview, scope=state["scope"], language=state["language"],
                                  provider_used=ctx.provider_label) | {"done": True, "pending_calls": (),
                                                              "ui_actions": step.ui_actions}
    return {"messages": list(state.get("messages") or []) + step.messages, "tool_results": tool_results,
            "pending_calls": (), "choice_options": step.choice_options}


# A model reply claiming a change happened. Changes only ever run after the user confirms an approval card, so in
# a model answer such a claim is always false (owner's vendor chat 2026-12-09: "successfully saved", no write).
_CHANGE_CLAIM_RE = re.compile(
    r"\b(?:successfully\s+(?:saved|created|added|updated|registered|deleted)|"
    r"(?:has|have)\s+been\s+(?:successfully\s+)?(?:saved|created|added|updated|registered|deleted)|"
    r"(?:saved|created|added|updated)\s+successfully|save\s+ho\s+gaya|add\s+ho\s+gaya|"
    # "The vendor is now saved in the system" (owner's vendor chat 2026-12-10)
    r"(?:is|are|was|were|has|have)\s+(?:been\s+)?now\s+(?:saved|created|added|updated|registered)|"
    r"now\s+(?:saved|created|added|registered)\s+(?:in|to)\s+(?:the\s+)?(?:system|his))\b",
    re.IGNORECASE,
)


def _without_false_change_claims(answer: str, hinglish: bool) -> str:
    if not _CHANGE_CLAIM_RE.search(answer):
        return answer
    honest = ("**Abhi kuch save nahi hua hai.** Main Save nahi daba sakta: form check karke **Save** khud dabayein."
              if hinglish else
              "**Nothing has been saved.** I can't press Save for you: check the form and click **Save** yourself.")
    kept = [line for line in answer.splitlines() if not _CHANGE_CLAIM_RE.search(line)]
    return honest + ("\n\n" + "\n".join(kept).strip() if "".join(kept).strip() else "")


def _final(state: EnterpriseState, answer: str, follow_ups: list[str], ui_actions: list[dict[str, Any]],
           provider: str) -> dict[str, Any]:
    answer = _without_false_change_claims(answer, state["language"] == "hinglish")
    # While a form field is being asked, its valid values are the useful quick replies.
    if state.get("choice_options"):
        follow_ups = list(dict.fromkeys(state["choice_options"]))[:6]
    resp = _finalize_response(answer_text=answer, hits=state.get("rag_hits") or [],
                              current_route=state.get("current_route") or "", question=state["question"],
                              tool_results=list(state.get("tool_results") or []), approval_preview=None,
                              scope=state["scope"], language=state["language"], provider_used=provider,
                              follow_ups=follow_ups)
    return resp | {"ui_actions": ui_actions, "done": True, "pending_calls": ()}


async def fallback_node(state: EnterpriseState, runtime: Runtime[EnterpriseRuntime]) -> dict[str, Any]:
    """Deterministic answer when no model is configured, the model fails, or the loop runs out of steps."""
    ctx = runtime.context
    status = state.get("loop_status")
    tool_results = list(state.get("tool_results") or [])
    approval_preview = state.get("approval_preview")
    if not tool_results and status != "exhausted":
        tool_results, approval_preview = await _try_deterministic_tool_call(state, ctx)
    if ctx.chat_model is None:
        provider = "local_rag"
    else:
        provider = "local_rag_fallback" if status == "error" else ctx.provider_label
    lead = ""
    hinglish = state["language"] == "hinglish"
    if status == "error" and not tool_results and approval_preview is None:
        # The model is busy or down. An action request gets a plain "busy" reply, never loosely matched guide text
        # (live 2026-12-12: "correct the postal code of rrb" got an IPD Billing SOP); a how-to question may get the
        # single closest guide section, labelled as such.
        busy = ("AI model abhi jawab nahi de pa raha (busy ya band), isliye main yeh request abhi nahi kar paayi. "
                "Thodi der mein dobara bhejein." if hinglish else
                "The AI model is busy or not answering right now, so I couldn't work on this request. "
                "Please send it again in a moment.")
        if state.get("model_limited"):
            # Live 2026-12-12: Groq's daily token allowance was used up and the panel kept saying "busy".
            busy = ("AI provider ki usage limit abhi poori ho gayi hai, isliye main yeh request nahi kar paayi. Baad "
                    "mein koshish karein, ya administrator se HIS AI Administration > AI Model mein model badalne ko "
                    "kahein." if hinglish else
                    "The AI provider's usage limit is used up for now, so I couldn't work on this request. Try again "
                    "later, or ask your administrator to switch the model in HIS AI Administration > AI Model.")
        hits = state.get("rag_hits") or []
        if worth_understanding(state["question"]) or not hits:
            return _response(busy, outcome="unavailable", provider=provider, follow_ups=[])
        top = hits[0].chunk
        guide = "Tab tak sabse milta-julta guide section:" if hinglish else "Meanwhile, the closest guide section:"
        return _response(f"{busy}\n\n{guide}\n\n### {top.title}\n{top.text}", outcome="unavailable",
                         provider=provider, follow_ups=[])
    if status == "exhausted":
        # The model used every step without answering: say so plainly instead of presenting side lookups as the answer.
        lead = ("Main is sawaal ka pakka jawab nahi nikaal paaya. Kripya thoda aur detail ke saath dobara poochein."
                if state["language"] == "hinglish" else
                "I couldn't work out a complete answer to that. Could you rephrase it with a little more detail?")
    return _deterministic_answer(state, tool_results, approval_preview, provider, lead=lead)


def _deterministic_answer(state: EnterpriseState, tool_results: list[dict[str, Any]],
                          approval_preview: dict[str, Any] | None, provider_used: str, *,
                          lead: str = "") -> dict[str, Any]:
    language = state["language"]
    hits = state.get("rag_hits") or []
    sections: list[str] = [lead] if lead else []
    for item in tool_results:
        sections.append(_format_tool_data_markdown(item["tool"], item["result"], language))
    if hits and not tool_results:
        top = hits[0].chunk
        sections.append(f"### {top.title}\n{top.text}")
        if len(hits) > 1:
            sections.append("**Related Platform Details:**")
            for h in hits[1:4]:
                sections.append(f"- **{h.chunk.title}:** {h.chunk.text}")
    ui_ctx = state.get("ui_context") or {}
    if ui_ctx and (ui_ctx.get("focusedField") or ui_ctx.get("visibleFields") or ui_ctx.get("validationErrors")) and not tool_results:
        fields = ui_ctx.get("visibleFields") or []
        req = [f"`{f['label']}`" for f in fields if f.get("required")][:12]
        opt = [f"`{f['label']}`" for f in fields if not f.get("required")][:12]
        ui_lines = [f"### Live Screen Context ({ui_ctx.get('screenTitle') or state['current_route'] or 'Active HIS Screen'})"]
        if ui_ctx.get("openModalTitle"):
            ui_lines.append(f"- **Open Drawer / Dialog:** `{ui_ctx['openModalTitle']}`")
        if ui_ctx.get("focusedField"):
            ui_lines.append(f"- **Selected Control:** `{ui_ctx['focusedField']}`")
        if ui_ctx.get("validationErrors"):
            ui_lines.append(f"- **Active Screen Validations:** {'; '.join(str(e) for e in ui_ctx['validationErrors'][:5])}")
        if req:
            ui_lines.append(f"- **Required Fields (`*`):** {', '.join(req)}")
        if opt:
            ui_lines.append(f"- **Optional / Other Controls:** {', '.join(opt)}")
        sections.append("\n".join(ui_lines))
    if not sections:
        sections.append(
            "Aapki current HIS access mein is sawaal ka exact record ya guide nahi mila. Kripya screen, field ya calculation ka naam batayein."
            if language == "hinglish"
            else "I couldn't find an exact match in your authorized HIS scope. Try naming the screen, field, calculation, or live metric you need."
        )
    return _finalize_response(
        current_route=state.get("current_route") or "", question=state["question"],
        answer_text="\n\n".join(sections),
        hits=hits,
        tool_results=tool_results,
        approval_preview=approval_preview,
        scope=state["scope"],
        language=language,
        provider_used=provider_used,
    ) | {"done": True}


def _after_guard(state: EnterpriseState) -> str:
    return END if state.get("done") else state.get("next_step", "fallback")


def _after_understand(state: EnterpriseState) -> str:
    return END if state.get("done") else "agent"


def _after_agent(state: EnterpriseState) -> str:
    if state.get("done"):
        return END
    return "tools" if state.get("loop_status") == "continue" else "fallback"


def _after_tools(state: EnterpriseState) -> str:
    return END if state.get("done") else "agent"


def _humanize_answer(text: str) -> str:
    """Remove accidental LaTeX ($/$$/\\text/\\frac) and internal code paths/schema tags so staff see clean text."""
    cleaned = text.replace("$$", "")
    cleaned = re.sub(r"(?<![0-9])\$([^$\n]{1,160})\$", r"\1", cleaned)
    cleaned = re.sub(r"\\text\{([^{}]*)\}", r"\1", cleaned)
    cleaned = re.sub(r"\\frac\{([^{}]*)\}\{([^{}]*)\}", r"(\1 ÷ \2)", cleaned)
    cleaned = cleaned.replace("\\times", "×").replace("\\div", "÷").replace("\\left", "").replace("\\right", "")
    cleaned = re.sub(r"\s*\((?:HIS_Frontend|HIS_AI_Agent|HisWebApi)/[^)\s]+\)", "", cleaned)
    cleaned = re.sub(r"`?(?:HIS_Frontend|HIS_AI_Agent|HisWebApi)/[^\s`]+`?", "", cleaned)
    cleaned = re.sub(r"\s*\((?:required|fieldType):\s*[^)]+\)", "", cleaned, flags=re.IGNORECASE)
    replacements = (
        (r"\bLineDiscPer\b", "Line Disc %"),
        (r"\bLineDiscAmt\b", "Line Disc Amt"),
        (r"\bHeaderDiscPer\b", "GRN Disc. %"),
        (r"\bSpclDiscPer\b", "Spcl. Disc %"),
        (r"\bSpclDisc\b", "Special Discount"),
        (r"\bDiscountPer\b", "Discount %"),
        (r"\bDiscountAmt\b", "Discount Amt"),
        (r"\bGSTPer\b", "GST %"),
        (r"\bFreeQty\b", "Free QTY"),
        (r"\bUnitCost\b", "Unit Cost"),
        (r"\bMRPUnit\b", "MRP / Unit"),
        (r"\bNetAmount\b", "Net Amount"),
        (r"\bRoundOff\b", "Round Off"),
        (r"\bEffectiveQty\b", "Effective Qty"),
        (r"\bDealBuy\b", "Deal Buy"),
        (r"\bDealFree\b", "Deal Free"),
        (r"\bround2\(", "("),
    )
    for pat, sub in replacements:
        cleaned = re.sub(pat, sub, cleaned)
    return cleaned.strip()


# Guide links under an answer must be clearly about the question. Measured on the knowledge base (2026-12-08):
# unrelated sections score below ~1.0 (no shared words), relevant ones 1.3 and above.
CITATION_MIN_EVIDENCE = 0.8  # the guide's own text must match; screen hints alone never make a link
CITATION_MIN_EVIDENCE_WITH_LIVE_DATA = 1.5  # a live-data answer only links guides that are strongly on topic
CITATION_RELATIVE_FLOOR = 0.8  # links stay close to the best-ranked guide


CITATION_MIN_WORD_MATCH = 0.3  # share of the question's meaning a guide must use when no concept names its screen
CITATION_MIN_SHARED_WORDS = 2


def _worth_citing(hit: SearchHit, *, live_data: bool) -> bool:
    """A guide is linked only when its own words are on topic.

    The embedding rank, BM25 rank and fixed bonuses count toward ``evidence`` but say nothing about whether the
    guide shares any meaning with the question, so they cannot make a link by themselves. Live test 2026-12-08:
    with embeddings on, "capital of France" linked Location Master and a prompt-injection refusal linked
    OT Process Master. Measured on the golden and paraphrase sets: correct links without a concept use >= 0.38
    of the question's meaning; off-topic ones used <= 0.16 with two words or one word alone.
    """
    if hit.shared_words < 1:
        return False
    # A concept named this screen ("supplier" -> Vendor Master) and the guide's own text uses the question's words...
    named = hit.prior > 0
    # ...or, with no concept, the guide uses a fair share of the question's meaning.
    on_topic = named or (hit.shared_words >= CITATION_MIN_SHARED_WORDS and hit.word_match >= CITATION_MIN_WORD_MATCH)
    if live_data:
        return on_topic and hit.evidence >= CITATION_MIN_EVIDENCE_WITH_LIVE_DATA
    return on_topic and (named or hit.evidence >= CITATION_MIN_EVIDENCE)


# Tools that return platform guidance, not HIS records; an answer built on them is a how-to answer.
KNOWLEDGE_TOOLS = frozenset({"get_screen_guide"})


def has_live_data(tool_results: list[dict[str, Any]]) -> bool:
    """True when at least one tool call returned HIS data. Guide lookups and rejected or failed calls do not count."""
    return any(
        r.get("tool") not in KNOWLEDGE_TOOLS and isinstance(r.get("result"), dict) and r["result"].get("ok")
        for r in tool_results
    )


_TITLE_FILLER = frozenset({"master", "screen", "process", "guide", "step", "support", "sop", "sample", "practice",
                           "form", "and", "the", "details", "entry"})
_STEM = 5


def _stems(text: str) -> set[str]:
    return {w[:_STEM] for w in re.findall(r"[a-z]{3,}", text.casefold())}


def _named_in(hit: SearchHit, mentioned_stems: set[str]) -> bool:
    """True when the question or answer uses a word of the guide's own screen title (or route)."""
    title = f"{hit.chunk.title} {hit.chunk.route.replace('-', ' ')}"
    own = {s for s in _stems(title) if s not in _TITLE_FILLER}
    return bool(own & mentioned_stems)


def relevant_hits(hits: list[SearchHit], *, live_data: bool, current_route: str = "",
                  mentioned: str = "") -> list[SearchHit]:
    """The guides worth linking. ``mentioned`` (question + answer) keeps only guides about what was talked about:
    owner's chat 2026-12-10 linked Micro Report Master and Branch Settings under a vendor-form "yes"."""
    if not hits:
        return []
    if mentioned:
        stems = _stems(mentioned)
        hits = [h for h in hits if h.chunk.route == "global" or _named_in(h, stems)]
        if not hits:
            return []
    # Links follow the final ranking (which includes screen hints), and each needs enough evidence in its own text.
    # Live test 2026-12-08: choosing by text evidence alone linked Patient Advance for "paisa wapas" (refund).
    top = hits[0].score
    kept = [h for h in hits if h.score >= top * CITATION_RELATIVE_FLOOR and _worth_citing(h, live_data=live_data)]
    # On a screen with its own matching guide, links stay on that screen (plus platform-wide guides).
    if current_route and any(h.chunk.route == current_route for h in kept):
        kept = [h for h in kept if h.chunk.route in (current_route, "global")]
    return kept[:3]


def _finalize_response(
    *,
    current_route: str = "",
    question: str = "",
    answer_text: str,
    hits: list[SearchHit],
    tool_results: list[dict[str, Any]],
    approval_preview: dict[str, Any] | None,
    scope: ResolvedScope,
    language: Language,
    provider_used: str,
    follow_ups: list[str] | None = None,
) -> dict[str, Any]:
    answer_text = _humanize_answer(answer_text)
    hits = relevant_hits(hits, live_data=has_live_data(tool_results), current_route=current_route,
                         mentioned=f"{question} {answer_text}" if question else "")
    citations = [
        {
            "title": h.chunk.title,
            "route": h.chunk.route,
            "category": h.chunk.category,
            "section": h.chunk.chunk_id,
            "revision": h.chunk.revision,
            "sha256": h.chunk.sha256,
            "sourcePath": h.chunk.source_path,
            "language": h.chunk.language,
            "excerpt": h.chunk.text[:600],
        }
        for h in hits[:3]
    ]
    suggested_routes = list(dict.fromkeys(
        h.chunk.route for h in hits if h.chunk.route != "global" and h.chunk.route in scope.authorized_routes
    ))[:4]
    # No canned follow-ups: suggestions come from the model or the form being filled, so each one fits the answer.
    follow_ups = follow_ups or []
    return {
        "tool_results": tool_results,
        "approval_preview": approval_preview,
        "answer_text": answer_text,
        "citations": citations,
        "suggested_routes": suggested_routes,
        "follow_ups": follow_ups,
        "provider_used": provider_used,
        "outcome": "grounded" if (citations or tool_results or approval_preview) else "abstained",
    }


async def build_proactive_brief(
    scope: ResolvedScope,
    mcp: EnterpriseMcpRegistry,
    current_route: str | None,
    language: Language,
    checks_cache: ProactiveChecks | None = None,
    cache_key: str | None = None,
) -> dict[str, Any]:
    """Generate AWS-Console-Q-style live operational alerts and context-specific starter actions.

    With ``checks_cache`` the live checks are cached per ``cache_key`` (the user's scope partition), time-boxed and
    run at most two at a time, so opening the panel never floods HIS (see ``proactive_checks``).
    """
    permitted = {t.name for t in mcp.permitted_tools(scope)}
    # Fastest first: the stock-expiry check fans out to five item searches plus a batch lookup (about 28 s).
    order: tuple[tuple[str, dict[str, Any]], ...] = (
        ("get_dashboard_summary", {}), ("get_billing_and_dues", {}), ("get_ipd_beds_and_admissions", {}),
        ("get_pharmacy_stock_and_expiry", {"search": "", "expiring_within_days": 60}))
    checks: list[tuple[str, dict[str, Any]]] = [(name, args) for name, args in order if name in permitted]

    results: dict[str, dict[str, Any]] = {}
    if checks and checks_cache is not None and cache_key:
        results = await checks_cache.results(
            cache_key, checks, lambda name, args: mcp.execute_read_or_calc(name, args, scope))
    elif checks:
        raw = await asyncio.gather(
            *(mcp.execute_read_or_calc(name, args, scope) for name, args in checks),
            return_exceptions=True,
        )
        for (name, _), item in zip(checks, raw, strict=True):
            if isinstance(item, dict) and item.get("ok"):
                results[name] = item.get("data") or {}

    hinglish = language == "hinglish"
    insights: list[dict[str, str]] = []

    dash = results.get("get_dashboard_summary")
    if dash and dash.get("available"):
        opd = int(dash.get("opdAppointmentsOrVisits") or 0)
        adm = int(dash.get("newAdmissionsToday") or 0)
        disch = int(dash.get("dischargesToday") or 0)
        insights.append({
            "id": "live-dashboard",
            "severity": "info",
            "badge": "Live Activity",
            "title": (
                f"Aaj {opd} OPD visits · {adm} naye admissions · {disch} discharges"
                if hinglish else f"Today: {opd} OPD visits · {adm} new admissions · {disch} discharges"
            ),
            "detail": (
                f"Branch {scope.branch_id} ka live operational snapshot"
                if hinglish else f"Live operational snapshot for Branch {scope.branch_id}"
            ),
            "prompt": "Give me a full hospital operational briefing right now",
        })

    pharm = results.get("get_pharmacy_stock_and_expiry")
    if pharm is not None:
        batches = pharm.get("batches") or []
        if batches:
            first_item = str(batches[0].get("itemName") or batches[0].get("batchNo") or "Batch")
            days_left = batches[0].get("daysToExpiry", "")
            insights.append({
                "id": "pharmacy-expiry",
                "severity": "warn",
                "badge": f"{len(batches)} Expiring",
                "title": (
                    f"{len(batches)} medicine batch 60 din mein expire hone wali hai"
                    if hinglish else f"{len(batches)} pharmacy batch(es) expiring within 60 days"
                ),
                "detail": (
                    f"Nearest: {first_item} ({days_left} din bache hain)"
                    if hinglish and days_left != "" else f"Nearest: {first_item} ({days_left} days left)" if days_left != "" else first_item
                ),
                "prompt": "Pharmacy mein kaun-kaun si medicines expire hone wali hain?",
            })
        else:
            insights.append({
                "id": "pharmacy-expiry-ok",
                "severity": "ok",
                "badge": "Stock Safe",
                "title": "60 din mein koi medicine expire nahi ho rahi" if hinglish else "No medicines expiring within 60 days",
                "detail": "Live pharmacy expiry monitor chalu hai" if hinglish else "Live pharmacy expiry monitor active",
                "prompt": "Pharmacy mein kaun-kaun si medicines expire hone wali hain?",
            })

    beds_data = results.get("get_ipd_beds_and_admissions")
    if beds_data is not None:
        beds = beds_data.get("beds") or beds_data.get("bedList") or []
        vacant = beds_data.get("vacantBeds", sum(1 for b in beds if str(b.get("status", "")).lower() in ("vacant", "available")))
        total = beds_data.get("totalBeds", len(beds))
        if isinstance(total, int) and total > 0:
            insights.append({
                "id": "ipd-beds",
                "severity": "info",
                "badge": f"{vacant}/{total} Vacant",
                "title": f"{vacant} vacant beds ({total} total IPD beds)" if not hinglish else f"{vacant} khali beds ({total} total IPD beds)",
                "detail": "Click for live ward & bed occupancy breakdown" if not hinglish else "Ward aur bed availability check karne ke liye click karein",
                "prompt": "Check current IPD bed availability",
            })

    dues_data = results.get("get_billing_and_dues")
    if dues_data is not None:
        dues_list = dues_data.get("records") or dues_data.get("dues") or []
        total_due = dues_data.get("totalPendingAmount", dues_data.get("totalDue"))
        if dues_list or (isinstance(total_due, (int, float)) and total_due > 0):
            insights.append({
                "id": "billing-dues",
                "severity": "warn",
                "badge": "Dues Pending",
                "title": (
                    f"{len(dues_list)} pending billing dues"
                    + (f" (₹{total_due})" if total_due is not None else "")
                ),
                "detail": "Review pending settlements with AI" if not hinglish else "Pending billing dues check karein",
                "prompt": "Show pending billing dues and settlements",
            })

    route_key = (current_route or "").strip("/").lower()
    route_actions_map: dict[str, list[dict[str, str]]] = {
        "user-master": [
            {"title": "Create HIS User (1-by-1)", "detail": "Step-by-step live form fill & role assignment", "prompt": "Add new user name is Priya in Pharmacy in HIS"},
            {"title": "Edit Existing User", "detail": "Open user drawer & apply live updates", "prompt": "Edit user Ritik"},
            {"title": "User Master Training", "detail": "Guided field-by-field walkthrough", "prompt": "Give me training on User Master step by step"},
        ],
        "stock-receiving": [
            {"title": "Explain Discounts in Rupees", "detail": "Line Disc %, Spcl. Disc %, GRN Disc. %", "prompt": "How do discounts and special discount work on Stock Receiving?"},
            {"title": "Explain QTY & Free QTY", "detail": "Units, packing, & deal arithmetic", "prompt": "What is the QTY field in Stock Receiving?"},
            {"title": "Check Near-Expiry Stock", "detail": "Live GWT_HIS_API batch expiry scan", "prompt": "Pharmacy mein kaun-kaun si medicines expire hone wali hain?"},
        ],
        "patient-registration": [
            {"title": "Register Patient Live", "detail": "Step-by-step auto-fill on this form", "prompt": "Register a new patient Rahul Verma Male 32 yrs 9876543210"},
            {"title": "Patient Training Mode", "detail": "Interactive walkthrough + Sample Practice Lab", "prompt": "New patient registration kaise karte hain? Mujhe step-by-step training do."},
            {"title": "Check Required Fields", "detail": "Explain mandatory & conditional fields", "prompt": "Which fields are mandatory on Patient Registration?"},
        ],
        "opd-billing": [
            {"title": "Billing Module Training", "detail": "Complete billing step-by-step coach", "prompt": "Mujhe complete billing module ki training do."},
            {"title": "Pending Billing Dues", "detail": "Live pending settlements check", "prompt": "Show pending billing dues and settlements"},
            {"title": "Discount Approval Rules", "detail": "How OPD discount % & approvals work", "prompt": "How does OPD billing discount and approval work?"},
        ],
        "opd-appointment": [
            {"title": "Schedule Appointment", "detail": "Live patient search, doctors & available slots", "prompt": "Is patient ka appointment schedule karo."},
            {"title": "Appointment Training", "detail": "Step-by-step walkthrough + practice", "prompt": "Give me OPD Appointment training"},
        ],
    }

    screen_actions = list(route_actions_map.get(route_key, []))
    if not screen_actions:
        if route_key and route_key in scope.authorized_routes:
            page_title = scope.authorized_routes[route_key].title
            screen_actions.append({
                "title": f"Explain {page_title}",
                "detail": "Live fields, rules & connected HIS APIs",
                "prompt": f"Explain the {page_title} screen in simple words",
            })
            screen_actions.append({
                "title": f"{page_title} Training",
                "detail": "Interactive Training Mode for this screen",
                "prompt": f"Give me training on {page_title} step by step",
            })
        screen_actions.append({
            "title": "Hospital Operational Briefing",
            "detail": "Live admissions, beds, dues & expiring stock",
            "prompt": "Give me a full hospital operational briefing right now",
        })
        if "user-master" in scope.authorized_routes:
            screen_actions.append({
                "title": "Create or Edit HIS User",
                "detail": "Guided User Master & Role Assignment",
                "prompt": "Add new user name is Priya in Pharmacy in HIS",
            })

    active_role = next((r for r in scope.user_roles if r.get("roleId") == scope.role_id), None)
    role_name = str((active_role or {}).get("roleName") or f"Role {scope.role_id}")
    return {
        "branchId": scope.branch_id,
        "roleId": scope.role_id,
        "roleName": role_name,
        "isAdmin": scope.is_admin,
        "authorizedScreens": len(scope.authorized_routes),
        "currentRoute": route_key or None,
        "insights": insights,
        "screenActions": screen_actions[:4],
    }


ENTERPRISE_GRAPH = (
    StateGraph(EnterpriseState, context_schema=EnterpriseRuntime)
    .add_node("route", route_node)
    .add_node("retrieve", retrieve_node)
    .add_node("guard", guard_node)
    .add_node("understand", understand_node)
    .add_node("agent", agent_node)
    .add_node("tools", tools_node)
    .add_node("fallback", fallback_node)
    .add_edge(START, "route")
    .add_edge("route", "retrieve")
    .add_edge("retrieve", "guard")
    .add_conditional_edges("guard", _after_guard, ["understand", "agent", "fallback", END])
    .add_conditional_edges("understand", _after_understand, ["agent", END])
    .add_conditional_edges("agent", _after_agent, ["tools", "fallback", END])
    .add_conditional_edges("tools", _after_tools, ["agent", END])
    .add_edge("fallback", END)
    .compile()
)


async def run_enterprise_agent(
    state: EnterpriseState,
    runtime: EnterpriseRuntime,
) -> dict[str, Any]:
    started = time.perf_counter()
    config = RunnableConfig(recursion_limit=8 + 2 * AGENT_MAX_MODEL_CALLS, callbacks=[])
    with tracing_context(enabled=False):
        final = await ENTERPRISE_GRAPH.ainvoke(state, config=config, context=runtime)
    elapsed_ms = int((time.perf_counter() - started) * 1000)
    tools_used = [t["tool"] for t in final.get("tool_results", [])]
    ui_ctx_snap = state.get("ui_context") or {}
    thinking_steps: list[str] = [
        f"Verified HIS role ({len(state['scope'].authorized_routes)} authorized screens) on /{state.get('current_route') or 'dashboard'}",
    ]
    if ui_ctx_snap.get("openModalTitle"):
        thinking_steps.append(f"Observed open dialog: {ui_ctx_snap['openModalTitle']}")
    if ui_ctx_snap.get("validationErrors"):
        thinking_steps.append(f"Detected on-screen validation: {ui_ctx_snap['validationErrors'][0]}")
    if final.get("rag_hits"):
        thinking_steps.append(f"Searched platform knowledge & SOPs ({len(final['rag_hits'])} verified sections)")
    if tools_used:
        thinking_steps.append(f"Executed live HIS tools: {', '.join(tools_used)}")
    if final.get("ui_actions"):
        thinking_steps.append(f"Prepared {len(final['ui_actions'])} live UI action(s)")
    thinking_steps.append(f"Synthesized response via {final.get('provider_used', 'local_rag')} ({elapsed_ms} ms)")

    runtime.store.record_audit(
        scope_key=state["scope_key"],
        branch_id=state["scope"].branch_id,
        role_id=state["scope"].role_id,
        event_type="workspace_chat",
        intent=str(final.get("intent", "knowledge")),
        tools=tools_used,
        provider=str(final.get("provider_used", "local_rag")),
        outcome=str(final.get("outcome", "grounded")),
        latency_ms=elapsed_ms,
    )
    runtime.store.record_activity(
        scope_key=state["scope_key"],
        branch_id=state["scope"].branch_id,
        role_id=state["scope"].role_id,
        route=str(state.get("current_route") or "dashboard"),
        event_type="ai_support_chat",
        detail=f"[{final.get('intent', 'knowledge')}] {redact_text(state['question'])[:140]}",
    )
    return {
        "outcome": final.get("outcome", "grounded"),
        "intent": final.get("intent", "knowledge"),
        "answer": final.get("answer_text", ""),
        "citations": final.get("citations", []),
        "suggestedRoutes": final.get("suggested_routes", []),
        "trainingRoute": final.get("training_route"),
        "trainingHub": final.get("training_hub"),
        "toolsUsed": tools_used,
        "toolResults": final.get("tool_results", []),
        "approvalPreview": final.get("approval_preview"),
        "uiActions": final.get("ui_actions", []),
        "taskState": final.get("task_state"),
        "thinkingSteps": thinking_steps,
        "followUps": final.get("follow_ups", []),
        "provider": final.get("provider_used", "local_rag"),
        "latencyMs": elapsed_ms,
    }
