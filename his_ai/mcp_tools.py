"""RBAC-filtered MCP tool registry, dynamic tool retrieval, and JSON-RPC 2.0 handler."""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

import httpx
from pydantic import BaseModel, ConfigDict, ValidationError

from . import training
from .operation_log import operation, timed
from .domain_tools import DOMAIN_TOOLS, DomainTool, run_domain_tool
from .his_adapter import VENDOR_ROUTE, HisAuthError, HisPlatformAdapter, ResolvedScope
from .knowledge.hybrid_rag import KNOWLEDGE_FILE
from .tool_schema import ToolArgumentError, validate_arguments

RiskLevel = Literal["low", "medium", "high"]
ToolKind = Literal["read", "calc", "diagnostic", "write"]


@dataclass(frozen=True)
class McpToolSpec:
    name: str
    title: str
    description: str
    module: str
    kind: ToolKind
    risk: RiskLevel
    required_routes: tuple[str, ...]
    requires_chat_capability: bool = False
    requires_admin: bool = False
    keywords: tuple[str, ...] = ()
    input_schema: dict[str, Any] = field(default_factory=dict)


TOOL_SPECS: tuple[McpToolSpec, ...] = (
    McpToolSpec(
        name="check_my_access",
        title="Check My HIS Access & Permissions",
        description="Inspect current HIS branch, role, authorized menus, Staff Chat capability, and access rights to explain why a feature is allowed or denied.",
        module="Security & Access",
        kind="diagnostic",
        risk="low",
        required_routes=(),
        keywords=("access", "permission", "role", "menu", "why", "denied", "kyun", "nahi", "rights", "feature"),
        input_schema={
            "type": "object",
            "additionalProperties": False,
            "properties": {"feature_name": {"type": "string", "maxLength": 100}},
        },
    ),
    McpToolSpec(
        name="get_dashboard_summary",
        title="Dashboard Activity Summary",
        description=("Get today's branch-scoped OPD visits/appointments, new IPD admissions made today and discharges "
                     "from HIS Dashboard. Not the number of patients currently admitted: use "
                     "get_ipd_beds_and_admissions for that."),
        module="Dashboard & Reporting",
        kind="read",
        risk="low",
        required_routes=("dashboard",),
        keywords=("dashboard", "today", "aaj", "kitne", "how many", "admission", "discharge", "opd", "visit", "count", "summary"),
        input_schema={"type": "object", "additionalProperties": False, "properties": {}},
    ),
    McpToolSpec(
        name="search_patients",
        title="Search Patients",
        description="Search registered patients in the current branch by UHID, first name, or 10-digit mobile number.",
        module="Patient Access & OPD",
        kind="read",
        risk="low",
        required_routes=("patient-registration", "opd-appointment", "opd-billing", "ipd-admission", "doctor-consultation-new"),
        keywords=("patient", "uhid", "search", "find", "lookup", "mobile", "registration", "mareez"),
        input_schema={
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "uhid": {"type": "string", "maxLength": 40},
                "first_name": {"type": "string", "maxLength": 60},
                "contact_number": {"type": "string", "maxLength": 20},
            },
        },
    ),
    McpToolSpec(
        name="get_doctors",
        title="List Branch Doctors",
        description=("List active doctors in the current branch with their department. department_id is optional "
                     "and must be a numeric HIS department ID; leave it out to list every doctor."),
        module="Patient Access & OPD",
        kind="read",
        risk="low",
        required_routes=("opd-appointment", "opd-appointment-confirmation", "opd-billing", "ipd-admission", "doctor-master"),
        keywords=("doctor", "doctors", "specialist", "opd", "department"),
        input_schema={
            "type": "object",
            "additionalProperties": False,
            "properties": {"department_id": {"type": "string", "maxLength": 40}},
        },
    ),
    McpToolSpec(
        name="get_doctor_slots",
        title="Get Doctor Available Slots",
        description="Fetch available OPD appointment slots for a given doctor ID and date (YYYY-MM-DD).",
        module="Patient Access & OPD",
        kind="read",
        risk="low",
        required_routes=("opd-appointment", "opd-appointment-confirmation"),
        keywords=("slot", "slots", "appointment", "available", "schedule", "timing", "book"),
        input_schema={
            "type": "object",
            "additionalProperties": False,
            "required": ["doctor_id", "appointment_date"],
            "properties": {
                "doctor_id": {"type": "integer", "minimum": 1},
                "appointment_date": {"type": "string", "pattern": "^\\d{4}-\\d{2}-\\d{2}$"},
            },
        },
    ),
    McpToolSpec(
        name="get_ipd_beds_and_admissions",
        title="IPD Beds & Admitted Patients",
        description="Check available IPD beds and currently admitted IPD patients in the current branch.",
        module="IPD & Operation Theatre",
        kind="read",
        risk="low",
        required_routes=("ipd-admission", "ipd-billing", "bed-details", "bed-info", "bed-master"),
        keywords=("ipd", "bed", "beds", "admit", "admitted", "ward", "room", "occupancy", "vacant"),
        input_schema={
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "type_id": {"type": "integer", "minimum": 1},
                "search_text": {"type": "string", "maxLength": 60},
            },
        },
    ),
    McpToolSpec(
        name="get_pharmacy_stock_and_expiry",
        title="Pharmacy Stock & Expiring Medicines",
        description="Search pharmacy medicines/items and inspect batch stock, MRP, and batches expiring within N days.",
        module="Pharmacy & Procurement",
        kind="read",
        risk="low",
        required_routes=("medicine-sales", "stock-receiving", "store-item-master", "purchase-order"),
        keywords=("pharmacy", "medicine", "medicines", "stock", "expire", "expiring", "expiry", "batch", "dawai"),
        input_schema={
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "search": {"type": "string", "minLength": 2, "maxLength": 60},
                "expiring_within_days": {"type": "integer", "minimum": 1, "maximum": 730},
            },
        },
    ),
    McpToolSpec(
        name="get_procurement_summary",
        title="GRN, Purchase Order & Purchase Request List",
        description="Fetch recent Stock Receiving (GRN), Purchase Order (PO), or Purchase Request (PR) summaries for the branch.",
        module="Pharmacy & Procurement",
        kind="read",
        risk="low",
        required_routes=("stock-receiving", "purchase-order", "purchase-order-approval", "purchase-request", "purchase-request-approval"),
        keywords=("grn", "po", "pr", "purchase order", "purchase request", "receiving", "vendor", "invoice"),
        input_schema={
            "type": "object",
            "additionalProperties": False,
            "properties": {"kind": {"type": "string", "enum": ["po", "pr", "grn"]}},
        },
    ),
    McpToolSpec(
        name="get_lab_tat_summary",
        title="Lab TAT & Pending Worklist",
        description="Check Laboratory Turnaround Time (TAT) metrics and pending sample worklist.",
        module="Laboratory & Diagnostics",
        kind="read",
        risk="low",
        required_routes=("lab-tat-monitor", "laboratory-help-desk", "sample-management", "department-receive"),
        keywords=("lab", "tat", "sample", "pending", "test", "pathology", "worklist", "investigation"),
        input_schema={
            "type": "object",
            "additionalProperties": False,
            "properties": {"period": {"type": "string", "maxLength": 16}},
        },
    ),
    McpToolSpec(
        name="get_billing_and_dues",
        title="OPD Billing Receipts & Patient Dues",
        description="Check OPD receipts by Visit No or patient previous dues by Patient ID.",
        module="Billing & Financial Approvals",
        kind="read",
        risk="low",
        required_routes=("opd-billing", "ipd-billing", "op-payment-collection", "op-discount-approval"),
        keywords=("bill", "billing", "invoice", "receipt", "due", "dues", "balance", "payment"),
        input_schema={
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "visit_no": {"type": "string", "maxLength": 40},
                "patient_id": {"type": "integer", "minimum": 1},
            },
        },
    ),
    McpToolSpec(
        name="get_staff_chat_overview",
        title="Staff Chat Capability",
        description="Verify whether the current HIS role and branch can use Staff Chat. Returns a capability boolean.",
        module="Staff Chat",
        kind="read",
        risk="low",
        required_routes=("staff-chat",),
        requires_chat_capability=True,
        keywords=("staff chat", "chat permission", "chat access"),
        input_schema={"type": "object", "additionalProperties": False, "properties": {}},
    ),
    McpToolSpec(
        name="get_master_lookup",
        title="HIS Master Lookup (Pincode, Insurance, Corporate, Vendors)",
        description="Look up location by 6-digit pincode, insurance companies, corporates, or approved vendors.",
        module="Platform Masters",
        kind="read",
        risk="low",
        required_routes=(),
        keywords=("pincode", "location", "city", "state", "insurance", "corporate", "vendor", "vendors"),
        input_schema={
            "type": "object",
            "additionalProperties": False,
            "required": ["kind"],
            "properties": {
                "kind": {"type": "string", "enum": ["pincode", "insurance", "corporate", "vendors"]},
                "query": {"type": "string", "maxLength": 40},
            },
        },
    ),
    McpToolSpec(
        name="calculate_his_values",
        title="HIS Formula & Field Calculator",
        description=(
            "Run deterministic HIS calculations. params by formula_type: "
            "grn_line {qty, rate, mrp, gst_per, disc_per, packing, free_qty, ...} for PO/GRN line GST, discount and "
            "unit cost (GST on an amount: qty 1, rate = amount, mrp = amount); "
            "billing_line {rate, qty, discount_per or discount_amt, paid_amount, advance_adjusted}; "
            "age_from_dob {dob: YYYY-MM-DD}; dob_from_age {years, months, days}; "
            "lab_formula {expression, observations: {observationId: value}}."
        ),
        module="Calculations & Rules",
        kind="calc",
        risk="low",
        required_routes=(),
        keywords=("calculate", "calculation", "formula", "gst", "discount", "net", "mrp", "rate", "age", "dob", "lab", "hisab"),
        input_schema={
            "type": "object",
            "additionalProperties": False,
            "required": ["formula_type", "params"],
            "properties": {
                "formula_type": {
                    "type": "string",
                    "enum": ["grn_line", "billing_line", "age_from_dob", "dob_from_age", "lab_formula"],
                },
                "params": {"type": "object"},
            },
        },
    ),
    McpToolSpec(
        name="create_staff_chat_conversation",
        title="Create Direct Staff Chat Conversation (Requires Confirmation)",
        description="Propose creating a direct Staff Chat conversation with a colleague user ID. Requires explicit user confirmation before execution.",
        module="Staff Chat",
        kind="write",
        risk="medium",
        required_routes=("staff-chat",),
        requires_chat_capability=True,
        keywords=("create", "start", "new chat", "conversation", "staff chat"),
        input_schema={
            "type": "object",
            "additionalProperties": False,
            "required": ["recipient_user_id"],
            "properties": {"recipient_user_id": {"type": "integer", "minimum": 1}},
        },
    ),
    McpToolSpec(
        name="mark_staff_chat_read",
        title="Mark Staff Chat Conversation Read (Requires Confirmation)",
        description="Propose advancing the read position on a Staff Chat conversation. Requires explicit user confirmation before execution.",
        module="Staff Chat",
        kind="write",
        risk="medium",
        required_routes=("staff-chat",),
        requires_chat_capability=True,
        keywords=("mark", "read", "staff chat", "unread"),
        input_schema={
            "type": "object",
            "additionalProperties": False,
            "required": ["conversation_id", "through_sequence"],
            "properties": {
                "conversation_id": {"type": "string", "minLength": 1, "maxLength": 64},
                "through_sequence": {"type": "integer", "minimum": 1},
            },
        },
    ),
    McpToolSpec(
        name="list_roles_and_users",
        title="List HIS Roles, Departments & Users",
        description="Read active HIS roles, departments, and matching user accounts from Admin Masters.",
        module="Admin & User Authorization",
        kind="read",
        risk="low",
        required_routes=("user-master", "user-authorization", "role-master"),
        requires_admin=True,
        keywords=("user", "users", "role", "roles", "department", "pharmacy", "access", "permission", "ram"),
        input_schema={
            "type": "object",
            "additionalProperties": False,
            "properties": {"search": {"type": "string", "maxLength": 60}},
        },
    ),
    McpToolSpec(
        name="create_his_user",
        title="Create HIS User Account (Requires Confirmation)",
        description="Propose creating a new HIS user in User Master and optionally mapping a role such as Pharmacy.",
        module="Admin & User Authorization",
        kind="write",
        risk="high",
        required_routes=("user-master",),
        requires_admin=True,
        keywords=("new user", "create user", "register user", "user master", "staff account"),
        input_schema={
            "type": "object",
            "additionalProperties": False,
            "required": ["firstName", "userName", "email", "contact", "dob", "gender", "password"],
            "properties": {
                "firstName": {"type": "string", "minLength": 1, "maxLength": 100},
                "middleName": {"type": "string", "maxLength": 100},
                "lastName": {"type": "string", "maxLength": 100},
                "userName": {"type": "string", "minLength": 1, "maxLength": 50},
                "email": {"type": "string", "minLength": 3, "maxLength": 100},
                "contact": {"type": "string", "pattern": "^\\d{10}$"},
                "dob": {"type": "string", "minLength": 10, "maxLength": 20},
                "gender": {"type": "string", "enum": ["Male", "Female", "Other"]},
                "userRoleId": {"type": "integer", "minimum": 0},
                "userRole": {"type": "string", "maxLength": 100},
                "userDepartmentId": {"type": "integer", "minimum": 0},
                "isActive": {"type": "integer"},
                "password": {"type": "string", "minLength": 6, "maxLength": 32},
            },
        },
    ),
    McpToolSpec(
        name="assign_user_role_and_access",
        title="Assign HIS Role & Access to User (Requires Confirmation)",
        description="Propose assigning a branch role (e.g. Pharmacy) to an existing HIS user via User Authorization.",
        module="Admin & User Authorization",
        kind="write",
        risk="high",
        required_routes=("user-authorization",),
        requires_admin=True,
        keywords=("assign role", "give access", "user authorization", "pharmacy access"),
        input_schema={
            "type": "object",
            "additionalProperties": False,
            "required": ["userId", "roleId"],
            "properties": {
                "userId": {"type": "integer", "minimum": 1},
                "roleId": {"type": "integer", "minimum": 1},
                "roleName": {"type": "string", "maxLength": 100},
                "userName": {"type": "string", "maxLength": 50},
            },
        },
    ),
    McpToolSpec(
        name="create_his_role",
        title="Create / Update HIS Security Role (Requires Confirmation)",
        description="Propose creating or updating an HIS role (such as AT Technician, Pharmacist, or Front Desk) in Role Master.",
        module="Admin & User Authorization",
        kind="write",
        risk="high",
        required_routes=("role-master",),
        requires_admin=True,
        keywords=("add role", "create role", "new role", "role master", "technician", "update role"),
        input_schema={
            "type": "object",
            "additionalProperties": False,
            "required": ["roleName"],
            "properties": {
                "roleId": {"type": "integer", "minimum": 0},
                "roleName": {"type": "string", "minLength": 2, "maxLength": 100},
                "isActive": {"type": "integer", "enum": [0, 1]},
                "roleIconId": {"type": "integer", "minimum": 0},
            },
        },
    ),
    McpToolSpec(
        name="update_his_user",
        title="Update HIS User Profile (Requires Confirmation)",
        description="Propose updating an existing HIS user's First Name, User Name, Email, Contact, Gender, DOB, or Status in User Master.",
        module="Admin & User Authorization",
        kind="write",
        risk="high",
        required_routes=("user-master",),
        requires_admin=True,
        keywords=("edit user", "update user", "rename user", "change user name", "modify user", "user master"),
        input_schema={
            "type": "object",
            "additionalProperties": False,
            "required": ["userId", "password"],
            "properties": {
                "userId": {"type": "integer", "minimum": 1},
                "firstName": {"type": "string", "maxLength": 100},
                "middleName": {"type": "string", "maxLength": 100},
                "lastName": {"type": "string", "maxLength": 100},
                "userName": {"type": "string", "maxLength": 50},
                "email": {"type": "string", "maxLength": 100},
                "contact": {"type": "string", "pattern": "^\\d{10}$"},
                "dob": {"type": "string", "maxLength": 20},
                "gender": {"type": "string", "enum": ["Male", "Female", "Other"]},
                "isActive": {"type": "integer", "enum": [0, 1]},
                "password": {"type": "string", "minLength": 6, "maxLength": 32},
            },
        },
    ),
    McpToolSpec(
        name="update_user_status",
        title="Activate / Deactivate HIS User (Requires Confirmation)",
        description="Propose toggling Active (1) or Inactive (0) status for an existing HIS user in User Master.",
        module="Admin & User Authorization",
        kind="write",
        risk="high",
        required_routes=("user-master",),
        requires_admin=True,
        keywords=("activate user", "deactivate user", "user status", "active", "inactive", "enable user", "disable user"),
        input_schema={
            "type": "object",
            "additionalProperties": False,
            "required": ["userId", "isActive"],
            "properties": {
                "userId": {"type": "integer", "minimum": 1},
                "userName": {"type": "string", "maxLength": 50},
                "isActive": {"type": "integer", "enum": [0, 1]},
            },
        },
    ),
    McpToolSpec(
        name="register_his_patient",
        title="Register New HIS Patient (Requires Confirmation)",
        description="Propose creating a new patient record in Patient Registration (/api/Patient/createUpdatePatientMaster). Requires explicit user confirmation.",
        module="Patient Access & OPD",
        kind="write",
        risk="high",
        required_routes=("patient-registration",),
        keywords=("register patient", "add new patient", "new patient", "patient", "paitient", "uhid", "patient registration"),
        input_schema={
            "type": "object",
            "additionalProperties": False,
            "required": ["Title", "FirstName", "Gender", "SelfContactNumber", "AgeYears"],
            "properties": {
                "Title": {"type": "string", "maxLength": 20},
                "FirstName": {"type": "string", "minLength": 1, "maxLength": 100},
                "MiddleName": {"type": "string", "maxLength": 100},
                "LastName": {"type": "string", "maxLength": 100},
                "AgeYears": {"type": "integer", "minimum": 0, "maximum": 130},
                "AgeMonths": {"type": "integer", "minimum": 0, "maximum": 11},
                "AgeDays": {"type": "integer", "minimum": 0, "maximum": 31},
                "Dob": {"type": "string", "maxLength": 20},
                "Gender": {"type": "string", "enum": ["Male", "Female", "Other"]},
                "MaritalStatus": {"type": "string", "maxLength": 50},
                "Relation": {"type": "string", "maxLength": 50},
                "RelativeName": {"type": "string", "maxLength": 120},
                "IdProofName": {"type": "string", "maxLength": 80},
                "IdProofNumber": {"type": "string", "maxLength": 60},
                "SelfContactNumber": {"type": "string", "pattern": "^\\d{10}$"},
                "Email": {"type": "string", "maxLength": 100},
                "Address": {"type": "string", "maxLength": 300},
                "Pincode": {"type": "string", "pattern": "^\\d{6}$"},
                # Location, insurance and corporate are names from the HIS masters; the server resolves them to IDs.
                # Leave one empty (or "default") for the branch default shown on Patient Registration.
                "Country": {"type": "string", "maxLength": 80},
                "State": {"type": "string", "maxLength": 80, "description": "HIS state name, or 'default'"},
                "District": {"type": "string", "maxLength": 80, "description": "HIS district name, or 'default'"},
                "City": {"type": "string", "maxLength": 80, "description": "HIS city name, or 'default'"},
                "InsuranceCompany": {"type": "string", "maxLength": 120},
                "Corporate": {"type": "string", "maxLength": 120},
                "CountryId": {"type": "integer", "minimum": 0},
                "StateId": {"type": "integer", "minimum": 0},
                "DistrictId": {"type": "integer", "minimum": 0},
                "CityId": {"type": "integer", "minimum": 0},
                "InsuranceCompanyId": {"type": "integer", "minimum": 0},
                "CorporateId": {"type": "integer", "minimum": 0},
            },
        },
    ),
    McpToolSpec(
        name="get_vendors",
        title="Medical Vendor Master: List / Search / View Vendors",
        description="List or search Medical Vendor Master vendors, or get one vendor's details.",
        module="Pharmacy & Store",
        kind="read",
        risk="low",
        required_routes=(VENDOR_ROUTE,),
        keywords=("vendor", "vendors", "supplier", "vendor list", "vendor details", "gstin", "drug licence"),
        input_schema={
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "search": {"type": "string", "maxLength": 100},
                "vendor_id": {"type": "integer", "minimum": 1},
                "is_active": {"type": "integer", "enum": [0, 1]},
            },
        },
    ),
    McpToolSpec(
        name="create_update_vendor",
        title="Add / Edit Medical Vendor (Requires Confirmation)",
        description=("Propose a new vendor (needs contactNo, dlno, gstinNo) or, with vendorId, only the fields to "
                     "change."),
        module="Pharmacy & Store",
        kind="write",
        risk="medium",
        required_routes=(VENDOR_ROUTE,),
        keywords=("add vendor", "new vendor", "edit vendor", "update vendor", "change vendor", "vendor contact",
                  "vendor gst", "credit days"),
        input_schema={
            "type": "object",
            "additionalProperties": False,
            "required": ["vendorName"],
            "properties": {
                "vendorId": {"type": "integer", "minimum": 0},
                "vendorName": {"type": "string", "minLength": 2, "maxLength": 256},
                "contactNo": {"type": "string", "pattern": r"^\d{10}$"},
                "email": {"type": "string", "maxLength": 100, "pattern": r"^$|^[^@\s]+@[^@\s]+\.[^@\s]+$"},
                "dlno": {"type": "string", "minLength": 1, "maxLength": 100},
                "gstinNo": {"type": "string", "pattern": r"^\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]$"},
                "address": {"type": "string", "maxLength": 200},
                "pincode": {"type": "integer", "minimum": 100000, "maximum": 999999},
                "creditDays": {"type": "integer", "minimum": 0, "maximum": 365},
            },
        },
    ),
    McpToolSpec(
        name="set_vendor_status",
        title="Activate / Deactivate Medical Vendor (Requires Confirmation)",
        description="Propose a vendor Active (1) or Inactive (0). HIS has no vendor delete: delete means Inactive.",
        module="Pharmacy & Store",
        kind="write",
        risk="medium",
        required_routes=(VENDOR_ROUTE,),
        keywords=("delete vendor", "remove vendor", "deactivate vendor", "activate vendor", "vendor status",
                  "inactive vendor"),
        input_schema={
            "type": "object",
            "additionalProperties": False,
            "required": ["vendorId", "isActive"],
            "properties": {
                "vendorId": {"type": "integer", "minimum": 1},
                "vendorName": {"type": "string", "maxLength": 256},
                "isActive": {"type": "integer", "enum": [0, 1]},
            },
        },
    ),
)


