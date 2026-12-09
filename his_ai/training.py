"""Training engine: a course for every HIS screen the user can open, and end-to-end process pipelines.

Owner request 2026-12-08: staff can take training on anything in the software, the way a support / training
engineer would teach it: what the screen is for, the fields (required first), the buttons, the rules, a short check,
and what comes next in the hospital process.

Sources and rules:
- Screen content comes from the platform knowledge catalog (fields, actions, validations, calculations per route).
  The live screen inspector adds required flags, hints and options in the browser.
- Pipelines describe how screens hand work to each other. Stage text is written per stage below; screen titles come
  from the user's own HIS menu when available.
- Everything is filtered by the user's verified HIS menu. A stage outside the user's role is shown as "handled by
  another role" with no course and no link, so training never opens a screen the user cannot open.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class Stage:
    route: str
    purpose: str
    handoff: str


@dataclass(frozen=True)
class Pipeline:
    id: str
    title: str
    module: str
    summary: str
    stages: tuple[Stage, ...]


PIPELINES: tuple[Pipeline, ...] = (
    Pipeline(
        "opd-patient-journey", "OPD patient journey", "Patient Access & OPD",
        "From the front desk to the pharmacy: register the patient, book and confirm the visit, consult, bill and "
        "dispense.",
        (
            Stage("patient-registration", "Search for the patient first; register only when no record exists.",
                  "A UHID that every later screen uses."),
            Stage("opd-appointment", "Book the doctor, date and slot for the registered patient.",
                  "A booked appointment waiting for confirmation."),
            Stage("opd-appointment-confirmation", "Confirm the patient has arrived for the booked visit.",
                  "A confirmed visit in the doctor's queue."),
            Stage("doctor-consultation-new", "The doctor records the consultation, diagnosis and orders.",
                  "Prescriptions and investigation orders."),
            Stage("opd-billing", "Bill the consultation, services and ordered tests, and collect payment.",
                  "A paid bill; billed tests reach the lab."),
            Stage("medicine-sales", "Dispense the prescribed medicines from the pharmacy.",
                  "Medicines issued and stock reduced."),
        ),
    ),
    Pipeline(
        "ipd-stay", "IPD admission to billing", "IPD & Operation Theatre",
        "Admit a registered patient, manage the bed and any surgery, then settle the inpatient bill.",
        (
            Stage("patient-registration", "Find or register the patient before admission.", "The patient's UHID."),
            Stage("ipd-admission", "Admit the patient with the treating doctor, ward and payer details.",
                  "An active IPD admission."),
            Stage("bed-details", "Allocate, transfer or release beds for admitted patients.",
                  "The bed the patient occupies."),
            Stage("ot-booking", "Book the operation theatre when surgery is planned.", "A scheduled OT booking."),
            Stage("ipd-billing", "Review the running IPD bill, collect advances and settle on discharge.",
                  "A settled IPD bill."),
        ),
    ),
    Pipeline(
        "procurement-to-stock", "Purchase request to stock", "Pharmacy & Procurement",
        "Set up vendors and items, raise a purchase request, get it approved, order from the vendor, receive the "
        "goods and sell from stock.",
        (
            # Set-up data comes first: a PO needs an active vendor and every line needs an item master.
            Stage("vendor-master", "Add the supplier with GSTIN, drug licence and contact details.",
                  "An active vendor that purchase orders can use."),
            Stage("store-item-master", "Add each item with its unit, tax and reorder details.",
                  "Items that can be requested, ordered and stocked."),
            Stage("purchase-request", "Raise a request for the items the store needs.", "A pending purchase request."),
            Stage("purchase-request-approval", "An approver accepts or rejects the request.",
                  "An approved purchase request."),
            Stage("purchase-order", "Create the purchase order for the vendor from approved requests.",
                  "A purchase order waiting for approval."),
            Stage("purchase-order-approval", "An approver releases the purchase order.", "An approved PO."),
            Stage("stock-receiving", "Receive the goods against the PO or invoice (GRN); save a draft, then post.",
                  "Posted stock available in the store."),
            Stage("medicine-sales", "Sell or issue items from the received stock.", "Stock issued to patients."),
        ),
    ),
    Pipeline(
        "lab-sample-to-report", "Lab sample to report", "Laboratory & Diagnostics",
        "Track a billed test from sample collection to the approved result and turnaround time.",
        (
            Stage("opd-billing", "Tests are billed for the patient.", "Billed investigations."),
            Stage("sample-management", "Collect and label the samples for billed tests.", "Collected samples."),
            Stage("department-receive", "The lab department receives the samples.", "Samples accepted in the lab."),
            Stage("pathology-result-entry", "Enter and verify the test results.", "Approved results."),
            Stage("lab-tat-monitor", "Watch turnaround time and follow up late samples.", "On-time reports."),
        ),
    ),
    Pipeline(
        "opd-refund", "OPD refund", "Billing & Financial Approvals",
        "Raise a refund on an OPD bill, approve it, then pay it out.",
        (
            Stage("opd-refund", "Raise the refund request against the OPD bill.", "A pending refund request."),
            Stage("op-refund-approval", "An approver accepts or rejects the refund.", "An approved refund."),
            Stage("op-refund-payment", "Pay the approved refund to the patient.", "A refund paid and recorded."),
        ),
    ),
    Pipeline(
        "credit-note", "Credit note", "Billing & Financial Approvals",
        "Request a credit note on a bill, approve it and generate the note.",
        (
            Stage("credit-note", "Request the credit note with the reason and amount.", "A pending credit note."),
            Stage("credit-note-approval", "An approver accepts or rejects it.", "An approved credit note."),
            Stage("credit-note-generation", "Generate the approved credit note document.", "An issued credit note."),
        ),
    ),
    Pipeline(
        "write-off", "Write-off", "Billing & Financial Approvals",
        "Request a write-off of an outstanding amount, approve it and generate it.",
        (
            Stage("write-off", "Request the write-off with the reason and amount.", "A pending write-off."),
            Stage("write-off-approval", "An approver accepts or rejects it.", "An approved write-off."),
            Stage("write-off-generation", "Generate the approved write-off.", "The balance written off."),
        ),
    ),
    Pipeline(
        "user-onboarding", "New staff user access", "Administration & Security",
        "Create a staff login, give it a role and the screens it needs, then allow staff chat.",
        (
            Stage("user-master", "Create the staff user account.", "A user without screen access yet."),
            Stage("role-master", "Make sure the right role exists.", "A role to assign."),
            Stage("user-authorization", "Assign the role, branch and screens to the user.", "A user who can sign in "
                  "and see the assigned screens."),
            Stage("chat-authorization", "Allow staff chat for the user where needed.", "Chat access."),
        ),
    ),
    Pipeline(
        "service-pricing-setup", "Service and price setup", "Billing & Financial Approvals",
        "Set up billable services and their prices before billing uses them.",
        (
            Stage("service-master", "Define the billable services.", "Services available to price."),
            Stage("rate-list-master", "Create the rate lists (price lists).", "Rate lists to fill."),
            Stage("tariff-manager", "Set the price of each service in each rate list.", "Priced services."),
            Stage("opd-billing", "Billing now picks up the services and prices.", "Correctly priced bills."),
        ),
    ),
)

_PIPELINES_BY_ID = {p.id: p for p in PIPELINES}
_MAX_FIELDS = 40


def _title(route: str, authorized: Mapping[str, Any], guides: Mapping[str, Mapping[str, Any]]) -> str:
    page = authorized.get(route)
    title = getattr(page, "title", None) or (page.get("title") if isinstance(page, Mapping) else None)
    return str(title or (guides.get(route) or {}).get("title") or route.replace("-", " ").title())


def _stage(stage: Stage, authorized: Mapping[str, Any], guides: Mapping[str, Mapping[str, Any]]) -> dict[str, Any]:
    available = stage.route in authorized
    return {
        "route": stage.route if available else None,  # no link to a screen outside the user's role
        "title": _title(stage.route, authorized, guides),
        "purpose": stage.purpose,
        "handoff": stage.handoff,
        "available": available,
    }


def pipelines_for(authorized: Mapping[str, Any], guides: Mapping[str, Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Pipelines in which the user can open at least one stage, with locked stages marked."""
    out = []
    for p in PIPELINES:
        stages = [_stage(s, authorized, guides) for s in p.stages]
        if any(s["available"] for s in stages):
            out.append({"id": p.id, "title": p.title, "module": p.module, "summary": p.summary, "stages": stages})
    return out


