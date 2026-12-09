"""Curated, declarative HIS domain read tools.

Each tool names the exact HisWebApi GET endpoints it calls and the HIS screens (menu routes) that grant it.
Endpoint paths and parameters are verified against HisWebApi controllers; routes follow the HIS frontend
screens that call the same endpoints. The model fills typed arguments only: branch and role always come from
the verified session, and every call is re-checked against the user's screens before it runs.
"""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

from .his_adapter import HisAuthError, HisPlatformAdapter, ResolvedScope

DATE = {"type": "string", "pattern": r"^\d{4}-\d{2}-\d{2}$", "description": "YYYY-MM-DD"}
UHID = {"type": "string", "minLength": 3, "maxLength": 40}
VISIT_ID = {"type": "integer", "minimum": 1, "description": "IPD visit ID (from IPD beds/admissions or patient search)"}


def _schema(properties: dict[str, Any], required: tuple[str, ...] = ()) -> dict[str, Any]:
    schema: dict[str, Any] = {"type": "object", "additionalProperties": False, "properties": properties}
    if required:
        schema["required"] = list(required)
    return schema


@dataclass(frozen=True)
class EndpointCall:
    """One HIS GET call. ``params`` maps HIS query names to tool argument names."""

    key: str
    path: str
    params: Mapping[str, str] = field(default_factory=dict)
    defaults: Mapping[str, Any] = field(default_factory=dict)
    routes: tuple[str, ...] = ()  # narrower than the tool's routes; empty means the tool's routes
    send_role: bool = False


@dataclass(frozen=True)
class DomainTool:
    name: str
    title: str
    description: str
    module: str
    routes: tuple[str, ...]
    keywords: tuple[str, ...]
    input_schema: dict[str, Any]
    calls: tuple[EndpointCall, ...] = ()
    # Alternative call sets chosen by the value of ``variant_arg`` (each with its own screens).
    variant_arg: str = ""
    variants: Mapping[str, tuple[EndpointCall, ...]] = field(default_factory=dict)
    default_days: int = 30  # window used when from_date/to_date are omitted

    def all_routes(self) -> tuple[str, ...]:
        calls = [c for group in self.variants.values() for c in group] + list(self.calls)
        return tuple(dict.fromkeys(list(self.routes) + [r for c in calls for r in c.routes]))


def _approvals(path: str, *routes: str) -> tuple[EndpointCall, ...]:
    return (EndpointCall("requests", path, {"fromDate": "from_date", "toDate": "to_date"}, routes=routes),)