SCREEN_GUIDE_TOOL = McpToolSpec(
    name="get_screen_guide",
    title="HIS Screen Guide (Fields, Buttons, Rules)",
    description="Explain an HIS screen the user can open: its purpose, fields, buttons, each field's validation "
                "messages, and where it sits in end-to-end processes (previous and next step). Use it to train "
                "staff, explain a field or a save error, or suggest what to do next. Pass the screen route, e.g. "
                "'patient-registration'.",
    module="Training & Guidance",
    kind="read",
    risk="low",
    required_routes=(),
    keywords=("screen", "field", "fields", "button", "how to use", "kaise", "explain", "training", "form", "page"),
    input_schema={
        "type": "object",
        "additionalProperties": False,
        "required": ["route"],
        "properties": {"route": {"type": "string", "minLength": 2, "maxLength": 100}},
    },
)

DOMAIN_SPECS: dict[str, DomainTool] = {tool.name: tool for tool in DOMAIN_TOOLS}


def _domain_spec(tool: DomainTool) -> McpToolSpec:
    return McpToolSpec(
        name=tool.name, title=tool.title, description=tool.description, module=tool.module, kind="read", risk="low",
        required_routes=tool.all_routes(), keywords=tool.keywords, input_schema=tool.input_schema,
    )


def _load_screen_guides() -> dict[str, dict[str, Any]]:
    """Route -> UI guide (fields, buttons, rules, summary) from the platform knowledge catalog."""
    try:
        raw = json.loads(Path(KNOWLEDGE_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    guides: dict[str, dict[str, Any]] = {}
    for screen in raw.get("screens") or []:
        if not isinstance(screen, dict):
            continue
        route = str(screen.get("route") or "").strip().strip("/")
        if not route or route in guides:
            continue
        guides[route] = {
            "route": route,
            "title": str(screen.get("title") or route),
            "module": str(screen.get("module") or "HIS Platform"),
            "summary": str(screen.get("summary_en") or ""),
            "summaryHinglish": str(screen.get("summary_hinglish") or ""),
            "fields": [str(f) for f in (screen.get("fields") or [])[:40]],
            "actions": (screen.get("actions") or [])[:20],
            "validations": [str(v) for v in (screen.get("validations") or [])[:20]],
            # Field -> its save-blocking messages, from the yup schema the screen imports.
            "rules": [
                {"field": str(r.get("field") or ""), "messages": [str(m) for m in (r.get("messages") or [])[:6]]}
                for r in (screen.get("rules") or [])[:30] if isinstance(r, dict)
            ],
            "calculations": (screen.get("calculations") or [])[:10],
        }
    return guides


class ToolCallEnvelope(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str
    arguments: dict[str, Any] = {}


class EnterpriseMcpRegistry:
    """RBAC-aware MCP tool catalog, dynamic shortlist selector, and safe executor."""

    def __init__(self, adapter: HisPlatformAdapter, rag: Any = None):
        self.adapter = adapter
        self.rag = rag
        specs = [*TOOL_SPECS, *(_domain_spec(tool) for tool in DOMAIN_TOOLS), SCREEN_GUIDE_TOOL]
        self._specs: dict[str, McpToolSpec] = {spec.name: spec for spec in specs}
        self._screen_guides: dict[str, dict[str, Any]] = _load_screen_guides()
        self._disabled_tools: set[str] = set()
        # Default for branches without an explicit admin decision; per-branch decisions override it.
        self.writes_enabled: bool = True
        self._branch_writes: dict[int, bool] = {}

    @property
    def screen_guides(self) -> Mapping[str, dict[str, Any]]:
        """Route -> screen guide from the platform catalog (read-only view for training)."""
        return self._screen_guides

    def get_spec(self, tool_name: str) -> McpToolSpec | None:
        return self._specs.get(tool_name)

    def set_tool_enabled(self, tool_name: str, enabled: bool) -> bool:
        if tool_name not in self._specs:
            return False
        if enabled:
            self._disabled_tools.discard(tool_name)
        else:
            self._disabled_tools.add(tool_name)
        return True

    def writes_allowed(self, branch_id: int) -> bool:
        return self._branch_writes.get(branch_id, self.writes_enabled)

    def set_branch_writes(self, branch_id: int, enabled: bool) -> None:
        self._branch_writes[branch_id] = enabled

    def all_specs_status(self, branch_id: int | None = None) -> list[dict[str, Any]]:
        writes = self.writes_enabled if branch_id is None else self.writes_allowed(branch_id)
        return [
            {
                "name": s.name,
                "title": s.title,
                "module": s.module,
                "kind": s.kind,
                "risk": s.risk,
                "required_routes": list(s.required_routes),
                "enabled": s.name not in self._disabled_tools and (s.kind != "write" or writes),
            }
            for s in self._specs.values()
        ]

    def is_permitted(self, spec: McpToolSpec, scope: ResolvedScope) -> bool:
        if spec.name in self._disabled_tools:
            return False
        if spec.kind == "write" and not self.writes_allowed(scope.branch_id):
            return False
        if spec.requires_admin and not scope.is_admin:
            return False
        if spec.requires_chat_capability and not scope.can_use_chat:
            return False
        return not (spec.required_routes and not scope.has_any_route(spec.required_routes))

    def permitted_tools(self, scope: ResolvedScope) -> list[McpToolSpec]:
        return [spec for spec in self._specs.values() if self.is_permitted(spec, scope)]

    def select_tools_for_query(self, query: str, scope: ResolvedScope, *, max_tools: int = 6) -> list[McpToolSpec]:
        """Dynamic tool retrieval: shortlist only permitted tools relevant to the query."""
        q_words = set(re.findall(r"[a-z0-9]+", query.casefold()))
        scored: list[tuple[float, McpToolSpec]] = []
        for spec in self.permitted_tools(scope):
            kw_words = set(" ".join(spec.keywords).casefold().split())
            desc_words = set(re.findall(r"[a-z0-9]+", f"{spec.title} {spec.description}".casefold()))
            hit_kw = len(q_words & kw_words)
            hit_desc = len(q_words & desc_words)
            phrase_hit = sum(1 for kw in spec.keywords if kw in query.casefold())
            score = phrase_hit * 3.0 + hit_kw * 2.0 + hit_desc * 0.5
            if score > 0:
                scored.append((score, spec))
        scored.sort(key=lambda item: item[0], reverse=True)
        return [item[1] for item in scored[:max_tools]]

    @timed("approval.prepare")
    async def prepare_write(self, tool_name: str, arguments: dict[str, Any], scope: ResolvedScope) -> dict[str, Any]:
        """Resolve master-data names in a write proposal to HIS IDs before it is shown for confirmation.

        Raises FieldChoiceError when a name is missing, unknown or ambiguous, so the agent can ask the user.
        """
        if tool_name == "register_his_patient":
            return arguments | await self.adapter.resolve_patient_location(scope, arguments)
        return arguments

    async def execute_read_or_calc(
        self, tool_name: str, arguments: dict[str, Any], scope: ResolvedScope,
    ) -> dict[str, Any]:
        spec = self._specs.get(tool_name)
        stage = "computation.calculate" if tool_name == "calculate_his_values" else "tool.read"
        with operation(stage, tool=spec.name if spec else "unknown") as row:
            result = await self._read_or_calc(tool_name, arguments, scope)
            if not result.get("ok"):
                row["status"] = "error"
                code = result.get("error")
                row["error"] = code if code in ("UNKNOWN_TOOL", "TOOL_ACCESS_DENIED", "INVALID_TOOL_ARGUMENTS",
                                               "APPROVAL_REQUIRED", "HIS_UNAVAILABLE", "HIS_TOOL_UNAVAILABLE",
                                               "INVALID_ARGUMENTS", "SCREEN_GUIDE_NOT_FOUND") else "TOOL_FAILED"
            return result

    async def _read_or_calc(
        self,
        tool_name: str,
        arguments: dict[str, Any],
        scope: ResolvedScope,
    ) -> dict[str, Any]:
        spec = self._specs.get(tool_name)
        if spec is None:
            return {"ok": False, "error": "UNKNOWN_TOOL"}
        if not self.is_permitted(spec, scope):
            return {"ok": False, "error": "TOOL_ACCESS_DENIED"}
        try:
            arguments = validate_arguments(spec.input_schema, arguments)
        except ToolArgumentError as exc:
            return {"ok": False, "error": "INVALID_TOOL_ARGUMENTS", "tool": spec.name, "detail": str(exc)}
        if spec.kind == "write":
            return {
                "ok": False,
                "error": "APPROVAL_REQUIRED",
                "requires_confirmation": True,
                "tool": spec.name,
                "risk": spec.risk,
                "arguments": arguments,
            }
        try:
            if tool_name == "check_my_access":
                data = await self.adapter.check_my_access(scope, str(arguments.get("feature_name", "")))
            elif tool_name == "get_dashboard_summary":
                data = await self.adapter.get_dashboard_summary(scope)
            elif tool_name == "search_patients":
                data = await self.adapter.search_patients(
                    scope,
                    uhid=arguments.get("uhid"),
                    first_name=arguments.get("first_name"),
                    contact_number=arguments.get("contact_number"),
                )
            elif tool_name == "get_doctors":
                data = await self.adapter.get_doctors(scope, department_id=arguments.get("department_id"))
            elif tool_name == "get_doctor_slots":
                data = await self.adapter.get_doctor_slots(
                    scope,
                    doctor_id=int(arguments["doctor_id"]),
                    appointment_date=str(arguments["appointment_date"]),
                )
            elif tool_name == "get_ipd_beds_and_admissions":
                data = await self.adapter.get_ipd_beds_and_admissions(
                    scope,
                    type_id=int(arguments.get("type_id", 1)),
                    search_text=arguments.get("search_text"),
                )
            elif tool_name == "get_pharmacy_stock_and_expiry":
                data = await self.adapter.get_pharmacy_stock_and_expiry(
                    scope,
                    search=str(arguments.get("search") or ""),
                    expiring_within_days=arguments.get("expiring_within_days"),
                )
            elif tool_name == "get_procurement_summary":
                data = await self.adapter.get_procurement_summary(scope, kind=str(arguments.get("kind") or "po"))
            elif tool_name == "get_lab_tat_summary":
                data = await self.adapter.get_lab_tat_summary(scope, period=str(arguments.get("period") or "30d"))
            elif tool_name == "get_billing_and_dues":
                data = await self.adapter.get_billing_and_dues(
                    scope,
                    visit_no=arguments.get("visit_no"),
                    patient_id=arguments.get("patient_id"),
                )
            elif tool_name == "get_staff_chat_overview":
                data = await self.adapter.get_staff_chat_overview(scope)
            elif tool_name == "get_master_lookup":
                data = await self.adapter.get_master_lookup(
                    scope,
                    kind=str(arguments["kind"]),
                    query=str(arguments.get("query") or ""),
                )
            elif tool_name == "get_vendors":
                vendor_id, is_active = arguments.get("vendor_id"), arguments.get("is_active")
                data = await self.adapter.get_vendors(
                    scope, search=str(arguments.get("search") or ""),
                    vendor_id=int(vendor_id) if vendor_id is not None else None,
                    is_active=int(is_active) if is_active is not None else None,
                )
            elif tool_name == "calculate_his_values":
                data = self.adapter.calculate_his_values(
                    formula_type=str(arguments["formula_type"]),
                    params=dict(arguments.get("params") or {}),
                )
            elif tool_name == "list_roles_and_users":
                data = await self.adapter.list_admin_masters(scope, search=str(arguments.get("search") or ""))
            elif tool_name in DOMAIN_SPECS:
                data = await run_domain_tool(DOMAIN_SPECS[tool_name], arguments, scope, self.adapter)
            elif tool_name == SCREEN_GUIDE_TOOL.name:
                route = str(arguments["route"]).strip().strip("/")
                if route not in scope.authorized_routes:
                    return {"ok": False, "error": "TOOL_ACCESS_DENIED"}
                guide = self._screen_guides.get(route)
                if guide is None:
                    return {"ok": False, "error": "SCREEN_GUIDE_NOT_FOUND", "route": route}
                course = training.course_for(route, scope.authorized_routes, self._screen_guides) or {}
                # Where the screen sits in each end-to-end process (locked stages have no route).
                data = guide | {"menuLabel": scope.authorized_routes[route].label,
                                "processes": course.get("processes", [])}
            else:
                return {"ok": False, "error": "TOOL_NOT_IMPLEMENTED"}
            return {"ok": True, "tool": tool_name, "data": data}
        except HisAuthError as exc:
            return {"ok": False, "error": exc.code}
        except (ValueError, KeyError, TypeError) as exc:
            return {"ok": False, "error": "INVALID_ARGUMENTS", "detail": str(exc)}
        except (httpx.HTTPError, TimeoutError):
            return {"ok": False, "error": "HIS_TOOL_UNAVAILABLE"}

    async def handle_mcp_rpc(self, payload: dict[str, Any], scope: ResolvedScope) -> dict[str, Any]:
        """Handle standard JSON-RPC 2.0 MCP requests (initialize, tools/list, tools/call)."""
        req_id = payload.get("id")
        method = payload.get("method")
        params = payload.get("params") or {}
        if method == "initialize":
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "protocolVersion": "2025-11-25",
                    "capabilities": {"tools": {"listChanged": False}},
                    "serverInfo": {"name": "HIS Enterprise MCP Server", "version": "1.0.0"},
                },
            }
        if method == "tools/list":
            tools = [
                {
                    "name": s.name,
                    "description": s.description,
                    "inputSchema": s.input_schema,
                    "annotations": {"readOnlyHint": s.kind != "write", "idempotentHint": s.kind != "write"},
                }
                for s in self.permitted_tools(scope)
            ]
            return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": tools}}
        if method == "tools/call":
            try:
                call = ToolCallEnvelope.model_validate(params)
            except ValidationError:
                return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32602, "message": "Invalid tool call params"}}
            outcome = await self.execute_read_or_calc(call.name, call.arguments, scope)
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "isError": not outcome.get("ok", False),
                    "content": [{"type": "text", "text": json.dumps(outcome, ensure_ascii=False)}],
                    "structuredContent": outcome,
                },
            }
        return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": "Method not found"}}