def catalog_for(authorized: Mapping[str, Any], guides: Mapping[str, Mapping[str, Any]]) -> dict[str, Any]:
    """Every screen the user can open, grouped by module, plus the pipelines that involve them."""
    screens = []
    for route in sorted(authorized):
        guide = guides.get(route) or {}
        screens.append({
            "route": route,
            "title": _title(route, authorized, guides),
            "module": str(guide.get("module") or "Other screens"),
            "fieldCount": len(guide.get("fields") or []),
        })
    screens.sort(key=lambda s: (s["module"], s["title"]))
    return {"screens": screens, "pipelines": pipelines_for(authorized, guides)}


def _neighbours(route: str, authorized: Mapping[str, Any], guides: Mapping[str, Mapping[str, Any]]):
    for p in PIPELINES:
        routes = [s.route for s in p.stages]
        if route not in routes:
            continue
        i = routes.index(route)
        yield {
            "pipelineId": p.id,
            "pipelineTitle": p.title,
            "position": i + 1,
            "total": len(routes),
            "purpose": p.stages[i].purpose,
            "handoff": p.stages[i].handoff,
            "previous": _stage(p.stages[i - 1], authorized, guides) if i > 0 else None,
            "next": _stage(p.stages[i + 1], authorized, guides) if i + 1 < len(routes) else None,
        }


