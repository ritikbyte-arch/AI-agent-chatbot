"""Extract comprehensive platform knowledge across all HIS routes, APIs, fields, and calculations."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

WORKSPACE = Path(__file__).resolve().parents[2]
REGISTRY_DIR = Path(__file__).resolve().parents[1] / "docs" / "phase-0" / "registry"
FRONTEND_SCREENS = WORKSPACE / "HIS_Frontend" / "src" / "screens"
FRONTEND_ROOT = WORKSPACE / "HIS_Frontend" / "src"
BACKEND_ROOT = WORKSPACE / "HisWebApi"
OUTPUT_PATH = Path(__file__).resolve().parents[1] / "fixtures" / "native" / "full_platform_knowledge.json"

MODULE_MAP: list[tuple[str, tuple[str, ...]]] = [
    ("Staff Chat", ("staff-chat", "chat-authorization")),
    ("Patient Access & OPD", (
        "patient-registration", "opd-appointment", "opd-appointment-confirmation",
        "patient-advance", "patient-document", "patient-form-master",
    )),
    ("Billing & Financial Approvals", (
        "opd-billing", "ipd-billing", "op-payment-collection", "op-discount-approval",
        "discount-approval-master", "user-wise-discount-master", "opd-refund",
        "op-refund-approval", "op-refund-payment", "bill-receipt-reprint",
        "credit-note", "credit-note-approval", "credit-note-generation",
        "write-off", "write-off-approval", "write-off-generation",
        "opd-package-master", "ipd-package-master", "rate-list-master",
        "tariff-manager", "import-tariffs", "corporate-master", "corporate-transfer-approval",
        "service-master", "approval-authority-master",
    )),
    ("IPD & Operation Theatre", (
        "ipd-admission", "bed-details", "bed-info", "bed-master",
        "discharge-process-master", "ot-booking", "ot-booking-details",
        "ot-master", "ot-process-master", "ot-schedular", "surgery-master",
        "ivf-admission",
    )),
    ("Doctor & EMR", (
        "doctor-consultation-new", "doctor-master", "refer-doctor-master",
        "consultation-header-master", "diagnosis-master", "procedure-master",
        "emr-controls", "emr-templates", "allergy-master", "vital-master",
        "temperature-room",
    )),
    ("Laboratory & Diagnostics", (
        "sample-management", "department-receive", "lab-tat-monitor",
        "laboratory-help-desk", "laboratory-help", "lab-master",
        "lab-investigation-master", "formula-master", "investigation-observation-mapping",
        "lab-approval-authority-master", "lab-work-sheet", "refer-lab-master",
        "send-outsource", "template-investigation-interpretation",
        "pathology-result-entry", "result-entry-pathology", "result-entry-radiology",
        "histo-result-entry", "histo-report-master", "micro-result-entry",
        "micro-report-master", "allergy-result-entry", "control-test",
    )),
    ("Pharmacy & Procurement", (
        "stock-receiving", "purchase-request", "purchase-request-approval",
        "purchase-order", "purchase-order-approval", "medicine-sales",
        "store-item-master", "medical-store-master", "vendor-master",
    )),
    ("Dashboard & Reporting", ("dashboard", "mis-dashboard")),
    ("Administration & Security", (
        "role-master", "user-master", "user-group", "user-department",
        "user-authorization", "navigation-pane", "tab-master", "branch-master",
        "branch-settings", "location-master", "print-settings", "bank-master",
        "mrd-location", "company-setting", "gravity-master", "no-page",
    )),
]

MODULE_CALCULATIONS: dict[str, list[dict[str, str]]] = {
    "Billing & Financial Approvals": [
        {
            "id": "opd-billing-line",
            "title": "OPD & IPD Service Line Calculation",
            "formula": "Gross = Qty * Rate; Discount = round2(Gross * DiscountPer / 100) [or DiscountPer = (DiscountAmt / Gross) * 100]; NetAmount = round2(Gross - Discount)",
            "rules": "Discount % is clamped to 0–100 and Discount Amount cannot exceed Gross Amount. When Separate Collection Counter is disabled and Discount Approval is required, applying a discount triggers a Discount Approval Request instead of direct payment.",
            "source": "HIS_Frontend/src/screens/opdBilling/components/helperFunction.ts#L20",
        },
        {
            "id": "billing-balance-settlement",
            "title": "Bill Settlement, Advance, Refund & Credit Note",
            "formula": "BalanceDue = max(0, NetAmount - PaidAmount - AdvanceAdjusted - CreditNoteAmount); Refundable = min(PaidAmount, CancelledServiceNet)",
            "rules": "Discounts exceeding user rights (getUserDiscountRights) require approval from Approval Authority Master. Refunds, Credit Notes, and Write-Offs follow request -> approval -> payment/generation workflow.",
            "source": "HisWebApi/Controllers/Patientcontroller.cs#L733",
        },
    ],
    "Pharmacy & Procurement": [
        {
            "id": "grn-po-line",
            "title": "Stock Receiving (GRN) & Purchase Order Line Arithmetic",
            "formula": "EffectiveQty = (DealBuy > 0 && DealFree > 0) ? (DealBuy * Qty) / (DealBuy + DealFree) : Qty; Gross = round2(Rate * EffectiveQty); Disc = LineDiscPer > 0 ? round2(Gross * LineDiscPer / 100) : (LineDiscAmt > 0 ? round2(LineDiscAmt) : round2(Gross * HeaderDiscPer / 100)); SpclDisc = round2((Gross - Disc) * SpclDiscPer / 100); Taxable = Gross - Disc - SpclDisc; GST = round2(Taxable * GSTPer / 100); Net = Taxable + GST; Units = (Qty + FreeQty) * Packing; UnitCost = Net / Units; MRPUnit = (MRP * (Qty + FreeQty)) / Units; Payable = Math.round(sum(Net))",
            "rules": "Header GRN/PO Discount % applies ONLY when no line has its own Disc% or DiscAmt. Medical stores require Batch No, Rate <= MRP, and future Expiry Date (YYYY-MM) for expirable items. GST splits equally into CGST + SGST (intra-state) or IGST (inter-state). RoundOff = Payable - sum(Net).",
            "source": "HIS_Frontend/src/screens/stockReceiving/grnCalc.ts#L28",
        },
    ],
    "Patient Access & OPD": [
        {
            "id": "patient-dob-age",
            "title": "Patient Age and Date of Birth (DOB) Calculation",
            "formula": "Entering DOB computes exact AgeYears (0–130), AgeMonths (0–11), and AgeDays (0–31). Editing AgeYears/Months/Days derives DOB relative to today.",
            "rules": "Self Contact Number must be exactly 10 digits. Pincode (6 digits) triggers auto-lookup for Country, State, District, and City. Selecting an ID Proof Type makes ID Proof Number mandatory.",
            "source": "HIS_Frontend/src/validation/patientRegistrationSchema.ts#L47",
        },
    ],
    "Laboratory & Diagnostics": [
        {
            "id": "lab-formula-engine",
            "title": "Lab Formula & Result Validation Engine",
            "formula": "Supports numbers, obs(<ObservationId>), AGE, AGE_MONTHS, AGE_DAYS, operators (+ - * / ^), and functions min(), max(), pow(), sqrt(), abs(), log() (base 10), ln(), exp(), round(x[, d]) using MidpointRounding.AwayFromZero.",
            "rules": "Validation CheckTypes: SUM, DIFFERENCE, PRODUCT, RATIO, AVERAGE, MIN, MAX, EACH, EXPRESSION. Operators: EQ, NE, GT, GE, LT, LE, BETWEEN, NOTBETWEEN with Tolerance. ActionType 1 blocks save, ActionType 2 warns. Blank numeric results return null or skip when skipIfBlank=1.",
            "source": "HIS_Frontend/src/utils/labFormulaEngine.ts#L1",
        },
    ],
}


def human_title(route_key: str, component: str) -> str:
    words = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", component).strip()
    if words and len(words) > 2:
        return words
    return " ".join(part.capitalize() for part in route_key.split("-"))


def module_for_route(route_key: str) -> str:
    for module, routes in MODULE_MAP:
        if route_key in routes:
            return module
    return "General HIS"


def resolve_screen_dir(component_import: str) -> Path | None:
    # componentImport is relative to HIS_Frontend/src/screens/routes/
    rel = component_import.lstrip("./")
    if component_import.startswith("../"):
        candidate = (FRONTEND_ROOT / "screens" / component_import[3:]).resolve()
    else:
        candidate = (FRONTEND_ROOT / "screens" / "routes" / rel).resolve()
    if candidate.is_dir():
        return candidate
    if candidate.with_suffix(".tsx").is_file():
        return candidate.parent
    if (candidate / "index.tsx").is_file():
        return candidate
    return None


def extract_ui_signals(screen_dir: Path | None) -> dict[str, Any]:
    if screen_dir is None or not screen_dir.exists():
        return {"files": [], "labels": [], "validations": [], "actions": []}
    files = sorted(
        [p for p in screen_dir.rglob("*") if p.suffix in {".ts", ".tsx"} and ".test." not in p.name]
    )[:12]
    labels: list[str] = []
    validations: list[str] = []
    actions: list[str] = []
    label_re = re.compile(
        r'(?:label|placeholder|title|headerName|aria-label)\s*[:=]\s*["\']([^"\']{2,60})["\']'
        r'|<label[^>]*>\s*([A-Za-z0-9][^<]{1,50}?)\s*</label>'
    )
    val_re = re.compile(
        r'(?:required\(["\']([^"\']{3,90})["\']\)|toast\.(?:error|warn)\(["\']([^"\']{3,90})["\']\)'
        r'|return\s+["\']((?:Please|Select|Enter|Invalid)[^"\']{3,90})["\'])'
    )
    btn_re = re.compile(r'<button[^>]*>\s*(?:<[^>]+>\s*)*([A-Za-z0-9 &/\-]{2,40})\s*</button>')
    for path in files:
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for m in label_re.finditer(text):
            val = (m.group(1) or m.group(2) or "").strip()
            if val and not val.startswith("{") and val not in labels:
                labels.append(val)
        for m in val_re.finditer(text):
            val = (m.group(1) or m.group(2) or m.group(3) or "").strip()
            if val and val not in validations:
                validations.append(val)
        for m in btn_re.finditer(text):
            val = m.group(1).strip()
            if val and "{" not in val and val not in actions:
                actions.append(val)
    return {
        "files": [str(p.relative_to(WORKSPACE)).replace("\\", "/") for p in files[:6]],
        "labels": labels[:25],
        "validations": validations[:15],
        "actions": actions[:15],
    }


_SCHEMA_IMPORT = re.compile(r"""from\s+["'](?:@/|(?:\.\./)+)validation/([A-Za-z0-9_]+)["']""")
_SCHEMA_KEY = re.compile(r"^( {2,8})([A-Za-z_][A-Za-z0-9_]*)\s*:", re.MULTILINE)
_RULE_CALL = re.compile(
    r"\.(required|max|min|matches|email|typeError|test|moreThan|lessThan|oneOf|length|positive|integer|url)\("
)
_STRING = re.compile(r'"((?:[^"\\]|\\.)*)"|\'((?:[^\'\\]|\\.)*)\'|`([^`$]*)`')


def _call_args(text: str, start: int) -> str:
    """Text of a call's arguments from just after its opening parenthesis, matching nested brackets."""
    depth = 1
    for index in range(start, min(len(text), start + 600)):
        char = text[index]
        if char in "([{":
            depth += 1
        elif char in ")]}":
            depth -= 1
            if depth == 0:
                return text[start:index]
    return text[start:start + 600]


def field_label(key: str) -> str:
    words = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", key).replace("_", " ").split()
    if len(words) > 1 and words[-1].lower() == "id":
        words = words[:-1]
    return " ".join(word[:1].upper() + word[1:] for word in words)


def parse_schema_rules(text: str) -> list[dict[str, Any]]:
    """Every user-facing rule message in a yup schema, grouped by the field it belongs to."""
    found = list(_SCHEMA_KEY.finditer(text))
    # Field keys sit at the object's own indent; deeper keys (`is:`, `then:` inside `.when`) belong to a field.
    indent = min((len(m.group(1)) for m in found), default=0)
    keys = [m for m in found if len(m.group(1)) == indent]
    rules: list[dict[str, Any]] = []
    for position, key in enumerate(keys):
        end = keys[position + 1].start() if position + 1 < len(keys) else len(text)
        segment = text[key.end():end]
        messages: list[str] = []
        for call in _RULE_CALL.finditer(segment):
            strings = [next(g for g in m.groups() if g is not None) for m in _STRING.finditer(
                _call_args(segment, call.end()))]
            if call.group(1) == "test":
                strings = strings[1:]  # the first string is the test's name
            for message in strings:
                if len(message) >= 3 and " " in message and message not in messages:
                    messages.append(message)
        if messages:
            rules.append({"field": field_label(key.group(2)), "messages": messages})
    return rules


def imported_schemas(files: list[Path], src_root: Path = FRONTEND_ROOT) -> list[Path]:
    found: list[Path] = []
    for path in files:
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for match in _SCHEMA_IMPORT.finditer(text):
            for suffix in (".ts", ".tsx", ".js"):
                candidate = src_root / "validation" / f"{match.group(1)}{suffix}"
                if candidate.is_file() and candidate not in found:
                    found.append(candidate)
                    break
    return found


def extract_schema_rules(screen_dir: Path | None) -> tuple[list[dict[str, Any]], list[str]]:
    if screen_dir is None or not screen_dir.exists():
        return [], []
    files = [p for p in screen_dir.rglob("*") if p.suffix in {".ts", ".tsx"} and ".test." not in p.name]
    rules: list[dict[str, Any]] = []
    sources: list[str] = []
    for schema in imported_schemas(files):
        sources.append(str(schema.relative_to(WORKSPACE)).replace("\\", "/"))
        for rule in parse_schema_rules(schema.read_text(encoding="utf-8", errors="ignore")):
            if rule not in rules:
                rules.append(rule)
    return rules, sources


def extract_global_policies() -> list[dict[str, str]]:
    policies: list[dict[str, str]] = []
    appsettings = BACKEND_ROOT / "appsettings.json"
    if appsettings.is_file():
        raw_text = re.sub(r'(?m)^\s*//.*$|(?<=\d,)\s*//.*$', "", appsettings.read_text(encoding="utf-8"))
        raw = json.loads(raw_text)
        pw = raw.get("PasswordPolicy", {})
        lockout = raw.get("LoginLockout", {})
        otp = raw.get("OtpPolicy", {})
        dms = raw.get("DMS", {})
        policies.append({
            "id": "policy-auth-security",
            "title": "HIS Password, Login Lockout & OTP Policy",
            "text": (
                f"Password length: {pw.get('MinLength', 6)}–{pw.get('MaxLength', 100)} characters; "
                f"{pw.get('ErrorMessage', 'must include uppercase, digit, and special character')}. "
                f"Account locks for {lockout.get('LockoutMinutes', 15)} minutes after {lockout.get('MaxFailedAttempts', 5)} failed login attempts. "
                f"OTP expires in {otp.get('ExpiryMinutes', 5)} minutes (max {otp.get('MaxWrongAttempts', 5)} wrong attempts, "
                f"resend cooldown {otp.get('ResendCooldownSeconds', 60)}s, max {otp.get('MaxSendsPerWindow', 5)} sends per {otp.get('SendWindowMinutes', 60)} min)."
            ),
            "source": "HisWebApi/appsettings.json#L24",
        })
        policies.append({
            "id": "policy-dms-upload",
            "title": "HIS Document Management (DMS) Upload Limits",
            "text": (
                f"Maximum upload file size is {dms.get('MaxFileSizeMB', 25)} MB. "
                f"Allowed extensions: {', '.join(dms.get('AllowedExtensions', []))}. "
                f"Subfolders: {', '.join(dms.get('SubFolders', {}).keys())}."
            ),
            "source": "HisWebApi/appsettings.json#L42",
        })
    policies.append({
        "id": "policy-rbac-architecture",
        "title": "HIS Role-Based Access Control (RBAC) & Menu Mapping",
        "text": (
            "Access in HIS requires: (1) an active authenticated session JWT (with hospId, userId, sessionId), "
            "(2) an active role assigned to the user in the selected branch (GET /api/User/getUserRoles), "
            "(3) menu permission mapping for that branch and role (GET /api/User/getUserTabAndSubMenuMapping), "
            "and (4) module-specific rights where applicable (GET /api/User/getUserAccessRights, "
            "GET /api/Chat/getChatCapabilities, GET /api/Store/getPharmacyUserRights, GET /api/Patient/getUserDiscountRights). "
            "If a screen or button is missing, an administrator must assign the role/menu/right in User Authorization or Navigation Pane."
        ),
        "source": "HisWebApi/Controllers/UserController.cs#L363",
    })
    return policies


def main() -> None:
    frontend = json.loads((REGISTRY_DIR / "frontend.json").read_text(encoding="utf-8"))
    backend = json.loads((REGISTRY_DIR / "backend.json").read_text(encoding="utf-8"))
    api_by_key = {item["key"]: item for item in frontend["apiConstants"]}
    endpoint_by_sig = {f"{item['verb']} {item['route']}": item for item in backend["endpoints"]}

    screens: list[dict[str, Any]] = []
    for entry in frontend["routeMap"]:
        route_key = entry["key"]
        component = entry["component"]
        module = module_for_route(route_key)
        title = human_title(route_key, component)
        screen_dir = resolve_screen_dir(entry["componentImport"])
        ui = extract_ui_signals(screen_dir)
        rules, schema_files = extract_schema_rules(screen_dir)
        # Schema messages are the real save-blocking rules; screen-level toasts follow them.
        validations = list(dict.fromkeys([m for r in rules for m in r["messages"]] + ui["validations"]))[:40]

        linked_endpoints: list[dict[str, str]] = []
        for ep_key in entry.get("directEndpointKeys", []):
            const_info = api_by_key.get(ep_key)
            if not const_info:
                continue
            matches = const_info.get("staticPathMatches") or []
            if matches:
                for sig in matches[:2]:
                    ep = endpoint_by_sig.get(sig)
                    linked_endpoints.append({
                        "key": ep_key,
                        "signature": sig,
                        "controller": ep["controller"] if ep else "",
                        "action": ep["action"] if ep else "",
                    })
            else:
                linked_endpoints.append({
                    "key": ep_key,
                    "signature": f"api/{const_info['path']}",
                    "controller": "",
                    "action": "",
                })

        calcs = MODULE_CALCULATIONS.get(module, [])
        labels_str = ", ".join(ui["labels"][:12]) if ui["labels"] else "Standard HIS master/transaction fields"
        actions_str = ", ".join(ui["actions"][:8]) if ui["actions"] else "Search, Save, Reset"
        ep_summary = ", ".join(ep["signature"] for ep in linked_endpoints[:6]) or "Uses shared HIS master/session endpoints"
        val_summary = "; ".join(validations[:5])

        summary_en = (
            f"{title} (route `/{route_key}`, module: {module}). "
            f"Key UI fields/controls: {labels_str}. "
            f"Primary actions: {actions_str}. "
            f"Connected HIS APIs: {ep_summary}."
        )
        if val_summary:
            summary_en += f" Key validations: {val_summary}."

        summary_hinglish = (
            f"{title} (route `/{route_key}`, module: {module}) HIS ka ek authorized screen hai. "
            f"Is screen ke mukhya fields/controls: {labels_str}. "
            f"Actions: {actions_str}. "
            f"Connected APIs: {ep_summary}."
        )
        if val_summary:
            summary_hinglish += f" Validations: {val_summary}."

        screens.append({
            "route": route_key,
            "title": title,
            "module": module,
            "component": component,
            "source_file": entry["source"]["file"],
            "source_line": entry["source"]["line"],
            "component_files": ui["files"],
            "fields": ui["labels"],
            "actions": ui["actions"],
            "validations": validations,
            "rules": rules,
            "schema_files": schema_files,
            "endpoints": linked_endpoints,
            "calculations": [c["id"] for c in calcs],
            "summary_en": summary_en,
            "summary_hinglish": summary_hinglish,
        })

    all_calcs = [
        calc | {"module": module}
        for module, calcs in MODULE_CALCULATIONS.items()
        for calc in calcs
    ]

    # Error catalogue: the message a user sees -> the screen(s) and field it comes from.
    validation_messages: dict[str, list[dict[str, str]]] = {}
    for screen in screens:
        for rule in screen["rules"]:
            for message in rule["messages"]:
                where = {"route": screen["route"], "field": rule["field"]}
                if where not in validation_messages.setdefault(message, []):
                    validation_messages[message].append(where)

    payload = {
        "version": "his-full-platform-v2",
        "stats": {
            "total_routes": len(screens),
            "total_backend_endpoints": len(backend["endpoints"]),
            "total_calculations": len(all_calcs),
            "total_policies": len(extract_global_policies()),
        },
        "policies": extract_global_policies(),
        "calculations": all_calcs,
        "screens": screens,
        "validation_messages": validation_messages,
        "backend_endpoints": [
            {
                "controller": ep["controller"],
                "action": ep["action"],
                "verb": ep["verb"],
                "route": ep["route"],
                "auth": ep.get("authorizationAttributes", []),
                "params": [p["name"] for p in ep.get("parameters", [])],
                "source": f"{ep['source']['file']}#L{ep['source']['line']}",
            }
            for ep in backend["endpoints"]
        ],
    }
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Wrote {OUTPUT_PATH}: {payload['stats']}")


if __name__ == "__main__":
    main()
