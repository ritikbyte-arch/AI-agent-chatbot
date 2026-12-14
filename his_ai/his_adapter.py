"""Authoritative HIS API adapter with per-request RBAC, route, and scope enforcement."""

from __future__ import annotations

import asyncio
import difflib
import inspect
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any

import httpx

from .knowledge.calculators import (
    calculate_age_from_dob,
    calculate_billing_line,
    calculate_dob_from_age,
    calculate_grn_line,
    evaluate_lab_formula,
)

# Parameter names each calculator takes. A wrong name is reported with this list so the model can correct its call.
_CALC_PARAMS: dict[str, tuple[frozenset[str], frozenset[str]]] = {
    formula: (frozenset(p.name for p in inspect.signature(fn).parameters.values() if p.default is p.empty),
              frozenset(inspect.signature(fn).parameters))
    for formula, fn in (("grn_line", calculate_grn_line), ("billing_line", calculate_billing_line),
                        ("dob_from_age", calculate_dob_from_age))
} | {
    "age_from_dob": (frozenset({"dob"}), frozenset({"dob"})),
    "lab_formula": (frozenset({"expression"}),
                    frozenset({"expression", "observations", "age_years", "age_months", "age_days"})),
}


def _check_params(formula_type: str, params: dict[str, Any]) -> None:
    if formula_type not in _CALC_PARAMS:
        raise ValueError(f"Unsupported formula_type '{formula_type}'. Use one of: {', '.join(sorted(_CALC_PARAMS))}.")
    required, accepted = _CALC_PARAMS[formula_type]
    unknown, missing = sorted(set(params) - accepted), sorted(required - set(params))
    if unknown or missing:
        raise ValueError(f"{formula_type} needs {', '.join(sorted(required))}; accepts {', '.join(sorted(accepted))}."
                         + (f" Unknown: {', '.join(unknown)}." if unknown else "")
                         + (f" Missing: {', '.join(missing)}." if missing else ""))


_MENU_ROUTE = re.compile(r"[a-z0-9-]+(?:/[a-z0-9-]+)*")
_MENU_LABEL = re.compile(r"[\w .(),&+\-]{1,100}")


@dataclass(frozen=True)
class MenuPage:
    """One screen in the user's HIS menu (route key, title and menu group)."""

    route: str
    title: str
    group: str = ""

    @property
    def label(self) -> str:
        return f"{self.group} / {self.title}" if self.group else self.title


def _menu_label(value: object) -> str:
    return value.strip() if isinstance(value, str) and _MENU_LABEL.fullmatch(value.strip()) else ""


def read_menu(data: dict, rows: list) -> dict[str, MenuPage]:
    """Authorized screens from HIS getUserTabAndSubMenuMapping. Malformed rows are skipped, never trusted."""
    tabs = data.get("tabs")
    groups: dict[int, str] = {}
    for tab in tabs if isinstance(tabs, list) else ():
        if isinstance(tab, dict) and type(tab.get("tabId")) is int:
            groups[tab["tabId"]] = _menu_label(tab.get("tabName"))
    pages = {"dashboard": MenuPage("dashboard", "Dashboard")}
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("url"), str):
            continue
        route = row["url"].strip().removeprefix("/").removesuffix("/").casefold()
        if _MENU_ROUTE.fullmatch(route) is None or len(route) > 128:
            continue
        group = groups.get(row["tabId"], "") if type(row.get("tabId")) is int else ""
        title = _menu_label(row.get("subMenuName")) or route.replace("-", " ").title()
        pages.setdefault(route, MenuPage(route, title, group))
    return pages

# Query parameters that select tenant, branch, role or acting identity. Only the verified scope may set them.
SERVER_SCOPE_PARAMS = frozenset({
    "branchid", "roleid", "hospitalid", "hospid", "tenantid", "userid", "loginuserid", "createdby", "updatedby",
    "storeid", "companyid", "orgid", "organizationid",
})


# Response keys that must never reach the model or the client.
# Field names in HIS look like "approverPassword", "accessToken" or "otp"; "tokenNo" (OPD queue) and "saltName" (drug salt) are kept.
SENSITIVE_KEY_RE = re.compile(
    r"password|passwd|secret|jwt|(?:access|refresh|auth|bearer|api)_?token|^token$|^otp|otp$", re.IGNORECASE
)
MAX_ROWS = 25
MAX_DEPTH = 3


def _safe_value(value: Any, depth: int = 0) -> Any:
    """Drop sensitive keys and bound nesting and list size of a HIS response value."""
    if isinstance(value, dict):
        if depth >= MAX_DEPTH:
            return None
        return {str(k): _safe_value(v, depth + 1) for k, v in value.items() if not SENSITIVE_KEY_RE.search(str(k))}
    if isinstance(value, list):
        if depth >= MAX_DEPTH:
            return None
        return [_safe_value(v, depth + 1) for v in value[:MAX_ROWS]]
    return value


MAX_BATCH_ITEM_IDS = 200  # limit of /Store/getSaleItemBatches (StoreController.GetSaleItemBatches)
# HIS item search (S_SearchItemForSale) took ~25 s per term on 2026-12-09; the searches run in parallel.
PHARMACY_SEARCH_TIMEOUT_S = 35.0
IPD_STATUS_ADMITTED = 1  # /Patient/searchIPDPatient statusId: 1 admitted, 2 discharged (checked live 2026-12-09)
IPD_SEARCH_ROW_CAP = 100  # S_SearchIPDPatient returns at most 100 rows


def _field(row: dict[str, Any], name: str) -> Any:
    """A HIS column by name: some endpoints send PascalCase (`PatientName`), others camelCase (`patientName`)."""
    if name in row:
        return row[name]
    lowered = name[0].lower() + name[1:]
    return row.get(lowered, row.get(name.lower()))


class HisAuthError(Exception):
    def __init__(self, status: int, code: str, detail: str = ""):
        super().__init__(detail or code)
        self.status = status
        self.code = code


class FieldChoiceError(ValueError):
    """A form value that must be chosen from an HIS master list (missing, unknown or ambiguous)."""

    def __init__(self, field_name: str, message: str, options: list[str]):
        super().__init__(message)
        self.field = field_name
        self.message = message
        self.options = options


_DEFAULT_WORDS = frozenset({"default", "branch default", "use default", "use branch default", "same as branch"})


def _norm_name(value: str) -> str:
    return re.sub(r"[^a-z0-9]", "", value.casefold())


def match_option(value: str, items: list[tuple[int, str]]) -> tuple[tuple[int, str] | None, list[str]]:
    """Match a typed name to one master row: exact, then a unique prefix/substring, then a near-certain typo.

    Returns (match, candidates). With no single match, candidates holds up to six plausible names to offer.
    """
    target = _norm_name(value)
    if not target:
        return None, []
    exact = [item for item in items if _norm_name(item[1]) == target]
    if len(exact) == 1:
        return exact[0], []
    prefix = [item for item in items if _norm_name(item[1]).startswith(target)]
    if len(prefix) == 1:
        return prefix[0], []
    contains = [item for item in items if target in _norm_name(item[1])]
    if not prefix and len(contains) == 1:
        return contains[0], []
    candidates = [name for _, name in (prefix or contains or exact)]
    if not candidates:
        names = {_norm_name(name): name for _, name in items}
        close = difflib.get_close_matches(target, list(names), n=6, cutoff=0.72)
        if close and difflib.SequenceMatcher(None, target, close[0]).ratio() >= 0.86 and (
                len(close) == 1 or difflib.SequenceMatcher(None, target, close[1]).ratio() < 0.86):
            return next(item for item in items if _norm_name(item[1]) == close[0]), []
        candidates = [names[c] for c in close]
    return None, candidates[:6]


def _words(text: str) -> str:
    """Lower-case words joined by single spaces; route punctuation (``-``, ``/``, ``_``) becomes a space."""
    return " ".join(re.findall(r"[^\W_]+", text.casefold()))