DOMAIN_TOOLS: tuple[DomainTool, ...] = (
    DomainTool(
        name="get_pending_approvals",
        title="Pending Financial Approval Requests",
        description="List OPD refund, credit note, write-off or corporate transfer requests awaiting approval in "
                    "the current branch for a date range (default: last 30 days).",
        module="Billing & Financial Approvals",
        routes=(),
        keywords=("approval", "approve", "pending", "refund", "credit note", "write off", "write-off",
                  "corporate transfer", "manzoori"),
        input_schema=_schema({
            "kind": {"type": "string", "enum": ["op_refund", "credit_note", "write_off", "corporate_transfer"]},
            "from_date": DATE, "to_date": DATE,
        }, ("kind",)),
        variant_arg="kind",
        variants={
            "op_refund": _approvals("/Patient/getOPDRefundRequestListForApproval", "op-refund-approval", "op-refund-payment"),
            "credit_note": _approvals("/Patient/getCreditNoteRequestListForApproval", "credit-note-approval",
                                      "credit-note-generation"),
            "write_off": _approvals("/Patient/getWriteOffRequestListForApproval", "write-off-approval",
                                    "write-off-generation"),
            "corporate_transfer": _approvals("/IPD/getCorporateTransferRequestListForApproval",
                                             "corporate-transfer-approval"),
        },
    ),
    DomainTool(
        name="get_patient_balance",
        title="Patient Outstanding Balance (OPD, IPD, Pharmacy)",
        description="Get a patient's outstanding OPD, IPD and pharmacy balance by UHID. Only the balances for "
                    "screens the user can open are returned.",
        module="Billing & Financial Approvals",
        routes=(),
        keywords=("balance", "outstanding", "due", "dues", "pending amount", "baki", "kitna baki"),
        input_schema=_schema({"uhid": UHID}, ("uhid",)),
        calls=(
            EndpointCall("opd", "/Patient/getPatientBalanceAmountOPD", {"uhid": "uhid"},
                         routes=("opd-billing", "op-payment-collection")),
            EndpointCall("ipd", "/Patient/getPatientBalanceAmountIPD", {"uhid": "uhid"},
                         routes=("opd-billing", "ipd-billing")),
            EndpointCall("pharmacy", "/Patient/getPatientBalanceAmountPharmacy", {"uhid": "uhid"},
                         routes=("medicine-sales",)),
        ),
    ),
    DomainTool(
        name="get_ipd_billing_summary",
        title="IPD Bill Summary",
        description="Get the running IPD bill summary (charges, advances, discounts, balance) for an IPD visit.",
        module="IPD & Operation Theatre",
        routes=("ipd-billing",),
        keywords=("ipd bill", "ipd billing", "running bill", "final bill", "advance", "interim bill"),
        input_schema=_schema({"visit_id": VISIT_ID}, ("visit_id",)),
        calls=(EndpointCall("summary", "/IPD/getIPDBillingSummary", {"visitId": "visit_id"}),),
    ),
    DomainTool(
        name="check_discharge_readiness",
        title="Discharge Readiness Check",
        description="Explain whether an IPD patient can be discharged: runs the HIS discharge validation and shows "
                    "the current and completed discharge steps. Use it when staff ask why discharge is blocked.",
        module="IPD & Operation Theatre",
        routes=("ipd-billing",),
        keywords=("discharge", "discharge blocked", "why discharge", "discharge nahi", "clearance", "chutti"),
        input_schema=_schema({"visit_id": VISIT_ID}, ("visit_id",)),
        calls=(
            EndpointCall("validation", "/IPD/validatePatientDischarge", {"visitId": "visit_id"}),
            EndpointCall("currentStep", "/IPD/getCurrentDischargeProcess", {"visitId": "visit_id"}),
            EndpointCall("process", "/IPD/getPatientDischargeProcess", {"visitId": "visit_id"}),
        ),
    ),
    DomainTool(
        name="get_ipd_bed_history",
        title="IPD Bed Transfer History",
        description="List the bed and ward transfers of an IPD visit.",
        module="IPD & Operation Theatre",
        routes=("ipd-billing", "ipd-admission"),
        keywords=("bed history", "bed transfer", "ward transfer", "shifted", "bed change"),
        input_schema=_schema({"visit_id": VISIT_ID}, ("visit_id",)),
        calls=(EndpointCall("beds", "/IPD/getIPDPatientBedHistory", {"visitId": "visit_id"}),),
    ),
    DomainTool(
        name="search_lab_investigations",
        title="Lab Investigation Status (Help Desk)",
        description="Search patient lab investigations and their status by UHID, IPD number, lab number or patient "
                    "name for a date range (default: last 7 days). visit_type: 0 all, 1 OPD, 2 IPD.",
        module="Laboratory & Diagnostics",
        routes=("laboratory-help-desk", "laboratory-help"),
        keywords=("lab", "report", "result", "investigation", "test status", "sample", "lab no", "report ready"),
        input_schema=_schema({
            "uhid": UHID,
            "ipd_no": {"type": "string", "maxLength": 40},
            "lab_no": {"type": "string", "maxLength": 40},
            "patient_name": {"type": "string", "minLength": 2, "maxLength": 80},
            "visit_type": {"type": "integer", "enum": [0, 1, 2]},
            "from_date": DATE, "to_date": DATE,
        }),
        calls=(EndpointCall(
            "investigations", "/Lab/searchPatientInvestigationForLaboratoryHelpDesk",
            {"uhid": "uhid", "ipdNo": "ipd_no", "labNo": "lab_no", "patientName": "patient_name",
             "typeId": "visit_type", "fromDate": "from_date", "toDate": "to_date"},
            defaults={"typeId": 0}, send_role=True,
        ),),
        default_days=7,
    ),
    DomainTool(
        name="get_sample_journey",
        title="Lab Sample Journey",
        description="Trace a lab sample's journey (collection, receiving, processing, approval) by patient "
                    "investigation ID from search_lab_investigations.",
        module="Laboratory & Diagnostics",
        routes=("laboratory-help-desk", "laboratory-help", "sample-management"),
        keywords=("sample journey", "sample status", "where is sample", "sample track", "collected", "received"),
        input_schema=_schema({"patient_investigation_id": {"type": "integer", "minimum": 1}},
                             ("patient_investigation_id",)),
        calls=(EndpointCall("journey", "/Lab/getSampleJourneyByPatientInvestigationId",
                            {"patientInvestigationId": "patient_investigation_id"}),),
    ),
    DomainTool(
        name="get_lab_tat_late_register",
        title="Lab TAT Late Register",
        description="List lab investigations that breached their turnaround time for a period such as 7d or 30d.",
        module="Laboratory & Diagnostics",
        routes=("lab-tat-monitor",),
        keywords=("late", "delayed", "tat breach", "overdue report", "late register"),
        input_schema=_schema({"period": {"type": "string", "pattern": r"^\d{1,3}d$"}}),
        calls=(EndpointCall("late", "/Lab/getLabTATLateRegister", {"period": "period"}, defaults={"period": "30d"}),),
    ),
    DomainTool(
        name="get_item_stock_by_department",
        title="Item Stock by Department",
        description="Show the stock of one store item across departments/stores. Get item_id from "
                    "get_pharmacy_stock_and_expiry.",
        module="Pharmacy & Procurement",
        routes=("purchase-request", "store-item-master", "stock-receiving"),
        keywords=("stock in department", "department stock", "which store", "item stock", "kahan hai"),
        input_schema=_schema({"item_id": {"type": "integer", "minimum": 1}}, ("item_id",)),
        calls=(EndpointCall("stock", "/Store/getItemStockByDepartment", {"itemId": "item_id"}),),
    ),
    DomainTool(
        name="get_pharmacy_requests",
        title="Pharmacy Requests (EMR, Indent, Discharge)",
        description="List pharmacy requests of a type (emr prescriptions, ward indents, discharge medicines) with "
                    "status counts, for the pharmacy sale screen.",
        module="Pharmacy & Procurement",
        routes=("medicine-sales",),
        keywords=("indent", "pharmacy request", "prescription request", "discharge medicine", "ward request"),
        input_schema=_schema({
            "type": {"type": "string", "enum": ["emr", "indent", "discharge"]},
            "search": {"type": "string", "maxLength": 60},
        }, ("type",)),
        calls=(
            EndpointCall("counts", "/Store/getPharmacyRequestCounts", send_role=True),
            EndpointCall("requests", "/Store/getPharmacyRequests", {"type": "type", "search": "search"},
                         send_role=True),
        ),
    ),
    DomainTool(
        name="get_grn_drafts",
        title="Unsaved GRN Drafts",
        description="List unsaved Stock Receiving (GRN) drafts in the current branch.",
        module="Pharmacy & Procurement",
        routes=("stock-receiving",),
        keywords=("draft", "unsaved grn", "grn draft", "saved draft"),
        input_schema=_schema({}),
        calls=(EndpointCall("drafts", "/Store/getGrnUnsavedDrafts"),),
    ),
    DomainTool(
        name="get_approved_prs_for_po",
        title="Approved Purchase Requests Awaiting PO",
        description="List approved purchase requests not yet used by a purchase order (default: last 30 days).",
        module="Pharmacy & Procurement",
        routes=("purchase-order",),
        keywords=("approved pr", "pending po", "pr for po", "requests without po"),
        input_schema=_schema({
            "store_type": {"type": "string", "enum": ["Medical", "General"]},
            "from_date": DATE, "to_date": DATE,
        }),
        calls=(EndpointCall("requests", "/Store/getApprovedPurchaseRequestsForPO",
                            {"storeType": "store_type", "fromDate": "from_date", "toDate": "to_date"},
                            defaults={"storeType": "Medical"}),),
    ),
    DomainTool(
        name="get_doctor_timings",
        title="Doctor OPD Timings",
        description="Get a doctor's OPD days and timings. Get doctor_id from get_doctors.",
        module="Patient Access & OPD",
        routes=("doctor-master", "opd-appointment", "opd-appointment-confirmation"),
        keywords=("timing", "timings", "schedule", "opd time", "available days", "kab baithte"),
        input_schema=_schema({"doctor_id": {"type": "integer", "minimum": 1}}, ("doctor_id",)),
        calls=(EndpointCall("timings", "/Doctor/getDoctorTimingDetails", {"doctorId": "doctor_id"}),),
    ),
)


