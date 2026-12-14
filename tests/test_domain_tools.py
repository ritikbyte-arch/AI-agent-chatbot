"""P1 step 4: curated domain tools replace the generic catalog read and per-screen tools."""

from __future__ import annotations

import asyncio
from datetime import date, timedelta
from typing import Any

import httpx

from his_ai.his_adapter import HisPlatformAdapter, MenuPage, ResolvedScope
from his_ai.mcp_tools import EnterpriseMcpRegistry


def _scope(*routes: str, branch_id: int = 1, role_id: int = 5101) -> ResolvedScope:
    return ResolvedScope(branch_id=branch_id, role_id=role_id, token="Bearer t",
                         authorized_routes={r: MenuPage(r, r.replace("-", " ").title()) for r in routes})


def _registry(responses: dict[str, Any] | None = None) -> tuple[EnterpriseMcpRegistry, list[tuple[str, dict[str, str]]]]:
    seen: list[tuple[str, dict[str, str]]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.url.path, dict(request.url.params)))
        body = (responses or {}).get(request.url.path, {"result": True, "data": []})
        return httpx.Response(200, json=body)

    return EnterpriseMcpRegistry(HisPlatformAdapter(5257, transport=httpx.MockTransport(handler))), seen


def _run(registry: EnterpriseMcpRegistry, name: str, args: dict[str, Any], scope: ResolvedScope) -> dict[str, Any]:
    return asyncio.run(registry.execute_read_or_calc(name, args, scope))


def test_generic_catalog_and_per_screen_tools_are_retired():
    registry, _ = _registry()
    names = {s["name"] for s in registry.all_specs_status()}
    assert not any(n.startswith("his_screen_") for n in names)
    assert "execute_his_read" not in names
    assert "search_platform_actions" not in names
    assert {"get_pending_approvals", "check_discharge_readiness", "get_patient_balance",
            "search_lab_investigations", "get_screen_guide"} <= names
    assert 25 <= len(names) <= 40


def test_pending_approvals_use_session_branch_and_default_date_window():
    registry, seen = _registry({"/api/Patient/getOPDRefundRequestListForApproval": {
        "result": True, "data": [{"refundId": 7, "amount": 500, "approverPassword": "x"}]}})
    result = _run(registry, "get_pending_approvals", {"kind": "op_refund"}, _scope("op-refund-approval"))
    assert result["ok"] is True
    path, params = seen[0]
    assert path == "/api/Patient/getOPDRefundRequestListForApproval"
    assert params["branchId"] == "1"
    assert params["toDate"] == date.today().isoformat()
    assert params["fromDate"] == (date.today() - timedelta(days=30)).isoformat()
    rows = result["data"]["requests"]["rows"]
    assert rows == [{"refundId": 7, "amount": 500}]


def test_each_approval_kind_needs_its_own_screen():
    registry, seen = _registry()
    result = _run(registry, "get_pending_approvals", {"kind": "write_off"}, _scope("op-refund-approval"))
    assert result["ok"] is False and result["error"] == "TOOL_ACCESS_DENIED"
    assert seen == []


def test_tools_are_hidden_without_any_of_their_screens():
    registry, _ = _registry()
    names = {s.name for s in registry.permitted_tools(_scope("medicine-sales"))}
    assert "get_pharmacy_requests" in names
    assert "check_discharge_readiness" not in names
    assert "get_pending_approvals" not in names


def test_discharge_readiness_combines_validation_and_process_status():
    registry, seen = _registry({
        "/api/IPD/validatePatientDischarge": {"result": False, "data": None, "message": "Pharmacy indent pending"},
        "/api/IPD/getCurrentDischargeProcess": {"result": True, "data": {"processName": "Billing Clearance"}},
    })
    result = _run(registry, "check_discharge_readiness", {"visit_id": 42}, _scope("ipd-billing"))
    assert result["ok"] is True
    paths = {p for p, _ in seen}
    assert paths == {"/api/IPD/validatePatientDischarge", "/api/IPD/getCurrentDischargeProcess",
                     "/api/IPD/getPatientDischargeProcess"}
    assert all(params["visitId"] == "42" for _, params in seen)
    assert result["data"]["validation"]["message"] == "Pharmacy indent pending"
    assert result["data"]["currentStep"]["data"] == {"processName": "Billing Clearance"}