# ---------------- Medical Vendor Master ----------------
VENDOR_ROUTE = "vendor-master"
_MAX_VENDORS_SHOWN = 25
# The fields staff work with on Vendor Master; audit columns and verification flags stay out of the answer.
_VENDOR_SHOWN_FIELDS = ("vendorId", "vendorName", "type", "contactNo", "email", "dlno", "gstinNo", "creditDays",
                        "pincode", "mappingBranch")
# CreateUpdateVendorMasterRequest (HisWebApi/DTO/StoreDTO.cs): a save always sends the whole record.
_VENDOR_SAVE_FIELDS = ("vendorId", "typeId", "type", "vendorName", "contactNo", "email", "dlno", "gstinNo", "address",
                       "countryId", "stateId", "districtId", "cityId", "mappingBranch", "isActive", "pincode",
                       "creditDays")
VENDOR_EDITABLE_FIELDS = ("vendorName", "contactNo", "email", "dlno", "gstinNo", "address", "pincode", "creditDays",
                          "isActive")
_VENDOR_REQUIRED_NEW = ("vendorName", "contactNo", "dlno", "gstinNo")
# New vendors from this assistant are Medical vendors, as on the Medical Vendor Master screen (TypeId 1).
_MEDICAL_VENDOR_TYPE = (1, "Medical")


def compact_vendor(row: dict[str, Any]) -> dict[str, Any]:
    vendor = {key: row.get(key) for key in _VENDOR_SHOWN_FIELDS}
    # HIS joins empty location parts too ("Test address , , , ,"): keep only the parts that say something.
    full = str(row.get("fullAddress") or row.get("address") or "")
    vendor["address"] = ", ".join(part.strip() for part in full.split(",") if part.strip())
    vendor["status"] = "Active" if _truthy(row.get("isActive")) else "Inactive"
    return vendor


def _vendor_matches(row: dict[str, Any], search: str) -> bool:
    """Every word of the search starts a word of the vendor name ("srp pharma" finds "SRP Pharma Distributors")."""
    name_words = _words(str(row.get("vendorName") or "")).split()
    return all(any(word.startswith(part) for word in name_words) for part in _words(search).split())


_MAX_SLOTS_SHOWN = 40
_ISO_DAY = re.compile(r"(\d{4}-\d{2}-\d{2})")
_DMY_DAY = re.compile(r"(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})")


def _truthy(value: Any) -> bool:
    return str(value).strip().casefold() in {"1", "true", "yes"}


def _slot_day(slot: dict[str, Any]) -> str | None:
    """The slot's date as YYYY-MM-DD from SlotStartDateTime or AppointmentDate; None when neither can be read."""
    for raw in (slot.get("SlotStartDateTime"), slot.get("AppointmentDate")):
        text = str(raw or "")
        if m := _ISO_DAY.search(text):
            return m.group(1)
        if m := _DMY_DAY.search(text):
            return f"{m.group(3)}-{int(m.group(2)):02d}-{int(m.group(1)):02d}"
    return None


@dataclass(frozen=True)
class ResolvedScope:
    branch_id: int
    role_id: int
    token: str
    authorized_routes: dict[str, MenuPage]
    user_roles: list[dict[str, Any]] = field(default_factory=list)
    access_rights: dict[str, Any] = field(default_factory=dict)
    can_use_chat: bool = False
    is_admin: bool = False
    staff_chat_in_menu: bool = False

    def has_any_route(self, routes: tuple[str, ...] | set[str] | frozenset[str]) -> bool:
        return any(route in self.authorized_routes for route in routes)