def course_for(route: str, authorized: Mapping[str, Any], guides: Mapping[str, Mapping[str, Any]]) -> dict[str, Any] | None:
    """Course content for one screen, or None when the screen is not in the user's menu."""
    if route not in authorized:
        return None
    guide = guides.get(route) or {}
    actions = []
    for action in guide.get("actions") or []:
        label = action.get("label") if isinstance(action, Mapping) else action
        if label and str(label) not in actions:
            actions.append(str(label))
    return {
        "route": route,
        "title": _title(route, authorized, guides),
        "module": str(guide.get("module") or "Other screens"),
        "summary": str(guide.get("summary") or ""),
        "fields": [str(f) for f in (guide.get("fields") or [])][:_MAX_FIELDS],
        "actions": actions[:20],
        "validations": [str(v) for v in guide.get("validations") or []][:20],
        "calculations": [
            str(c.get("name") or c.get("title") or c) if isinstance(c, Mapping) else str(c)
            for c in guide.get("calculations") or []
        ][:10],
        "processes": list(_neighbours(route, authorized, guides)),
    }


def pipeline(pipeline_id: str) -> Pipeline | None:
    return _PIPELINES_BY_ID.get(pipeline_id)


# ---- Chat requests that open the Training Center ----------------------------------------------------------------

HUB_SCREENS = "screens"
HUB_PROCESSES = "processes"

_PROCESS_WORDS = r"(?:process|pipeline|flow|journey|cycle|workflow|end[- ]to[- ]end|setup)"
_PIPELINE_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = tuple(
    (pid, re.compile(pattern, re.IGNORECASE)) for pid, pattern in (
        ("opd-patient-journey", rf"\b(?:opd (?:patient )?{_PROCESS_WORDS}|patient journey|front desk {_PROCESS_WORDS})"),
        ("ipd-stay", (rf"\b(?:ipd {_PROCESS_WORDS}|admission (?:to (?:discharge|billing)|{_PROCESS_WORDS})|"
                     rf"inpatient {_PROCESS_WORDS})")),
        ("procurement-to-stock", (rf"\b(?:procurement|purchase (?:request )?{_PROCESS_WORDS}|pr to po|po to grn|"
                                 rf"purchase request to stock|stock {_PROCESS_WORDS})")),
        ("lab-sample-to-report", rf"\b(?:lab(?:oratory)? {_PROCESS_WORDS}|sample to report|sample {_PROCESS_WORDS})"),
        ("opd-refund", rf"\brefund {_PROCESS_WORDS}"),
        ("credit-note", rf"\bcredit note {_PROCESS_WORDS}"),
        ("write-off", rf"\bwrite[- ]?off {_PROCESS_WORDS}"),
        ("user-onboarding", (rf"\b(?:(?:new )?(?:user|staff) (?:onboarding|access {_PROCESS_WORDS}|creation)|"
                            rf"user {_PROCESS_WORDS})")),
        ("service-pricing-setup", rf"\b(?:service|price|pricing|tariff) {_PROCESS_WORDS}"),
    )
)
_ASKS_TRAINING = re.compile(
    r"\b(?:train(?:ing)?|teach|learn|walk ?(?:me )?through|walkthrough|tutorial|sikha(?:o|iye|na)|samjha(?:o|iye))\b",
    re.IGNORECASE,
)
_ALL_PROCESSES = re.compile(rf"\b(?:all|system|hospital|his|every|which) (?:the )?{_PROCESS_WORDS}s?\b|"
                            rf"\b{_PROCESS_WORDS}s? (?:training|pipeline)", re.IGNORECASE)
