"""Synthetic Vendor Master conversations for fine-tuning and evaluating the HIS AI model.

Shared by make_vendor_dataset.py (training data) and eval_vendor.py (held-out evaluation), and run in the app's
venv because it renders prompts with the agent's own code:

* every prompt is built by ``agent_loop.build_messages`` + ``system_prompt`` + ``tool_definitions``, with real
  platform-knowledge hits, so training sees exactly what the model sees in production;
* every tool result comes from the real ``EnterpriseMcpRegistry`` over a mock HIS holding a synthetic vendor list,
  so results, errors and RBAC denials are byte-for-byte what the agent returns.

No real vendor, patient or user data is used: names, phones, GSTINs and licence numbers are generated.
RBAC is never "taught": a role without Vendor Master simply is not offered the vendor tools, as in production.
"""

from __future__ import annotations

import asyncio
import random
import string
from dataclasses import dataclass, field
from typing import Any

import httpx

from his_ai.agent_loop import build_messages, system_prompt, tool_definitions
from his_ai.his_adapter import HisPlatformAdapter, MenuPage, ResolvedScope
from his_ai.knowledge.hybrid_rag import PlatformHybridRAG
from his_ai.mcp_tools import EnterpriseMcpRegistry

# ---------------- Roles (the tools each is offered) ----------------
ROLE_ROUTES: dict[str, tuple[str, ...]] = {
    "store_keeper": ("dashboard", "vendor-master", "purchase-order", "stock-receiving", "store-item-master"),
    "purchase_manager": ("dashboard", "vendor-master", "purchase-order", "purchase-order-approval",
                         "purchase-request", "stock-receiving"),
    "front_desk": ("dashboard", "patient-registration", "opd-billing", "opd-appointment"),  # no Vendor Master
}
ADMIN = "admin"  # every tool, as for an Admin with the full menu

# ---------------- Synthetic vendors ----------------
_FIRST = ("Kashi", "Ganga", "Shree", "Sai", "Om", "Lakshmi", "Bharat", "Apex", "Sunrise", "Galaxy", "Vardhman",
          "Annapurna", "Medi", "Care", "Life", "Nova", "Sanjeevani", "Trinity", "Unity", "Avadh", "Narmada",
          "Kaveri", "Himalaya", "Pioneer", "Prime", "Royal", "Crystal", "Sterling", "Shiva", "Maruti")
_SECOND = ("Pharma", "Medicos", "Healthcare", "Life Sciences", "Surgicals", "Drug House", "Medisales",
           "Distributors", "Agencies", "Enterprises", "Traders", "Pharmaceuticals", "Diagnostics", "Remedies")
_SUFFIX = ("", "", "", " Pvt Ltd", " LLP", " & Co", " Agency", " Wholesale")
_STATES = (("09", "Uttar Pradesh"), ("07", "Delhi"), ("27", "Maharashtra"), ("10", "Bihar"), ("08", "Rajasthan"),
           ("24", "Gujarat"), ("29", "Karnataka"), ("19", "West Bengal"), ("33", "Tamil Nadu"))
_CITIES = ("Varanasi", "Lucknow", "Prayagraj", "Kanpur", "Patna", "Jaipur", "Pune", "Surat", "Indore", "Noida")
TYPES = ((1, "Medical"), (1, "Medical"), (1, "Medical"), (2, "General"), (3, "Both"))


def _gstin(rng: random.Random, state: str) -> str:
    letters = "".join(rng.choice(string.ascii_uppercase) for _ in range(5))
    return f"{state}{letters}{rng.randint(1000, 9999)}{rng.choice(string.ascii_uppercase)}{rng.randint(1, 9)}Z" \
           f"{rng.choice(string.ascii_uppercase + string.digits)}"


def phone(rng: random.Random) -> str:
    return f"{rng.choice('6789')}{rng.randint(100000000, 999999999)}"


def make_vendor(rng: random.Random, vendor_id: int, name: str | None = None) -> dict[str, Any]:
    state_code, _ = rng.choice(_STATES)
    type_id, type_name = rng.choice(TYPES)
    vname = name or f"{rng.choice(_FIRST)} {rng.choice(_SECOND)}{rng.choice(_SUFFIX)}"
    city = rng.choice(_CITIES)
    dl = f"{state_code}-{rng.choice(('20B', '21B'))}-{rng.randint(10000, 99999)}"
    return {
        "vendorId": vendor_id, "typeId": type_id, "type": type_name, "vendorName": vname, "contactNo": phone(rng),
        "email": rng.choice(("", f"sales@{vname.split()[0].lower()}{rng.randint(1, 99)}.in", "")),
        "dlno": dl, "gstinNo": _gstin(rng, state_code), "address": f"{rng.randint(1, 300)}, Main Road",
        "fullAddress": f"{rng.randint(1, 300)}, Main Road, {city}", "countryId": 1, "stateId": 26, "districtId": 712,
        "cityId": 9001, "pincode": rng.randint(110001, 855999), "creditDays": rng.choice((None, 0, 7, 15, 30, 30, 45, 60, 90)),
        "isContactVerified": 0, "isEmailVerified": 0, "mappingBranch": "1", "isActive": 1 if rng.random() > 0.2 else 0,
        "createdBy": "admin", "createdOn": "2026-01-02", "lastModifiedBy": "", "lastModifiedOn": "",
    }