def test_patient_balance_only_calls_endpoints_for_screens_the_user_has():
    registry, seen = _registry()
    result = _run(registry, "get_patient_balance", {"uhid": "UH0001"}, _scope("medicine-sales"))
    assert result["ok"] is True
    assert [p for p, _ in seen] == ["/api/Patient/getPatientBalanceAmountPharmacy"]
    assert seen[0][1]["uhid"] == "UH0001"
    assert set(result["data"]) == {"pharmacy"}


def test_arguments_are_validated_before_any_his_call():
    registry, seen = _registry()
    bad_date = _run(registry, "get_pending_approvals", {"kind": "op_refund", "from_date": "last week"},
                    _scope("op-refund-approval"))
    extra = _run(registry, "check_discharge_readiness", {"visit_id": 1, "branchId": 99}, _scope("ipd-billing"))
    assert bad_date["error"] == "INVALID_TOOL_ARGUMENTS"
    assert extra["error"] == "INVALID_TOOL_ARGUMENTS"
    assert seen == []


def test_role_scoped_endpoints_receive_session_role():
    registry, seen = _registry()
    _run(registry, "get_pharmacy_requests", {"type": "indent"}, _scope("medicine-sales", role_id=77))
    params = dict(seen)["/api/Store/getPharmacyRequests"]
    assert params == {"type": "indent", "branchId": "1", "roleId": "77"}


def test_screen_guide_explains_only_authorized_screens():
    registry, seen = _registry()
    ok = _run(registry, "get_screen_guide", {"route": "/patient-registration"}, _scope("patient-registration"))
    assert ok["ok"] is True
    guide = ok["data"]
    assert guide["route"] == "patient-registration" and guide["fields"]
    denied = _run(registry, "get_screen_guide", {"route": "stock-receiving"}, _scope("patient-registration"))
    assert denied == {"ok": False, "error": "TOOL_ACCESS_DENIED"}
    assert seen == []


def test_agent_offers_curated_tools_for_the_role_and_runs_them():
    from fastapi.testclient import TestClient

    from tests.test_agent_loop import FakeChatModel, app_with, chat

    model = FakeChatModel([
        [("get_screen_guide", {"route": "stock-receiving"})],
        [("final_answer", {"answer": "Stock Receiving records a GRN."})],
    ])
    with TestClient(app_with(model)) as client:
        body = chat(client, "How do I use the stock receiving screen?")
    offered = model.tool_names(0)
    assert {"get_grn_drafts", "get_pharmacy_requests", "get_screen_guide"} <= offered
    assert not {"check_discharge_readiness", "get_pending_approvals", "execute_his_read"} & offered
    assert not any(name.startswith("his_screen_") for name in offered)
    assert body["toolsUsed"] == ["get_screen_guide"]
    tool_msg = next(m for m in model.calls[1]["messages"] if m["role"] == "tool")
    assert '"route":"stock-receiving"' in tool_msg["content"]  # compact model view (tool_view)


def test_calculator_names_the_parameters_it_accepts_when_the_model_guesses_wrong():
    """Live test 2026-12-08: "GST on 1000 at 12%" failed twice with a bare INVALID_ARGUMENTS."""
    import pytest

    from his_ai.his_adapter import HisPlatformAdapter

    adapter = HisPlatformAdapter(5257)
    with pytest.raises(ValueError, match=r"grn_line needs mrp, qty, rate; accepts .*gst_per.* Unknown: amount, gst_rate"):
        adapter.calculate_his_values(formula_type="grn_line", params={"amount": 1000, "gst_rate": 12})
    gst = adapter.calculate_his_values(formula_type="grn_line",
                                       params={"qty": 1, "rate": 1000, "mrp": 1000, "gst_per": 12})
    assert gst["result"]["net_amount"] == 1120.0