_TRAINING_HUB = re.compile(
    r"\b(?:training (?:center|centre|catalog|catalogue|list|menu|options)|(?:what|which|all|available|list) "
    r"(?:the )?trainings?|trainings? (?:can|do) i|show (?:me )?(?:all )?trainings?)\b",
    re.IGNORECASE,
)


def match_training_hub(question: str) -> str | None:
    """A pipeline id, HUB_PROCESSES or HUB_SCREENS when the user asks for process or catalog training."""
    if _TRAINING_HUB.search(question):
        return HUB_SCREENS
    if not _ASKS_TRAINING.search(question):
        return None
    for pid, pattern in _PIPELINE_PATTERNS:
        if pattern.search(question):
            return pid
    if _ALL_PROCESSES.search(question):
        return HUB_PROCESSES
    return None


def hub_answer(hub: str, authorized: Mapping[str, Any], guides: Mapping[str, Mapping[str, Any]],
               hinglish: bool = False) -> tuple[str, list[str]] | None:
    """Fixed reply that introduces what the Training Center opens, with next-step chips; None if nothing to show."""
    catalog = catalog_for(authorized, guides)
    if hub == HUB_SCREENS:
        modules = sorted({s["module"] for s in catalog["screens"]})
        answer = (
            f"### Training Center\nAap **{len(catalog['screens'])} screens** ({len(modules)} modules) aur "
            f"**{len(catalog['pipelines'])} hospital processes** ki training le sakte hain. Screen chunein ya poora "
            "process seekhein." if hinglish else
            f"### Training Center\nYou can train on **{len(catalog['screens'])} screens** across {len(modules)} "
            f"modules and **{len(catalog['pipelines'])} end-to-end hospital processes**. Pick a screen to learn it "
            "field by field, or follow a whole process from start to finish."
        )
        chips = [f"Train me on the {p['title']} process" for p in catalog["pipelines"][:3]]
        return answer, chips
    if hub == HUB_PROCESSES:
        lines = [f"- **{p['title']}** — {p['summary']}" for p in catalog["pipelines"]]
        if not lines:
            return None
        head = "### Hospital processes aap seekh sakte hain" if hinglish else "### Hospital processes you can learn"
        return head + "\n" + "\n".join(lines), [f"Train me on the {p['title']} process" for p in catalog["pipelines"][:3]]
    found = next((p for p in catalog["pipelines"] if p["id"] == hub), None)
    if found is None:
        return None
    steps = []
    for i, s in enumerate(found["stages"], 1):
        lock = "" if s["available"] else (" _(dusre role ka kaam)_" if hinglish else " _(handled by another role)_")
        steps.append(f"{i}. **{s['title']}**{lock} — {s['purpose']} → *{s['handoff']}*")
    first = next((s for s in found["stages"] if s["available"]), None)
    intro = ("Har step mein kya hota hai aur agla step kya leta hai:" if hinglish else
             "What happens at each step, and what it hands to the next one:")
    answer = f"### {found['title']}\n{found['summary']}\n\n{intro}\n" + "\n".join(steps)
    chips = [f"Give me {first['title']} training"] if first else []
    return answer, chips