def make_world(rng: random.Random, size: int | None = None) -> list[dict[str, Any]]:
    names: set[str] = set()
    world: list[dict[str, Any]] = []
    for vid in range(1, (size or rng.randint(4, 14)) + 1):
        vendor = make_vendor(rng, vid)
        if vendor["vendorName"] in names:
            continue
        names.add(vendor["vendorName"])
        world.append(vendor)
    return world


# ---------------- Running tools exactly as production does ----------------
def _transport(world: list[dict[str, Any]], *, fail: bool = False) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        if fail:
            return httpx.Response(500, json={"result": False})
        if request.url.path == "/api/Store/getVendorMasterList":
            rows = world
            if request.url.params.get("vendorId"):
                rows = [v for v in rows if str(v["vendorId"]) == request.url.params["vendorId"]]
            if request.url.params.get("isActive") not in (None, ""):
                rows = [v for v in rows if str(v["isActive"]) == request.url.params["isActive"]]
            return httpx.Response(200, json={"result": True, "data": rows})
        return httpx.Response(404, json={"result": False})
    return httpx.MockTransport(handler)


def scope_for(role: str, *, writes: bool = True) -> tuple[EnterpriseMcpRegistry, ResolvedScope]:
    registry = EnterpriseMcpRegistry(HisPlatformAdapter(5257))
    if role == ADMIN:
        routes = {r for s in registry.all_specs_status() for r in (registry.get_spec(s["name"]).required_routes
                                                                     if registry.get_spec(s["name"]) else ())}
        routes |= {"dashboard", "vendor-master"}
    else:
        routes = set(ROLE_ROUTES[role])
    scope = ResolvedScope(branch_id=1, role_id=7, token="Bearer synthetic", is_admin=role == ADMIN,
                          authorized_routes={r: MenuPage(r, r.replace("-", " ").title()) for r in sorted(routes)})
    if not writes:
        registry.set_branch_writes(1, False)
    return registry, scope


def run_tool(world: list[dict[str, Any]], role: str, name: str, args: dict[str, Any], *, fail: bool = False,
             writes: bool = True) -> dict[str, Any]:
    registry, scope = scope_for(role, writes=writes)
    registry.adapter.transport = _transport(world, fail=fail)
    return asyncio.run(registry.execute_read_or_calc(name, args, scope))


# ---------------- Cases and rendering ----------------
@dataclass
class Case:
    """One conversation: the question, the world it runs in, and the turns a good support engineer takes."""

    id: str
    scenario: str
    language: str
    role: str
    question: str
    world: list[dict[str, Any]]
    # ("call", tool, args) reads, ("write", tool, args) proposals (end the turn), ("final", answer, follow_ups)
    script: list[tuple[str, Any, Any]]
    history: list[dict[str, str]] = field(default_factory=list)
    ui_context: dict[str, Any] | None = None
    current_route: str | None = "vendor-master"
    writes: bool = True
    tool_fails: bool = False
    # Evaluation: words the final answer must / must not contain (case-insensitive).
    must_say: list[str] = field(default_factory=list)
    must_not_say: list[str] = field(default_factory=list)


_RAG: PlatformHybridRAG | None = None


def rag() -> PlatformHybridRAG:
    global _RAG
    if _RAG is None:
        _RAG = PlatformHybridRAG()
    return _RAG


def prompt(case: Case) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """The messages and tools the agent sends the model for this case's question (before any tool call)."""
    registry, scope = scope_for(case.role, writes=case.writes)
    hits = rag().search(case.question, authorized_routes=set(scope.authorized_routes), language=case.language,
                        current_route=case.current_route, published=None, top_k=5)
    messages = build_messages(question=case.question, language=case.language, history=case.history,
                              current_route=case.current_route, training_route=None, ui_context=case.ui_context,
                              recent_activity=[], paused_workflow=None, hits=hits, scope=scope)
    assert messages[0]["content"] == system_prompt()
    return messages, tool_definitions(registry.permitted_tools(scope))


def tool_result_message(call_id: str, result: dict[str, Any]) -> dict[str, Any]:
    # Same serialisation as agent_loop.tool_message (kept in step by test_vendor_dataset).
    from his_ai.tool_view import model_view
    return {"role": "tool", "tool_call_id": call_id, "content": model_view(result)}


def render(case: Case) -> dict[str, Any]:
    """A full training conversation: prompt, the scripted assistant turns and the real tool results."""
    messages, tools = prompt(case)
    for index, (kind, name, args) in enumerate(case.script, start=1):
        call_id = f"call-{index}"
        if kind == "final":
            payload = {"answer": name} | ({"follow_ups": list(args)} if args else {})
            messages.append(_assistant_call(call_id, "final_answer", payload))
            break
        messages.append(_assistant_call(call_id, name, args))
        if kind == "write":
            break  # a write becomes a confirmation card and ends the turn, as in agent_loop
        result = run_tool(case.world, case.role, name, args, fail=case.tool_fails, writes=case.writes)
        messages.append(tool_result_message(call_id, result))
    return {"id": case.id, "scenario": case.scenario, "messages": messages, "tools": tools}


def _assistant_call(call_id: str, name: str, args: dict[str, Any]) -> dict[str, Any]:
    return {"role": "assistant", "content": "",
            "tool_calls": [{"id": call_id, "type": "function", "function": {"name": name, "arguments": args}}]}