class HisPlatformAdapter:
    """Connects the AI agent to HisWebApi (backed by SQL Server GWT_HIS_API) using the caller's HIS JWT."""

    def __init__(self, his_port: int, transport: httpx.AsyncBaseTransport | None = None):
        self.base_url = f"http://127.0.0.1:{his_port}/api"
        self.transport = transport

    def _client(self, timeout: float = 15.0) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            transport=self.transport,
            trust_env=False,
            follow_redirects=False,
            timeout=timeout,
        )

    async def _get(
        self,
        client: httpx.AsyncClient,
        path: str,
        token: str,
        params: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        resp = await client.get(
            f"{self.base_url}{path}",
            params={k: v for k, v in (params or {}).items() if v is not None},
            headers={"Authorization": token},
        )
        if resp.status_code == 401:
            raise HisAuthError(401, "HIS_SESSION_REQUIRED")
        if resp.status_code == 403:
            raise HisAuthError(403, "HIS_ACCESS_DENIED")
        if resp.status_code == 404:
            return {"result": False, "data": None, "message": "Not found"}
        resp.raise_for_status()
        payload = resp.json()
        if not isinstance(payload, dict):
            raise TypeError("Unexpected HIS response format")
        return payload

    async def _post(
        self,
        client: httpx.AsyncClient,
        path: str,
        token: str,
        *,
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        resp = await client.post(
            f"{self.base_url}{path}",
            params={k: v for k, v in (params or {}).items() if v is not None},
            json=json_body,
            headers={"Authorization": token},
        )
        if resp.status_code == 401:
            raise HisAuthError(401, "HIS_SESSION_REQUIRED")
        if resp.status_code == 403:
            raise HisAuthError(403, "HIS_ACCESS_DENIED")
        resp.raise_for_status()
        payload = resp.json()
        if not isinstance(payload, dict):
            raise TypeError("Unexpected HIS response format")
        return payload

    async def _optional_get(
        self,
        client: httpx.AsyncClient,
        path: str,
        token: str,
        params: dict[str, Any],
    ) -> dict[str, Any] | None:
        try:
            return await self._get(client, path, token, params)
        except (httpx.HTTPError, HisAuthError):
            return None

    async def revalidate_session(self, branch_id: int, role_id: int, token: str) -> list[dict[str, Any]]:
        """Verify the caller's HIS token and assigned role are still active."""
        async with self._client() as client, asyncio.timeout(20):
            roles_resp = await self._get(client, "/User/getUserRoles", token, {"branchId": branch_id})
        roles_data = roles_resp.get("data")
        if roles_resp.get("result") is not True or not isinstance(roles_data, list):
            raise HisAuthError(403, "HIS_ROLE_REQUIRED")
        if not any(
            isinstance(role, dict) and type(role.get("roleId")) is int and role["roleId"] == role_id
            for role in roles_data
        ):
            raise HisAuthError(403, "HIS_ROLE_REQUIRED")
        return [r for r in roles_data if isinstance(r, dict)]

    async def ai_chat_read_position(self, scope: ResolvedScope, conversation_id: str) -> tuple[int, int]:
        params = {"branchId": scope.branch_id, "roleId": scope.role_id, "conversationId": conversation_id}
        async with self._client(timeout=4) as client:
            response = await self._get(client, "/Chat/getAiChatReadPosition", scope.token, params)
        if response.get("result") is not True:
            raise HisAuthError(404, "CHAT_CONVERSATION_UNAVAILABLE")
        data = response.get("data")
        if not isinstance(data, dict) or set(data) != {"viewerLastReadSequence", "latestSequence"}:
            raise ValueError("The HIS read position projection is invalid.")
        viewer, latest = data["viewerLastReadSequence"], data["latestSequence"]
        if any(type(value) is not int or not 0 <= value <= 9007199254740991 for value in (viewer, latest)):
            raise ValueError("The HIS read position sequence is invalid.")
        return viewer, latest

    async def apply_ai_chat_read_position(self, scope: ResolvedScope, conversation_id: str, through: int) -> bool:
        params = {"branchId": scope.branch_id, "roleId": scope.role_id, "conversationId": conversation_id}
        async with self._client(timeout=4) as client:
            result = await self._post(client, "/Chat/updateAiChatReadPosition", scope.token, params=params,
                                      json_body={"throughSequence": through})
        data = result.get("data")
        if result.get("result") is not True or not isinstance(data, dict) or data.keys() != {"viewerLastReadSequence"}:
            return False
        return type(position := data["viewerLastReadSequence"]) is int and through <= position <= 9007199254740991

    async def resolve_scope(self, branch_id: int, role_id: int, token: str) -> ResolvedScope:
        async with self._client() as client, asyncio.timeout(20):
            roles_resp = await self._get(client, "/User/getUserRoles", token, {"branchId": branch_id})
            roles_data = roles_resp.get("data")
            if roles_resp.get("result") is not True or not isinstance(roles_data, list):
                raise HisAuthError(403, "HIS_ROLE_REQUIRED")
            if not any(
                isinstance(role, dict) and type(role.get("roleId")) is int and role["roleId"] == role_id
                for role in roles_data
            ):
                raise HisAuthError(403, "HIS_ROLE_REQUIRED")

            params = {"branchId": branch_id, "roleId": role_id}
            menu_resp = await self._get(client, "/User/getUserTabAndSubMenuMapping", token, params)
            data = menu_resp.get("data")
            if menu_resp.get("result") is not True or not isinstance(data, dict) or not isinstance(data.get("subMenus"), list):
                raise HisAuthError(503, "HIS_MENU_UNAVAILABLE")
            allowed = read_menu(data, data["subMenus"])
            staff_chat_in_menu = "staff-chat" in allowed
            can_use_chat = False
            if staff_chat_in_menu:
                try:
                    chat_resp = await self._get(client, "/Chat/getChatCapabilities", token, params)
                except HisAuthError as exc:
                    if exc.status != 403:
                        raise
                    chat_resp = None
                cdata = chat_resp.get("data") if chat_resp else None
                can_use_chat = bool(
                    chat_resp
                    and chat_resp.get("result") is True
                    and isinstance(cdata, dict)
                    and cdata.keys() == {"canUseChat"}
                    and cdata.get("canUseChat") is True
                )
                if not can_use_chat:
                    allowed.pop("staff-chat", None)

            valid_roles = [r for r in roles_data if isinstance(r, dict)]
            # AI administration follows the HIS permission to grant rights (User Authorization screen).
            # Role names and user-maintenance screens are not authority to manage AI tools or audit data.
            is_admin = "user-authorization" in allowed
            return ResolvedScope(
                branch_id=branch_id,
                role_id=role_id,
                token=token,
                authorized_routes=allowed,
                user_roles=valid_roles or [{"roleId": role_id}],
                can_use_chat=can_use_chat,
                is_admin=is_admin,
                staff_chat_in_menu=staff_chat_in_menu,
            )

    # ---------------- Read & Diagnostic Tools ----------------

    async def check_my_access(self, scope: ResolvedScope, feature_name: str = "") -> dict[str, Any]:
        """Report whether the active role has a screen.

        ``feature_name`` may be a bare screen name or a whole question ("Why can't I see Write Off?"),
        so a screen matches when its title or route phrase appears as whole words inside it.
        The longest matching phrase wins, so "Credit Note Approval" beats "Credit Note".
        """
        target = _words(feature_name)
        padded = f" {target} "
        found: list[tuple[int, dict[str, str]]] = []
        for p in scope.authorized_routes.values():
            phrases = {_words(p.route), _words(p.title)} - {""}
            hit = max((len(ph) for ph in phrases if f" {ph} " in padded), default=0)
            if target and hit:
                found.append((hit, {"route": p.route, "title": p.title}))
        best = max((n for n, _ in found), default=0)
        matched = [item for n, item in found if n == best]
        if not target:
            status = "summary"
        elif matched:
            status = "available"
        elif " staff chat " in padded and scope.staff_chat_in_menu:
            status = "capability_unconfirmed"
        else:
            status = "screen_unconfirmed"
        active = next((r for r in scope.user_roles if r.get("roleId") == scope.role_id), {})
        role: dict[str, Any] = {"roleId": scope.role_id}
        if active.get("roleName"):
            role["roleName"] = str(active["roleName"]).strip()
        return {
            "branchId": scope.branch_id,
            "activeRole": role,
            "totalAuthorizedScreens": len(scope.authorized_routes),
            "canUseStaffChat": scope.can_use_chat,
            "matchedAuthorizedScreens": matched,
            "status": status,
        }

    async def get_dashboard_summary(self, scope: ResolvedScope) -> dict[str, Any]:
        if "dashboard" not in scope.authorized_routes:
            raise HisAuthError(403, "HIS_SCREEN_REQUIRED")
        async with self._client() as client:
            res = await self._get(
                client,
                "/Home/getDashBoardStates",
                scope.token,
                {"branchId": scope.branch_id, "roleId": scope.role_id},
            )
        rows = res.get("data")
        if res.get("result") is not True or not isinstance(rows, list) or not rows:
            return {"available": False, "message": res.get("message", "No dashboard data returned.")}
        row = rows[0] if isinstance(rows[0], dict) else {}
        return {
            "available": True,
            "branchId": scope.branch_id,
            "roleId": scope.role_id,
            "opdAppointmentsOrVisits": row.get("totalVisitedCount", 0),
            # HIS totalAdmission counts admissions made today, not patients in beds now.
            "newAdmissionsToday": row.get("totalAdmission", 0),
            "dischargesToday": row.get("totalDischarge", 0),
            "note": ("newAdmissionsToday counts admissions made today, not patients currently in hospital; "
                     "use get_ipd_beds_and_admissions for currently admitted patients."),
            "rawMetrics": {
                k: v for k, v in row.items()
                if isinstance(v, (int, float, str, bool)) and "password" not in k.casefold()
            },
        }

    async def search_patients(
        self,
        scope: ResolvedScope,
        *,
        uhid: str | None = None,
        first_name: str | None = None,
        contact_number: str | None = None,
    ) -> dict[str, Any]:
        if not scope.has_any_route(("patient-registration", "opd-appointment", "opd-billing", "ipd-admission", "doctor-consultation-new")):
            raise HisAuthError(403, "HIS_SCREEN_REQUIRED")
        async with self._client() as client:
            res = await self._get(
                client,
                "/Patient/searchPatientMaster",
                scope.token,
                {
                    "uhid": uhid,
                    "firstName": first_name,
                    "contactNumber": contact_number,
                    "branchId": scope.branch_id,
                },
            )
        raw_items = res.get("data")
        items: list[Any] = raw_items if isinstance(raw_items, list) else []
        projected = [
            {
                "patientId": p.get("patientId"),
                "uhid": p.get("uhid"),
                "name": " ".join(filter(None, [p.get("title"), p.get("firstName"), p.get("lastName")])).strip() or p.get("patientName"),
                "gender": p.get("gender"),
                "age": p.get("age"),
                "contactMasked": (str(p.get("selfContactNumber", ""))[-4:].rjust(10, "*")) if p.get("selfContactNumber") else None,
            }
            for p in items[:15]
            if isinstance(p, dict)
        ]
        return {"count": len(items), "patients": projected}

    async def get_doctors(self, scope: ResolvedScope, *, department_id: str | None = None) -> dict[str, Any]:
        if not scope.has_any_route(("opd-appointment", "opd-appointment-confirmation", "opd-billing", "ipd-admission", "doctor-master")):
            raise HisAuthError(403, "HIS_SCREEN_REQUIRED")
        # HIS filters by a numeric department ID. A name ("general") matched nothing and the assistant reported
        # "No doctors are available" (UI test 2026-12-09), so a name is dropped and every doctor is listed.
        department = (department_id or "").strip()
        dropped = bool(department) and not department.isdigit()
        async with self._client() as client:
            res = await self._get(
                client,
                "/Home/getDoctorMasterListByBranchId",
                scope.token,
                {"branchId": scope.branch_id, "departmentId": None if dropped or not department else department},
            )
        raw_docs = res.get("data")
        docs: list[Any] = raw_docs if isinstance(raw_docs, list) else []
        note = {"note": f"department_id must be a numeric HIS ID, so \"{department[:40]}\" was ignored and all "
                        "doctors are listed; each doctor's department is shown."} if dropped else {}
        return note | {
            "count": len(docs),
            "doctors": [
                {
                    "doctorId": d.get("doctorId") or d.get("id"),
                    "doctorName": d.get("doctorName") or d.get("name"),
                    "department": d.get("departmentName"),
                    "specialization": d.get("specializationName"),
                }
                for d in docs[:25]
                if isinstance(d, dict)
            ],
        }

    async def get_doctor_slots(self, scope: ResolvedScope, *, doctor_id: int, appointment_date: str) -> dict[str, Any]:
        if not scope.has_any_route(("opd-appointment", "opd-appointment-confirmation")):
            raise HisAuthError(403, "HIS_SCREEN_REQUIRED")
        async with self._client() as client:
            res = await self._get(
                client,
                "/Patient/getDoctorAppointmentSlots",
                scope.token,
                {"branchId": scope.branch_id, "doctorId": doctor_id, "appointmentDate": appointment_date},
            )
        raw = res.get("data")
        rows = raw if isinstance(raw, list) else ([raw] if isinstance(raw, dict) else [])
        # HIS sends PascalCase slot rows for several days (OPD Appointment screen, SlotListItem); reading camelCase
        # names made every slot null (UI test 2026-12-09). PatientId / TokenNo of booked slots are never returned.
        day = [s for s in rows if isinstance(s, dict) and _slot_day(s) in (appointment_date, None)]
        free = [s for s in day if not _truthy(s.get("IsBooked")) and not _truthy(s.get("IsExpired"))]
        return {
            "doctorId": doctor_id,
            "date": appointment_date,
            "totalSlots": len(day),
            "availableCount": len(free),
            "available": [{"time": f"{s.get('SlotStartTime') or '?'} - {s.get('SlotEndTime') or '?'}",
                           "slotTimingId": s.get("SlotTimingId")} for s in free[:_MAX_SLOTS_SHOWN]],
        }

    async def get_ipd_beds_and_admissions(self, scope: ResolvedScope, *, type_id: int = 1, search_text: str | None = None) -> dict[str, Any]:
        if not scope.has_any_route(("ipd-admission", "ipd-billing", "bed-details", "bed-info", "bed-master")):
            raise HisAuthError(403, "HIS_SCREEN_REQUIRED")
        async with self._client() as client:
            beds_res = await self._get(
                client,
                "/Home/getAvailableBeds",
                scope.token,
                {"branchId": scope.branch_id, "typeId": type_id},
            )
            # statusId 1 = admitted (2 = discharged; none = both, cut at IPD_SEARCH_ROW_CAP rows). The search text is
            # matched here, never sent: HIS builds SQL text from searchBy/searchValue (PatientRepository.SearchIPDPatient).
            ipd_res = await self._get(
                client,
                "/Patient/searchIPDPatient",
                scope.token,
                {"branchId": scope.branch_id, "statusId": IPD_STATUS_ADMITTED},
            )
        raw_beds = beds_res.get("data")
        beds: list[Any] = raw_beds if isinstance(raw_beds, list) else []
        raw_ipd = ipd_res.get("data")
        ipd = [p for p in (raw_ipd if isinstance(raw_ipd, list) else []) if isinstance(p, dict)]
        at_cap = len(ipd) >= IPD_SEARCH_ROW_CAP
        needle = (search_text or "").strip().casefold()
        if needle:
            ipd = [p for p in ipd if any(needle in str(_field(p, k) or "").casefold() for k in ("PatientName", "UHID", "IPDNo"))]
        return {
            "availableBedsCount": len(beds),
            "availableBeds": beds[:20],
            "admittedPatientsCount": len(ipd),
            "admittedPatients": [
                {
                    "visitId": _field(p, "VisitId"),
                    "ipdNo": _field(p, "IPDNo"),
                    "uhid": _field(p, "UHID"),
                    "patientName": _field(p, "PatientName"),
                    "bed": _field(p, "BedNo") or _field(p, "BedName"),
                    "doctorName": _field(p, "PrimaryDoctor") or _field(p, "DoctorName"),
                }
                for p in ipd[:20]
            ],
            "complete": not at_cap,
            **({"note": f"HIS returned its maximum of {IPD_SEARCH_ROW_CAP} rows, so there are at least "
                        f"{IPD_SEARCH_ROW_CAP} admitted patients."} if at_cap else {}),
        }

    async def get_pharmacy_stock_and_expiry(
        self,
        scope: ResolvedScope,
        *,
        search: str = "",
        expiring_within_days: int | None = None,
    ) -> dict[str, Any]:
        if not scope.has_any_route(("medicine-sales", "stock-receiving", "store-item-master", "purchase-order")):
            raise HisAuthError(403, "HIS_SCREEN_REQUIRED")
        cleaned = search.strip()
        generic = cleaned.casefold() in ("", "medicine", "medicines", "drug", "drugs", "all", "expiry", "expiring")
        terms = ["tab", "cap", "inj", "syr", "para"] if generic else [cleaned]
        async with self._client(timeout=PHARMACY_SEARCH_TIMEOUT_S) as client:
            responses = await asyncio.gather(*[
                self._optional_get(
                    client,
                    "/Store/searchSaleItem",
                    scope.token,
                    {"branchId": scope.branch_id, "roleId": scope.role_id, "search": term, "searchType": 1},
                )
                for term in terms
            ])
            # A search that fails must never read as "no items": that would tell staff nothing is expiring.
            failed = sum(1 for r in responses if r is None)
            if failed == len(responses):
                raise TimeoutError("HIS item search did not respond")
            seen_ids: set[str] = set()
            items: list[Any] = []
            for items_res in responses:
                raw_items = items_res.get("data") if items_res else None
                if not isinstance(raw_items, list):
                    continue
                for it in raw_items:
                    if not isinstance(it, dict):
                        continue
                    iid = str(it.get("itemId") or it.get("serviceItemId") or "")
                    if iid and iid not in seen_ids:
                        seen_ids.add(iid)
                        items.append(it)
            # Every matched item, in a stable order (the batch endpoint accepts up to 200 ids).
            item_ids = sorted(seen_ids, key=lambda i: (len(i), i))[:MAX_BATCH_ITEM_IDS]
            batches: list[dict[str, Any]] = []
            if item_ids:
                batch_res = await self._get(
                    client,
                    "/Store/getSaleItemBatches",
                    scope.token,
                    {"branchId": scope.branch_id, "roleId": scope.role_id, "itemIds": ",".join(item_ids)},
                )
                raw_batches = batch_res.get("data")
                if isinstance(raw_batches, list):
                    batches = [b for b in raw_batches if isinstance(b, dict)]

        today = date.today()
        enriched: list[dict[str, Any]] = []
        for b in batches:
            exp_raw = str(b.get("expiryDate") or b.get("expiry") or "")[:10]
            days_left: int | None = None
            try:
                exp_dt = date.fromisoformat(exp_raw) if len(exp_raw) == 10 else datetime.strptime(exp_raw[:7], "%Y-%m").date()
                days_left = (exp_dt - today).days
            except ValueError:
                days_left = None
            row = b | ({"daysToExpiry": days_left} if days_left is not None else {})
            if expiring_within_days is None or (days_left is not None and days_left <= expiring_within_days):
                enriched.append(row)
        enriched.sort(key=lambda r: int(r["daysToExpiry"]) if isinstance(r.get("daysToExpiry"), int) else 999999)
        batches = enriched

        notes = []
        if failed:
            notes.append(f"{failed} of {len(responses)} HIS item searches did not respond")
        if len(seen_ids) > len(item_ids):
            notes.append(f"batches were checked for the first {len(item_ids)} of {len(seen_ids)} matching items")
        return {
            "matchedItemsCount": len(items),
            "items": items[:15],
            "batchesCount": len(batches),
            "batches": batches[:25],
            "complete": not notes,
            **({"note": "; ".join(notes) + ", so this list may be incomplete."} if notes else {}),
        }

    async def get_procurement_summary(self, scope: ResolvedScope, *, kind: str = "po") -> dict[str, Any]:
        if kind == "grn":
            if "stock-receiving" not in scope.authorized_routes:
                raise HisAuthError(403, "HIS_SCREEN_REQUIRED")
            path = "/Store/getStockReceivingList"
        elif kind == "pr":
            if not scope.has_any_route(("purchase-request", "purchase-request-approval")):
                raise HisAuthError(403, "HIS_SCREEN_REQUIRED")
            path = "/Store/getPurchaseRequestList"
        else:
            if not scope.has_any_route(("purchase-order", "purchase-order-approval")):
                raise HisAuthError(403, "HIS_SCREEN_REQUIRED")
            path = "/Store/getPurchaseOrderList"
        async with self._client() as client:
            res = await self._get(client, path, scope.token, {"branchId": scope.branch_id})
        raw_rows = res.get("data")
        rows: list[Any] = raw_rows if isinstance(raw_rows, list) else []
        return {"kind": kind, "count": len(rows), "records": rows[:20]}

    async def get_lab_tat_summary(self, scope: ResolvedScope, *, period: str = "30d") -> dict[str, Any]:
        if not scope.has_any_route(("lab-tat-monitor", "laboratory-help-desk", "sample-management", "department-receive")):
            raise HisAuthError(403, "HIS_SCREEN_REQUIRED")
        async with self._client() as client:
            dash = await self._get(client, "/Lab/getLabTATDashboard", scope.token, {"period": period})
            worklist = await self._get(client, "/Lab/getLabTATWorklist", scope.token)
        raw_wl = worklist.get("data")
        wl_rows: list[Any] = raw_wl if isinstance(raw_wl, list) else []
        return {"period": period, "dashboard": dash.get("data"), "pendingWorklistCount": len(wl_rows), "worklistSample": wl_rows[:15]}

    async def get_billing_and_dues(self, scope: ResolvedScope, *, visit_no: str | None = None, patient_id: int | None = None) -> dict[str, Any]:
        if not scope.has_any_route(("opd-billing", "ipd-billing", "op-payment-collection", "op-discount-approval")):
            raise HisAuthError(403, "HIS_SCREEN_REQUIRED")
        async with self._client() as client:
            receipts: dict[str, Any] | None = None
            dues: dict[str, Any] | None = None
            if visit_no:
                receipts = await self._get(client, "/Patient/getOPDReceiptList", scope.token, {"visitNo": visit_no})
            if patient_id:
                dues = await self._get(client, "/Patient/getPatientPreviousDues", scope.token, {"patientId": patient_id, "branchId": scope.branch_id})
        return {
            "receipts": receipts.get("data") if isinstance(receipts, dict) else None,
            "previousDues": dues.get("data") if isinstance(dues, dict) else None,
        }

    async def get_staff_chat_overview(self, scope: ResolvedScope) -> dict[str, Any]:
        if "staff-chat" not in scope.authorized_routes or not scope.can_use_chat:
            raise HisAuthError(403, "HIS_SCREEN_REQUIRED")
        return {"canUseChat": True}

    async def _vendor_rows(self, client: httpx.AsyncClient, scope: ResolvedScope, *, vendor_id: int | None = None,
                           is_active: int | None = None) -> list[dict[str, Any]]:
        if VENDOR_ROUTE not in scope.authorized_routes:
            raise HisAuthError(403, "HIS_SCREEN_REQUIRED")
        res = await self._get(client, "/Store/getVendorMasterList", scope.token,
                              {"vendorId": vendor_id, "isActive": is_active})
        rows = res.get("data")
        return [row for row in rows if isinstance(row, dict)] if isinstance(rows, list) else []

    async def get_vendors(self, scope: ResolvedScope, *, search: str = "", vendor_id: int | None = None,
                          is_active: int | None = None) -> dict[str, Any]:
        """Medical Vendor Master rows for the list, a name search or one vendor; needs Vendor Master in the menu."""
        async with self._client() as client:
            rows = await self._vendor_rows(client, scope, vendor_id=vendor_id, is_active=is_active)
        if search.strip():
            rows = [row for row in rows if _vendor_matches(row, search)]
        active = sum(1 for row in rows if _truthy(row.get("isActive")))
        return {"total": len(rows), "active": active, "inactive": len(rows) - active,
                "vendors": [compact_vendor(row) for row in rows[:_MAX_VENDORS_SHOWN]]}

    async def _save_vendor(self, client: httpx.AsyncClient, scope: ResolvedScope, args: dict[str, Any], *,
                           status_only: bool = False) -> dict[str, Any]:
        """Create a vendor, or change only the given fields of an existing one (re-read now, not at preview time).

        A status change writes only the status: its vendorName is there to be shown on the confirmation card.
        """
        if VENDOR_ROUTE not in scope.authorized_routes:
            raise HisAuthError(403, "HIS_ACCESS_DENIED")
        editable = ("isActive",) if status_only else VENDOR_EDITABLE_FIELDS
        changes = {key: args[key] for key in editable if key in args}
        if status_only and int(args.get("vendorId") or 0) <= 0:
            raise ValueError("A status change needs an existing vendorId.")
        vendor_id = int(args.get("vendorId") or 0)
        if vendor_id > 0:
            current = next(iter(await self._vendor_rows(client, scope, vendor_id=vendor_id)), None)
            if current is None or int(current.get("vendorId") or 0) != vendor_id:
                raise ValueError(f"Vendor ID {vendor_id} was not found in Vendor Master.")
            payload = {key: current.get(key) for key in _VENDOR_SAVE_FIELDS} | changes
        else:
            missing = [key for key in _VENDOR_REQUIRED_NEW if not str(changes.get(key) or "").strip()]
            if missing:
                raise ValueError(f"A new vendor needs: {', '.join(missing)}.")
            payload = {key: None for key in _VENDOR_SAVE_FIELDS} | {
                "vendorId": 0, "typeId": _MEDICAL_VENDOR_TYPE[0], "type": _MEDICAL_VENDOR_TYPE[1], "email": "",
                "address": "", "mappingBranch": str(scope.branch_id), "isActive": 1} | changes
        payload["isActive"] = 1 if _truthy(payload.get("isActive")) else 0
        payload["email"] = payload.get("email") or ""
        payload["address"] = payload.get("address") or ""
        res = await self._post(client, "/Store/createUpdateVendorMaster", scope.token, json_body=payload)
        return {"executed": res.get("result") is True, "hisResult": res}

    async def get_master_lookup(self, scope: ResolvedScope, *, kind: str, query: str = "") -> dict[str, Any]:
        async with self._client() as client:
            if kind == "pincode" and query.isdigit() and len(query) == 6:
                res = await self._get(client, "/Home/getLocationByPincode", scope.token, {"pincode": int(query)})
            elif kind == "insurance":
                res = await self._get(client, "/Home/getAllInsuranceCompanyList", scope.token)
            elif kind == "vendors":
                if not scope.has_any_route(("stock-receiving", "purchase-order", "vendor-master")):
                    raise HisAuthError(403, "HIS_SCREEN_REQUIRED")
                res = await self._get(client, "/Store/getVendorMasterList", scope.token, {"branchId": scope.branch_id})
            else:
                res = await self._get(client, "/Home/getCorporateListByBranchIdAndInsuranceCompanyId", scope.token, {"branchId": scope.branch_id, "insuranceCompanyId": 0})
        data = res.get("data")
        items = data[:25] if isinstance(data, list) else data
        return {"kind": kind, "data": items}

    async def _master_rows(self, client: httpx.AsyncClient, token: str, path: str, params: dict[str, Any],
                           id_key: str, name_key: str) -> list[tuple[int, str]]:
        res = await self._optional_get(client, path, token, params)
        rows = (res or {}).get("data")
        return [(int(r[id_key]), str(r[name_key]).strip()) for r in rows if isinstance(r, dict)
                and isinstance(r.get(id_key), int) and str(r.get(name_key) or "").strip()] if isinstance(rows, list) else []

    async def resolve_patient_location(self, scope: ResolvedScope, values: dict[str, Any]) -> dict[str, Any]:
        """Turn the Country/State/District/City/Insurance/Corporate names of a registration into HIS master IDs.

        Empty or "default" values use the branch defaults that Patient Registration preselects. Names are matched
        against the live masters; an unknown or ambiguous name raises FieldChoiceError with options to offer.
        """
        if "patient-registration" not in scope.authorized_routes:
            raise HisAuthError(403, "HIS_SCREEN_REQUIRED")

        def given(key: str) -> str:
            text = str(values.get(key) or "").strip()
            return "" if text.casefold() in _DEFAULT_WORDS else text

        # Location is mandatory on the screen, so it is confirmed with the user, never assumed silently:
        # an explicit "default" is a choice, an absent value is not.
        location_unconfirmed = not any(str(values.get(k) or "").strip() for k in ("State", "District", "City"))

        async with self._client() as client:
            branch = await self._optional_get(client, "/Admin/getBranchDetails", scope.token, {"branchId": scope.branch_id})
            rows = (branch or {}).get("data")
            defaults = rows[0] if isinstance(rows, list) and rows and isinstance(rows[0], dict) else {}

            pincode = re.sub(r"\D", "", str(values.get("Pincode") or ""))
            if len(pincode) == 6 and not (given("State") or given("District") or given("City")):
                located = await self._optional_get(client, "/Home/getLocationByPincode", scope.token, {"pincode": int(pincode)})
                loc = (located or {}).get("data")
                loc = loc[0] if isinstance(loc, list) and loc else loc
                if isinstance(loc, dict) and loc.get("stateId") and loc.get("districtId"):
                    values = {**values, "Country": loc.get("countryName"), "State": loc.get("stateName"),
                              "District": loc.get("districtName"), "City": loc.get("cityName") or ""}
                    location_unconfirmed = False

            async def pick(field_name: str, items: list[tuple[int, str]], default_id: Any, parent: str) -> tuple[int, str]:
                typed = given(field_name)
                if not items:
                    raise FieldChoiceError(field_name, f"HIS returned no {field_name} list{parent}; check the master data.", [])
                if not typed:
                    chosen = next((item for item in items if item[0] == default_id), None)
                    if chosen is not None:
                        return chosen
                    raise FieldChoiceError(field_name, f"{field_name} is required{parent}. Ask the user which one.",
                                           [name for _, name in items[:6]])
                match, candidates = match_option(typed, items)
                if match is not None:
                    return match
                hint = f"Did you mean: {', '.join(candidates)}?" if candidates else "Ask the user to check the spelling."
                raise FieldChoiceError(field_name, f"'{typed}' is not a {field_name} in HIS{parent}. {hint}", candidates)

            countries = await self._master_rows(client, scope.token, "/Home/getCountryMaster", {"isActive": 1}, "countryId", "countryName")
            country = await pick("Country", countries, defaults.get("defaultCountryId"), "")
            states = await self._master_rows(client, scope.token, "/Home/getStateMaster", {"countryId": country[0]}, "stateId", "stateName")
            state = await pick("State", states, defaults.get("defaultStateId"), f" in {country[1]}")
            districts = await self._master_rows(client, scope.token, "/Home/getDistrictMaster", {"stateId": state[0]}, "districtId", "districtName")
            district = await pick("District", districts, defaults.get("defaultDistrictId"), f" in {state[1]}")
            cities = await self._master_rows(client, scope.token, "/Home/getCityMaster", {"districtId": district[0]}, "cityId", "cityName")
            city = await pick("City", cities, defaults.get("defaultCityId"), f" in {district[1]}")
            if location_unconfirmed:
                raise FieldChoiceError(
                    "State, District and City",
                    f"State, District and City are required. Ask the user to confirm them; the branch default is "
                    f"{state[1]} / {district[1]} / {city[1]}.",
                    [f"{state[1]}, {district[1]}, {city[1]}", "Different location"])
            insurers = await self._master_rows(client, scope.token, "/Home/getAllInsuranceCompanyList", {},
                                               "insuranceCompanyId", "insuranceCompanyName")
            insurer = await pick("Insurance Company", insurers, defaults.get("defaultInsuranceCompanyId", 0), "") if insurers else (0, "Self")
            corporates = await self._master_rows(
                client, scope.token, "/Home/getCorporateListByBranchIdAndInsuranceCompanyId",
                {"branchId": scope.branch_id, "insuranceCompanyId": insurer[0]}, "corporateId", "corporateName")
            if len(corporates) > 1 and not given("Corporate") and not str(values.get("Corporate") or "").strip():
                default_corp = next((name for cid, name in corporates if cid == defaults.get("defaultCorporateId")), "")
                names = [default_corp] + [name for _, name in corporates if name != default_corp] if default_corp else [n for _, n in corporates]
                raise FieldChoiceError("Corporate", "Corporate is required. Ask the user which corporate (payer) applies.", names[:6])
            corporate = await pick("Corporate", corporates, defaults.get("defaultCorporateId"), f" for {insurer[1]}")
        return {
            "CountryId": country[0], "Country": country[1], "StateId": state[0], "State": state[1],
            "DistrictId": district[0], "District": district[1], "CityId": city[0], "City": city[1],
            "InsuranceCompanyId": insurer[0], "InsuranceCompany": insurer[1],
            "CorporateId": corporate[0], "Corporate": corporate[1],
        }

    async def list_admin_masters(self, scope: ResolvedScope, *, search: str = "") -> dict[str, Any]:
        if not scope.has_any_route(("user-master", "user-authorization", "role-master")):
            raise HisAuthError(403, "HIS_SCREEN_REQUIRED")
        async with self._client() as client:
            roles_res, depts_res, users_res = await asyncio.gather(
                self._optional_get(client, "/Admin/roleMasterList", scope.token, {}),
                self._optional_get(client, "/Admin/userDepartmentList", scope.token, {}),
                self._optional_get(client, "/Admin/userMasterList", scope.token, {}),
            )
        roles = [
            {"roleId": r.get("roleId"), "roleName": str(r.get("roleName") or "").strip()}
            for r in ((roles_res or {}).get("data") or [])
            if isinstance(r, dict) and r.get("isActive", 1) == 1
        ]
        depts = [
            {"departmentId": d.get("id") or d.get("departmentId"), "departmentName": str(d.get("departmentName") or "").strip()}
            for d in ((depts_res or {}).get("data") or [])
            if isinstance(d, dict) and d.get("isActive", 1) == 1
        ]
        needle = search.strip().casefold()
        users = []
        for u in ((users_res or {}).get("data") or []):
            if not isinstance(u, dict):
                continue
            uname = str(u.get("userName") or "")
            fname = " ".join(filter(None, [u.get("firstName"), u.get("middleName") or u.get("midelName"), u.get("lastName")])).strip()
            if not needle or needle in uname.casefold() or needle in fname.casefold():
                users.append({
                    "userId": u.get("userId") or u.get("id"),
                    "userName": uname,
                    "firstName": str(u.get("firstName") or ""),
                    "fullName": fname,
                    "email": str(u.get("email") or ""),
                    "contact": str(u.get("contact") or ""),
                    "isActive": u.get("isActive"),
                })
        return {"roles": roles[:40], "departments": depts[:40], "users": users[:25]}

    async def read_endpoint(
        self,
        scope: ResolvedScope,
        path: str,
        params: dict[str, Any] | None = None,
        *,
        send_role: bool = False,
    ) -> dict[str, Any]:
        """GET a curated HIS endpoint. Branch and role come from the verified session, never from the caller."""
        req_params: dict[str, Any] = {}
        for key, value in (params or {}).items():
            if key.casefold() in SERVER_SCOPE_PARAMS or SENSITIVE_KEY_RE.search(key):
                continue
            if isinstance(value, (str, int, float)) and not isinstance(value, bool) and value != "":
                req_params[key] = value
        req_params["branchId"] = scope.branch_id
        if send_role:
            req_params["roleId"] = scope.role_id
        async with self._client() as client:
            res = await self._get(client, path, scope.token, req_params)
        out: dict[str, Any] = {"success": res.get("result") is True}
        if res.get("message"):
            out["message"] = str(res["message"])[:300]
        data = res.get("data")
        if isinstance(data, list):
            out |= {"count": len(data), "rows": [_safe_value(row) for row in data[:MAX_ROWS]]}
        elif data is not None:
            out["data"] = _safe_value(data)
        return out

    # ---------------- Deterministic Calculation Tool ----------------

    def calculate_his_values(self, *, formula_type: str, params: dict[str, Any]) -> dict[str, Any]:
        _check_params(formula_type, params)
        if formula_type == "grn_line":
            return {"formula_type": "grn_line", "result": calculate_grn_line(**params)}
        if formula_type == "billing_line":
            return {"formula_type": "billing_line", "result": calculate_billing_line(**params)}
        if formula_type == "age_from_dob":
            return {"formula_type": "age_from_dob", "result": calculate_age_from_dob(str(params["dob"]))}
        if formula_type == "dob_from_age":
            return {"formula_type": "dob_from_age", "result": {"dob": calculate_dob_from_age(**params)}}
        if formula_type == "lab_formula":
            obs = {int(k): v for k, v in (params.get("observations") or {}).items()}
            val = evaluate_lab_formula(
                str(params["expression"]),
                observations=obs,
                age_years=params.get("age_years"),
                age_months=params.get("age_months"),
                age_days=params.get("age_days"),
            )
            return {"formula_type": "lab_formula", "result": {"value": val}}
        raise ValueError(f"Unsupported formula_type '{formula_type}'.")

    # ---------------- Controlled Write Execution (Confirmed Only) ----------------

    async def execute_confirmed_write(self, scope: ResolvedScope, tool_name: str, args: dict[str, Any]) -> dict[str, Any]:
        async with self._client() as client:
            if tool_name == "create_staff_chat_conversation":
                if "staff-chat" not in scope.authorized_routes or not scope.can_use_chat:
                    raise HisAuthError(403, "HIS_ACCESS_DENIED")
                res = await self._post(
                    client,
                    "/Chat/createDirectConversation",
                    scope.token,
                    params={"branchId": scope.branch_id, "roleId": scope.role_id},
                    json_body={"recipientUserId": int(args["recipient_user_id"])},
                )
                return {"executed": True, "hisResult": res}
            if tool_name == "mark_staff_chat_read":
                if "staff-chat" not in scope.authorized_routes or not scope.can_use_chat:
                    raise HisAuthError(403, "HIS_ACCESS_DENIED")
                res = await self._post(
                    client,
                    "/Chat/updateChatReadPosition",
                    scope.token,
                    params={
                        "branchId": scope.branch_id,
                        "roleId": scope.role_id,
                        "conversationId": str(args["conversation_id"]),
                    },
                    json_body={"throughSequence": int(args["through_sequence"])},
                )
                return {"executed": True, "hisResult": res}
            if tool_name == "create_his_user":
                if "user-master" not in scope.authorized_routes:
                    raise HisAuthError(403, "HIS_ACCESS_DENIED")
                role_id = int(args.get("userRoleId") or 0)
                role_name = str(args.get("userRole") or "")
                pwd = str(args.get("password") or "")
                confirm = str(args.get("confirmPassword") or pwd)
                payload = {
                    "userId": 0,
                    "FirstName": str(args["firstName"]),
                    "MiddleName": str(args.get("middleName") or ""),
                    "LastName": str(args.get("lastName") or ""),
                    "UserName": str(args["userName"]),
                    "Password": pwd,
                    "ConfirmPassword": confirm,
                    "Email": str(args["email"]),
                    "Contact": str(args["contact"]),
                    "Address": str(args.get("address") or ""),
                    "DOB": str(args["dob"]),
                    "Gender": str(args["gender"]),
                    "IsActive": int(args.get("isActive", 1)),
                    "EmployeeID": str(args.get("employeeID") or ""),
                    "ReportToUserId": int(args.get("reportToUserId") or 0),
                    "UserDepartmentId": int(args.get("userDepartmentId") or 0),
                    "CanChangePassword": 0,
                    "UserRoleId": role_id,
                    "UserRole": role_name,
                    "IsContactVerificationRequired": int(args.get("isContactVerificationRequired", 1)),
                    "CanProvisionalApproval": 0,
                }
                res = await self._post(client, "/Admin/CreateUpdateUserMaster", scope.token, json_body=payload)
                role_mapped = None
                if res.get("result") is True and role_id > 0 and "user-authorization" in scope.authorized_routes:
                    created_uid = int((res.get("data") or {}).get("userId") or 0) if isinstance(res.get("data"), dict) else 0
                    if created_uid > 0:
                        role_mapped = await self._post(
                            client,
                            "/Admin/saveUpdateRoleMapping",
                            scope.token,
                            json_body={
                                "userId": created_uid,
                                "branchId": scope.branch_id,
                                "typeId": 1,
                                "userRoleMappings": [{"userId": created_uid, "branchId": scope.branch_id, "typeId": 1, "roleId": role_id}],
                            },
                        )
                return {"executed": True, "hisResult": res, "roleMappingResult": role_mapped}
            if tool_name == "update_user_status":
                if "user-master" not in scope.authorized_routes:
                    raise HisAuthError(403, "HIS_ACCESS_DENIED")
                target_uid = int(args["userId"])
                is_active = 1 if int(args["isActive"]) == 1 else 0
                resp = await client.patch(
                    f"{self.base_url}/Admin/UpdateUserMasterStatus",
                    params={"userId": target_uid, "isActive": is_active},
                    headers={"Authorization": scope.token},
                )
                if resp.status_code == 401:
                    raise HisAuthError(401, "HIS_SESSION_REQUIRED")
                if resp.status_code == 403:
                    raise HisAuthError(403, "HIS_ACCESS_DENIED")
                resp.raise_for_status()
                return {"executed": True, "hisResult": resp.json()}
            if tool_name == "update_his_user":
                if "user-master" not in scope.authorized_routes:
                    raise HisAuthError(403, "HIS_ACCESS_DENIED")
                target_uid = int(args["userId"])
                existing_res = await self._get(client, "/Admin/userMasterList", scope.token, {"userId": target_uid})
                rows = existing_res.get("data") or []
                current = rows[0] if isinstance(rows, list) and rows and isinstance(rows[0], dict) else {}
                if not current:
                    raise ValueError(f"User ID {target_uid} was not found in User Master.")
                pwd = str(args.get("password") or "").strip()
                if not pwd:
                    raise ValueError("Password confirmation is required by HIS Admin API when saving profile updates.")
                raw_dob = str(args.get("dob") or str(current.get("dob") or "")[:10]).strip()
                m_dmy = re.fullmatch(r"(\d{2})-(\d{2})-(\d{4})", raw_dob)
                iso_dob = f"{m_dmy.group(3)}-{m_dmy.group(2)}-{m_dmy.group(1)}" if m_dmy else raw_dob
                payload = {
                    "userId": target_uid,
                    "FirstName": str(args.get("firstName") or current.get("firstName") or ""),
                    "MiddleName": str(args["middleName"] if "middleName" in args else (current.get("middleName") or current.get("midelName") or "")),
                    "LastName": str(args["lastName"] if "lastName" in args else (current.get("lastName") or "")),
                    "UserName": str(args.get("userName") or current.get("userName") or ""),
                    "Password": pwd,
                    "ConfirmPassword": str(args.get("confirmPassword") or pwd),
                    "Email": str(args.get("email") or current.get("email") or ""),
                    "Contact": str(args.get("contact") or current.get("contact") or ""),
                    "Address": str(args["address"] if "address" in args else (current.get("address") or "")),
                    "DOB": iso_dob,
                    "Gender": str(args.get("gender") or current.get("gender") or "Male"),
                    "IsActive": int(args["isActive"]) if "isActive" in args else int(current.get("isActive", 1)),
                    "EmployeeID": str(args["employeeID"] if "employeeID" in args else (current.get("employeeID") or "")),
                    "ReportToUserId": int(current.get("reportToUserId") or 0),
                    "UserDepartmentId": int(args.get("userDepartmentId") or current.get("userDepartmentId") or 0),
                    "CanChangePassword": int(current.get("canChangePassword") or 0),
                    "UserRoleId": int(args.get("userRoleId") or current.get("userRoleId") or 0),
                    "UserRole": str(args.get("userRole") or current.get("userRole") or ""),
                    "IsContactVerificationRequired": int(current.get("isContactVerificationRequired", 1)),
                    "CanProvisionalApproval": int(current.get("canProvisionalApproval") or 0),
                }
                res = await self._post(client, "/Admin/CreateUpdateUserMaster", scope.token, json_body=payload)
                return {"executed": True, "hisResult": res}
            if tool_name == "assign_user_role_and_access":
                if "user-authorization" not in scope.authorized_routes:
                    raise HisAuthError(403, "HIS_ACCESS_DENIED")
                target_uid = int(args["userId"])
                target_rid = int(args["roleId"])
                role_res = await self._post(
                    client,
                    "/Admin/saveUpdateRoleMapping",
                    scope.token,
                    json_body={
                        "userId": target_uid,
                        "branchId": scope.branch_id,
                        "typeId": 1,
                        "userRoleMappings": [{"userId": target_uid, "branchId": scope.branch_id, "typeId": 1, "roleId": target_rid}],
                    },
                )
                return {"executed": True, "hisResult": role_res}
            if tool_name == "create_his_role":
                if "role-master" not in scope.authorized_routes:
                    raise HisAuthError(403, "HIS_ACCESS_DENIED")
                role_name = str(args.get("roleName") or "").strip()
                if not role_name:
                    raise ValueError("Role Name is required to create an HIS role.")
                role_icon_id = int(args.get("roleIconId") or 0)
                if role_icon_id <= 0:
                    icons_res = await self._optional_get(client, "/Admin/getRoleIconList", scope.token, {"isActive": 1})
                    icon_rows = (icons_res or {}).get("data") or []
                    if isinstance(icon_rows, list) and icon_rows and isinstance(icon_rows[0], dict):
                        role_icon_id = int(icon_rows[0].get("roleIconId") or 1)
                    else:
                        role_icon_id = 1
                res = await self._post(
                    client,
                    "/Admin/createUpdateRoleMaster",
                    scope.token,
                    json_body={
                        "RoleId": int(args.get("roleId") or 0),
                        "RoleName": role_name,
                        "IsActive": 1 if int(args.get("isActive", 1)) == 1 else 0,
                        "RoleIconId": role_icon_id,
                    },
                )
                return {"executed": True, "hisResult": res}
            if tool_name in ("create_update_vendor", "set_vendor_status"):
                return await self._save_vendor(client, scope, args, status_only=tool_name == "set_vendor_status")
            if tool_name == "register_his_patient":
                if "patient-registration" not in scope.authorized_routes:
                    raise HisAuthError(403, "HIS_ACCESS_DENIED")
                first_name = str(args.get("FirstName") or "").strip()
                gender = str(args.get("Gender") or "").strip()
                contact_digits = re.sub(r"\D", "", str(args.get("SelfContactNumber") or ""))
                if len(contact_digits) == 12 and contact_digits.startswith("91"):
                    contact_digits = contact_digits[2:]
                if not first_name:
                    raise ValueError("Patient First Name is required before saving registration.")
                if gender not in {"Male", "Female", "Other"}:
                    raise ValueError("Patient Gender (Male, Female, or Other) is required.")
                if len(contact_digits) != 10:
                    raise ValueError("A valid 10-digit Mobile / Contact Number is required by HIS before registering a patient.")
                branch_defaults: dict[str, Any] = {}
                try:
                    b_res = await self._optional_get(client, "/Admin/getBranchDetails", scope.token, {"branchId": scope.branch_id})
                    if isinstance(b_res, dict) and isinstance(b_res.get("data"), list) and b_res["data"]:
                        bd = b_res["data"][0]
                        if isinstance(bd, dict):
                            branch_defaults = bd
                except (httpx.HTTPError, TimeoutError, ValueError):
                    branch_defaults = {}
                age_yrs = int(args.get("AgeYears") or 0)
                age_mos = int(args.get("AgeMonths") or 0)
                age_days = int(args.get("AgeDays") or 0)
                raw_dob = str(args.get("Dob") or "").strip()
                if not raw_dob:
                    raw_dob = calculate_dob_from_age(years=age_yrs, months=age_mos, days=age_days)
                m_iso = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", raw_dob)
                dob_dmy = f"{m_iso.group(3)}-{m_iso.group(2)}-{m_iso.group(1)}" if m_iso else raw_dob
                corp_id = int(args.get("CorporateId") or branch_defaults.get("defaultCorporateId") or 1)
                ins_id = int(args.get("InsuranceCompanyId") or branch_defaults.get("defaultInsuranceCompanyId") or 0)
                form_fields: dict[str, str] = {
                    "PatientId": "0",
                    "BranchId": str(scope.branch_id),
                    "RoleId": str(scope.role_id),
                    "Title": str(args.get("Title") or "Mr."),
                    "FirstName": first_name,
                    "MiddleName": str(args.get("MiddleName") or ""),
                    "LastName": str(args.get("LastName") or ""),
                    "AgeYears": str(age_yrs),
                    "AgeMonths": str(age_mos),
                    "AgeDays": str(age_days),
                    "Dob": dob_dmy,
                    "Gender": gender,
                    "MaritalStatus": str(args.get("MaritalStatus") or ""),
                    "Relation": str(args.get("Relation") or ""),
                    "RelativeName": str(args.get("RelativeName") or ""),
                    "IdProofName": str(args.get("IdProofName") or ""),
                    "IdProofNumber": str(args.get("IdProofNumber") or ""),
                    "SelfContactNumber": contact_digits,
                    "Email": str(args.get("Email") or ""),
                    "Address": str(args.get("Address") or ""),
                    "CountryId": str(args.get("CountryId") or branch_defaults.get("defaultCountryId") or 0),
                    "Country": str(args.get("Country") or branch_defaults.get("defaultCountry") or ""),
                    "StateId": str(args.get("StateId") or branch_defaults.get("defaultStateId") or 0),
                    "State": str(args.get("State") or branch_defaults.get("defaultState") or ""),
                    "DistrictId": str(args.get("DistrictId") or branch_defaults.get("defaultDistrictId") or 0),
                    "District": str(args.get("District") or branch_defaults.get("defaultDistrict") or ""),
                    "CityId": str(args.get("CityId") or branch_defaults.get("defaultCityId") or 0),
                    "City": str(args.get("City") or branch_defaults.get("defaultCity") or ""),
                    "InsuranceCompanyId": str(ins_id),
                    "CorporateId": str(corp_id),
                }
                multipart = {k: (None, v) for k, v in form_fields.items() if v != ""}
                resp = await client.post(
                    f"{self.base_url}/Patient/createUpdatePatientMaster",
                    headers={"Authorization": scope.token},
                    files=multipart,
                )
                if resp.status_code == 401:
                    raise HisAuthError(401, "HIS_SESSION_REQUIRED")
                if resp.status_code == 403:
                    raise HisAuthError(403, "HIS_ACCESS_DENIED")
                if resp.status_code >= 400:
                    try:
                        err_body = resp.json()
                        msg = str(err_body.get("message") or resp.text[:240])
                    except ValueError:
                        msg = resp.text[:240]
                    raise ValueError(f"HIS Patient API rejected save: {msg}")
                body = resp.json()
                if isinstance(body, dict) and body.get("result") is False:
                    raise ValueError(str(body.get("message") or "HIS Patient API could not save registration."))
                return {"executed": True, "hisResult": body}
        raise ValueError(f"Unsupported write tool '{tool_name}'.")