def _with_date_defaults(tool: DomainTool, arguments: dict[str, Any]) -> dict[str, Any]:
    props = tool.input_schema.get("properties", {})
    out = dict(arguments)
    if "to_date" in props and not out.get("to_date"):
        out["to_date"] = date.today().isoformat()
    if "from_date" in props and not out.get("from_date"):
        out["from_date"] = (date.today() - timedelta(days=tool.default_days)).isoformat()
    return out


def _call_params(call: EndpointCall, arguments: dict[str, Any]) -> dict[str, Any]:
    params = dict(call.defaults)
    for his_name, arg_name in call.params.items():
        value = arguments.get(arg_name)
        if value is not None and value != "":
            params[his_name] = value
    return params


async def run_domain_tool(
    tool: DomainTool, arguments: dict[str, Any], scope: ResolvedScope, adapter: HisPlatformAdapter,
) -> dict[str, Any]:
    """Run the permitted calls of a tool. Arguments must already be schema-validated."""
    calls = tool.variants.get(str(arguments.get(tool.variant_arg)), ()) if tool.variant_arg else tool.calls
    permitted = [c for c in calls if scope.has_any_route(c.routes or tool.routes)]
    if not permitted:
        raise HisAuthError(403, "TOOL_ACCESS_DENIED")
    args = _with_date_defaults(tool, arguments)
    results = await asyncio.gather(*(
        adapter.read_endpoint(scope, c.path, _call_params(c, args), send_role=c.send_role) for c in permitted
    ))
    data: dict[str, Any] = {c.key: r for c, r in zip(permitted, results, strict=True)}
    if "from_date" in args:
        data["period"] = {"from": args["from_date"], "to": args.get("to_date")}
    return data