def test_access_check_finds_the_screen_named_inside_a_question():
    """Live test 2026-12-08: the whole question was compared with screen names, so a granted screen looked missing."""
    from his_ai.enterprise_agent import _format_tool_data_markdown

    scope = _scope("write-off", "dashboard")
    scope.user_roles.append({"roleId": 5101, "roleName": "Billing Executive"})
    adapter = HisPlatformAdapter(5257)

    granted = asyncio.run(adapter.check_my_access(scope, "Why can't I see the Write Off screen?"))
    assert granted["status"] == "available" and granted["matchedAuthorizedScreens"][0]["route"] == "write-off"
    text = _format_tool_data_markdown("check_my_access", {"ok": True, "data": granted}, "en")
    assert "Billing Executive" in text and "`5101`" not in text and "Write Off" in text

    missing = asyncio.run(adapter.check_my_access(scope, "Why can't I open Credit Note?"))
    assert missing["status"] == "screen_unconfirmed"
    advice = _format_tool_data_markdown("check_my_access", {"ok": True, "data": missing}, "en")
    assert "User Authorization" in advice and "Details:** \n" not in advice


def _pharmacy_registry(search_handler) -> tuple[EnterpriseMcpRegistry, list[dict[str, str]]]:
    batch_calls: list[dict[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        params = dict(request.url.params)
        if request.url.path.endswith("/Store/searchSaleItem"):
            return search_handler(params["search"])
        if request.url.path.endswith("/Store/getSaleItemBatches"):
            batch_calls.append(params)
            ids = params["itemIds"].split(",")
            return httpx.Response(200, json={"result": True, "data": [
                {"itemId": int(i), "itemName": f"Item {i}", "batchNo": f"B{i}", "expiryDate": "2000-01-01"} for i in ids]})
        return httpx.Response(404)

    return EnterpriseMcpRegistry(HisPlatformAdapter(5257, transport=httpx.MockTransport(handler))), batch_calls


def test_expiry_check_reports_unavailable_when_every_item_search_fails():
    """Live test 2026-12-09: HIS item search took 25 s, the 15 s client gave up, the failure was swallowed and the
    agent told staff "none of the medicines are expiring" while a batch had 42 days left."""
    def slow(term: str) -> httpx.Response:
        raise httpx.ReadTimeout("HIS item search timed out")

    registry, batch_calls = _pharmacy_registry(slow)
    result = _run(registry, "get_pharmacy_stock_and_expiry", {"expiring_within_days": 60}, _scope("medicine-sales"))
    assert result == {"ok": False, "error": "HIS_TOOL_UNAVAILABLE"}
    assert batch_calls == []


def test_expiry_check_marks_a_partial_answer_incomplete():
    def some_slow(term: str) -> httpx.Response:
        if term in ("tab", "cap"):
            raise httpx.ReadTimeout("slow")
        return httpx.Response(200, json={"result": True, "data": [{"itemId": 7, "itemName": "Para 500"}]})

    registry, _ = _pharmacy_registry(some_slow)
    data = _run(registry, "get_pharmacy_stock_and_expiry", {"expiring_within_days": 60}, _scope("medicine-sales"))["data"]
    assert data["batchesCount"] == 1
    assert data["complete"] is False and "2 of 5" in data["note"]


def test_expiry_check_covers_every_matched_item_in_a_stable_order():
    """Only 25 items picked from an unordered set were checked, so an expiring batch could be skipped at random."""
    def many(term: str) -> httpx.Response:
        start = {"tab": 1, "cap": 11, "inj": 21, "syr": 31, "para": 41}[term]
        return httpx.Response(200, json={"result": True, "data": [{"itemId": i} for i in range(start, start + 10)]})

    registry, batch_calls = _pharmacy_registry(many)
    data = _run(registry, "get_pharmacy_stock_and_expiry", {"expiring_within_days": 60}, _scope("medicine-sales"))["data"]
    assert batch_calls[0]["itemIds"] == ",".join(str(i) for i in range(1, 51))
    assert data["batchesCount"] == 50 and data["complete"] is True


def test_incomplete_expiry_result_says_so_in_the_answer():
    from his_ai.enterprise_agent import _format_tool_data_markdown

    data = {"items": [], "batches": [], "complete": False,
            "note": "2 of 5 HIS item searches did not respond, so this list may be incomplete."}
    text = _format_tool_data_markdown("get_pharmacy_stock_and_expiry", {"ok": True, "data": data}, "en")
    assert "may be incomplete" in text


def _ipd_patient(n: int, **extra: Any) -> dict[str, Any]:
    return {"VisitId": n, "IPDNo": f"IPD{n}", "UHID": f"U{n}", "PatientName": f"Patient {n}",
            "BedNo": f"B{n}", "PrimaryDoctor": "Dr A", "DischargeDate": None, "StatusId": 1, **extra}


def test_admitted_count_asks_his_for_admitted_patients_only():
    """Live test 2026-12-09: the briefing said 100 admitted. Without statusId HIS returns admitted and discharged
    patients cut at 100 rows; statusId=1 returned the real 76. Field names are PascalCase, so names came out empty."""
    registry, seen = _registry({"/api/Patient/searchIPDPatient": {"result": True, "data": [_ipd_patient(1), _ipd_patient(2)]}})
    data = _run(registry, "get_ipd_beds_and_admissions", {}, _scope("ipd-admission"))["data"]
    ipd_params = next(p for path, p in seen if path.endswith("/searchIPDPatient"))
    assert ipd_params["statusId"] == "1"
    assert data["admittedPatientsCount"] == 2 and data["complete"] is True
    assert data["admittedPatients"][0] == {"visitId": 1, "ipdNo": "IPD1", "uhid": "U1", "patientName": "Patient 1",
                                           "bed": "B1", "doctorName": "Dr A"}


def test_patient_search_text_is_filtered_locally_never_sent_to_his():
    """HIS builds SQL text from searchBy/searchValue, so model-written text must not reach it."""
    rows = [_ipd_patient(1), _ipd_patient(2, PatientName="Raj Kumar")]
    registry, seen = _registry({"/api/Patient/searchIPDPatient": {"result": True, "data": rows}})
    data = _run(registry, "get_ipd_beds_and_admissions", {"search_text": "raj' OR 1=1 --"}, _scope("ipd-admission"))["data"]
    ipd_params = next(p for path, p in seen if path.endswith("/searchIPDPatient"))
    assert not {"searchBy", "searchValue", "searchText"} & set(ipd_params)
    assert data["admittedPatientsCount"] == 0
    data = _run(registry, "get_ipd_beds_and_admissions", {"search_text": "raj"}, _scope("ipd-admission"))["data"]
    assert [p["patientName"] for p in data["admittedPatients"]] == ["Raj Kumar"]


def test_admitted_list_at_the_his_row_cap_is_marked_incomplete():
    rows = [_ipd_patient(i) for i in range(100)]
    registry, _ = _registry({"/api/Patient/searchIPDPatient": {"result": True, "data": rows}})
    data = _run(registry, "get_ipd_beds_and_admissions", {}, _scope("ipd-admission"))["data"]
    assert data["complete"] is False and "at least 100" in data["note"]


def test_bed_summary_reports_the_counts_the_tool_returns():
    """The summary read keys the tool never returns (totalBeds, vacantBeds) and always printed 0 | 0 | 0."""
    from his_ai.enterprise_agent import _format_tool_data_markdown

    data = {"availableBedsCount": 3, "admittedPatientsCount": 76, "admittedPatients": [], "complete": True}
    text = _format_tool_data_markdown("get_ipd_beds_and_admissions", {"ok": True, "data": data}, "en")
    assert "| Available beds | 3 |" in text and "| Admitted patients | 76 |" in text
    assert "Total" not in text
    capped = {**data, "complete": False, "note": "HIS returned its maximum of 100 rows."}
    assert "maximum of 100" in _format_tool_data_markdown("get_ipd_beds_and_admissions", {"ok": True, "data": capped}, "en")


def test_dashboard_admissions_are_labelled_as_new_admissions_today():
    """QA 2026-12-09: "Aaj kitne patient admit hain?" got "0, no patient is admitted" while 76 were in beds."""
    registry, _ = _registry({"/api/Home/getDashBoardStates": {"result": True, "data": [
        {"totalVisitedCount": 0, "totalAdmission": 0, "totalDischarge": 0}]}})
    data = _run(registry, "get_dashboard_summary", {}, _scope("dashboard"))["data"]
    assert data["newAdmissionsToday"] == 0 and "admissions" not in data
    assert "get_ipd_beds_and_admissions" in data["note"]
    specs = {s.name: s for s in registry.permitted_tools(_scope("dashboard", "ipd-admission"))}
    assert "currently admitted" in specs["get_dashboard_summary"].description
    assert "admit" in specs["get_ipd_beds_and_admissions"].keywords
    assert "admit" not in specs["get_dashboard_summary"].keywords


def test_a_department_name_is_not_sent_to_his_as_a_department_id():
    """UI test 2026-12-09: the model asked for department_id "general", HIS matched nothing, and the reply said
    "No doctors are available" although the branch has 14."""
    path = "/api/Home/getDoctorMasterListByBranchId"
    registry, seen = _registry({path: {"result": True, "data": [{"doctorId": 2, "doctorName": "Dr. A"}]}})
    named = _run(registry, "get_doctors", {"department_id": "general"}, _scope("opd-appointment"))["data"]
    assert named["count"] == 1 and "departmentId" not in seen[-1][1]
    assert "numeric" in named["note"]
    _run(registry, "get_doctors", {"department_id": "7"}, _scope("opd-appointment"))
    assert seen[-1][1]["departmentId"] == "7"
    spec = {s.name: s for s in registry.permitted_tools(_scope("opd-appointment"))}["get_doctors"]
    assert "numeric" in spec.description


def test_doctor_slots_read_the_his_field_names_and_keep_only_the_asked_date():
    """UI test 2026-12-09: HIS sends SlotStartTime / IsBooked (PascalCase), the adapter read slotTime, and every slot
    was reported as null, so the assistant said Dr. Rajan Sahi had no free time."""
    def slot(day: str, start: str, booked: int = 0, expired: int = 0) -> dict[str, Any]:
        return {"SlotTimingId": f"{day}-{start}", "AppointmentDate": day, "SlotStartTime": start, "SlotEndTime": "x",
                "SlotStartDateTime": f"{day}T{start}:00", "IsBooked": booked, "IsExpired": expired,
                "PatientId": 77, "TokenNo": "T1"}
    path = "/api/Patient/getDoctorAppointmentSlots"
    registry, _ = _registry({path: {"result": True, "data": [
        slot("2026-12-10", "09:00"), slot("2026-12-10", "09:15", booked=1), slot("2026-12-10", "09:30"),
        slot("2026-12-11", "09:00")]}})
    data = _run(registry, "get_doctor_slots", {"doctor_id": 2, "appointment_date": "2026-12-10"},
                _scope("opd-appointment"))["data"]
    assert data["totalSlots"] == 3 and data["availableCount"] == 2
    assert [s["time"] for s in data["available"]] == ["09:00 - x", "09:30 - x"]
    assert "PatientId" not in str(data) and "77" not in str(data)  # booked slots never expose the patient
