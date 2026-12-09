"""Everyday English and Hinglish words mapped to HIS vocabulary and screens, so reworded questions still retrieve.

Staff rarely use screen names: they say "paisa wapas" for a refund, "supplier" for a vendor, "chutti" for a
discharge. Each concept adds the HIS terms to the lexical query and names the screens it usually means. The screen
list only boosts candidates that RBAC has already allowed; it never adds a screen the user cannot open.
"""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Concept:
    id: str
    pattern: re.Pattern[str]
    terms: tuple[str, ...]
    routes: tuple[str, ...]  # most specific first
    weight: float = 1.0  # broad words ("medicine", "bed") point less firmly at one screen


@dataclass(frozen=True)
class Expansion:
    concepts: tuple[str, ...]
    terms: tuple[str, ...]
    routes: dict[str, float]  # route -> weight in (0, 1]


def _c(cid: str, pattern: str, terms: str, routes: str, weight: float = 1.0) -> Concept:
    return Concept(cid, re.compile(rf"\b(?:{pattern})", re.IGNORECASE), tuple(terms.split()), tuple(routes.split()),
                   weight)


CONCEPTS: tuple[Concept, ...] = (
    _c("refund", r"refund|money back|paisa wapas|paise wapas|paisa vapas|return (?:the |his |her )?money|"
       r"cancel(?:led)? (?:a |the )?(?:test|service)", "refund cancel", "opd-refund op-refund-approval op-refund-payment"),
    _c("discount", r"discount|concession|reduce (?:the )?bill|bill kam|chhoot|chhut|kam karna",
       "discount approval", "op-discount-approval user-wise-discount-master discount-approval-master"),
    _c("vendor", r"supplier|vendor|distributor|dealer|party master", "vendor", "vendor-master"),
    _c("expiry", r"expir\w*|go(?:es)? bad|kharab|short expiry", "expiry batch stock",
       "store-item-master stock-receiving medicine-sales"),
    _c("pharmacy-sale", r"sell|sale\b|bech\w*|dispens\w*|counter par|dawai de", "pharmacy sale medicine",
       "medicine-sales"),
    _c("medicine", r"dawai\w*|dawa\b|dawaiyan|medicines?|drugs?|tablets?", "medicine drug item",
       "store-item-master medicine-sales", 0.4),
    # "receive goods against a PO" is a receiving task; the order is only the reference.
    _c("purchase-order", r"(?<!against )(?<!against a )(?<!against the )(?:purchase order|\bpo\b)|order (?:medicines?|stock|items?|from)|mangwa\w*|order de",
       "purchase order vendor", "purchase-order purchase-order-approval"),
    _c("indent", r"indent|requisition|purchase request|request (?:for )?(?:stock|items?|medicines?)|maang",
       "purchase request indent", "purchase-request purchase-request-approval"),
    _c("goods-receipt", r"goods|maal|\bgrn\b|receiv\w* (?:the )?(?:stock|goods|items?|medicines?)|inward|challan|"
       r"stock (?:aaya|aya|aa gaya)", "stock receiving grn invoice", "stock-receiving"),
    _c("surgery", r"surger\w*|operation|\bot\b|surgeon", "ot booking surgery",
       "ot-booking ot-booking-details ot-schedular surgery-master"),
    # "an admitted patient" / "admit patient se" only describe the patient; the task is something else (advance, billing).
    _c("admission", r"admitted\b(?! (?:patients?|mareez)\b)|admit(?!ted\b)\w*(?! patients? se\b)|(?<!before )(?<!after )(?<!during )admission|bharti|bhartee|bed par", "ipd admission bed", "ipd-admission bed-details"),
    _c("bed", r"\bbeds?\b|ward|vacant|khali", "bed ward", "bed-details bed-info bed-master", 0.6),
    _c("discharge", r"discharg\w*|chutti|chhutti|ghar bhej|release (?:the )?patient", "discharge process",
       "discharge-process-master"),
    _c("user-account", r"login|user ?id|username|password|new (?:staff|employee|user)|employee|staff account",
       "user master login", "user-master"),
    _c("access", r"access|permission|rights?\b|authori[sz]\w*|adhikar|menu (?:missing|nahi)|screen (?:nahi|not) "
       r"(?:dikh|show)", "user authorization role access", "user-authorization role-master"),
    # Entering results, not reading reports: "lab reports running late" is TAT, "derived lab value" is a formula.
    _c("lab-result", r"(?:enter|record|fill|type)\w* (?:the )?(?:blood |lab )?(?:test )?(?:result|value)s?|"
       r"(?:blood|test) (?:result|value)s?|result entry|observation",
       "result entry pathology", "pathology-result-entry result-entry-pathology"),
    _c("sample", r"samples?|specimen|barcode|collect blood", "sample collection", "sample-management department-receive"),
    _c("lab-receive", r"(?:receive|accept) (?:the )?sample|department receive|bench|sample .*department",
       "department receive", "department-receive"),
    _c("outsource", r"outsourc\w*|external lab|bahar (?:bhej|lab)", "send outsource", "send-outsource"),
    _c("tat", r"\btat\b|turnaround|late (?:lab )?reports?|reports? (?:are |is )?(?:running )?late|"
       r"delay\w* (?:report|result|sample)", "tat monitor",
       "lab-tat-monitor"),
    # "register a new vendor / user / doctor" registers that record, not a patient (live test 2026-12-09).
    _c("registration", r"regist\w*\b(?!\s+(?:an? |the )?(?:new )?(?:vendors?|suppliers?|users?|staff|employees?|"
       r"doctors?|items?|medicines?|banks?|compan(?:y|ies)|branch(?:es)?|roles?|corporates?|services?|departments?)\b)|"
       r"new patient|naya patient|first time|pehli baar|uhid", "patient registration",
       "patient-registration"),
    _c("appointment", r"appointment|(?:doctor|opd|visit) slots?|book (?:a )?(?:doctor|visit)|token", "opd appointment slot",
       "opd-appointment opd-appointment-confirmation"),
    _c("advance", r"advance|deposit|jama", "patient advance", "patient-advance"),
    _c("opd-bill", r"(?:opd|outpatient) bill|consultation fee|bill bana\w*", "opd billing", "opd-billing"),
    _c("ipd-bill", r"(?:ipd|inpatient|final) bill", "ipd billing", "ipd-billing"),
    _c("credit-note", r"credit note", "credit note", "credit-note credit-note-approval credit-note-generation"),
    _c("write-off", r"write ?off|bad debt|maaf", "write off", "write-off write-off-approval write-off-generation"),
    _c("corporate", r"insurance|\btpa\b|corporate|cashless|company patient", "corporate insurance",
       "corporate-master corporate-transfer-approval"),
    _c("tariff", r"tariff|rate list|price|charges|daam|keemat", "rate list tariff service",
       "rate-list-master tariff-manager service-master"),
    _c("consultation", r"prescri\w*|consult\w*|diagnos\w*|parchi|nuskha", "doctor consultation prescription",
       "doctor-consultation-new"),
    _c("doctor-setup", r"(?:add|new|naya) doctor|doctor (?:master|schedule)", "doctor master", "doctor-master"),
    _c("reprint", r"reprint|duplicate (?:bill|receipt)|print again|dobara print", "bill receipt reprint",
       "bill-receipt-reprint"),
    _c("collection", r"collect (?:the )?(?:payment|dues)|due amount|baaki|pending payment", "payment collection",
       "op-payment-collection"),
    _c("print-format", r"letterhead|print format|report header|footer", "print settings", "print-settings"),
    _c("staff-chat", r"message (?:a )?(?:colleague|staff|doctor)|\bchat\b", "staff chat", "staff-chat"),
    _c("store-item", r"(?:new|add|naya) (?:item|medicine|drug)|item master", "store item master", "store-item-master"),
    _c("approval-limits", r"approval (?:limit|level|flow|authority)", "approval authority",
       "approval-authority-master"),
)


_APPROVE = re.compile(r"\b(?:approv\w*|reject\w*|sanction\w*|manzoor\w*)\b", re.IGNORECASE)


def expand(query: str) -> Expansion:
    """Concepts named in the question, the HIS terms they add, and the screens they point to."""
    hits = [c for c in CONCEPTS if c.pattern.search(query)]
    approving = bool(_APPROVE.search(query))
    routes: dict[str, float] = {}
    for concept in hits:
        has_approval_screen = approving and any(r.endswith("-approval") for r in concept.routes)
        for i, route in enumerate(concept.routes):
            # Asked to approve or reject, the concept's approval screen is the answer and its entry screen comes second.
            # The gap is two ranks: with one, the entry screen's longer guide text out-scored the approval screen
            # whenever the guide wording changed slightly (golden case en-know-pr-approval, 2026-12-09).
            rank = min(i, 3)
            if has_approval_screen:
                rank = 0 if route.endswith("-approval") else max(rank, 2)
            routes[route] = max(routes.get(route, 0.0), concept.weight * (1.0 - 0.2 * rank))
    terms = tuple(dict.fromkeys(t for c in hits for t in c.terms))
    return Expansion(tuple(c.id for c in hits), terms, routes)
