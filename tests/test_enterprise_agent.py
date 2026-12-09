"""Comprehensive tests for the full 106-route Enterprise HIS AI Agent, calculators, MCP, HITL workflows, and RBAC."""

from __future__ import annotations

import json
from datetime import date, timedelta
from typing import Any

import httpx
from fastapi.testclient import TestClient

from his_ai.enterprise_agent import _humanize_answer
from his_ai.knowledge.calculators import (
    calculate_age_from_dob,
    calculate_billing_line,
    calculate_dob_from_age,
    calculate_grn_line,
    evaluate_lab_formula,
)
from his_ai.knowledge.hybrid_rag import PlatformHybridRAG
from his_ai.model import ChatTurn, ToolCall
from his_ai.native_workspace import create_app


class FakeLlm:
    """Scripted private model. Responses use the compact action JSON below and serve both interfaces:
    ``generate`` returns them verbatim; ``chat`` translates them into native tool calls."""

    def __init__(self, responses: list[str]):
        self.responses = list(responses)
        self.prompts: list[str] = []

    async def generate(self, text: str) -> str:
        self.prompts.append(text)
        if not self.responses:
            return json.dumps({"action": "final_answer", "answer": "Fallback answer.", "follow_ups": []})
        return self.responses.pop(0)

    async def chat(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> ChatTurn:
        raw = await self.generate(json.dumps(messages, ensure_ascii=False))
        try:
            decision = json.loads(raw)
        except ValueError:
            return ChatTurn(content=raw)
        action = decision.get("action") if isinstance(decision, dict) else None
        if action in ("call_tool", "propose_write"):
            return ChatTurn(content="", tool_calls=(ToolCall(id=f"call-{len(self.prompts)}", name=decision["tool"],
                                                             arguments=decision.get("arguments") or {}),))
        if action == "final_answer":
            args = {k: decision[k] for k in ("answer", "follow_ups", "ui_actions") if k in decision}
            return ChatTurn(content="", tool_calls=(ToolCall(id=f"call-{len(self.prompts)}", name="final_answer",
                                                             arguments=args),))
        return ChatTurn(content=str(decision.get("answer", raw)) if isinstance(decision, dict) else raw)


def build_his_mock(
    *,
    token_routes: dict[str, list[dict[str, Any]]] | None = None,
    can_use_chat: bool = True,
    write_calls: list[dict[str, Any]] | None = None,
) -> httpx.MockTransport:
    routes_by_token = token_routes or {
        "Bearer valid-pharmacist": [
            {"tabId": 1, "subMenuName": "Dashboard", "url": "/dashboard"},
            {"tabId": 2, "subMenuName": "Stock Receiving", "url": "/stock-receiving"},
            {"tabId": 2, "subMenuName": "Pharmacy Sale", "url": "/medicine-sales"},
            {"tabId": 3, "subMenuName": "Staff Chat", "url": "/staff-chat"},
        ],
        "Bearer valid-admin": [
            {"tabId": 1, "subMenuName": "Dashboard", "url": "/dashboard"},
            {"tabId": 2, "subMenuName": "Patient Registration", "url": "/patient-registration"},
            {"tabId": 2, "subMenuName": "OPD Billing", "url": "/opd-billing"},
            {"tabId": 3, "subMenuName": "Formula Master", "url": "/formula-master"},
            {"tabId": 4, "subMenuName": "User Master", "url": "/user-master"},
            {"tabId": 4, "subMenuName": "User Authorization", "url": "/user-authorization"},
            {"tabId": 4, "subMenuName": "Role Master", "url": "/role-master"},
            {"tabId": 5, "subMenuName": "Staff Chat", "url": "/staff-chat"},
        ],
    }
    soon = (date.today() + timedelta(days=12)).isoformat()
    later = (date.today() + timedelta(days=180)).isoformat()

    def handler(request: httpx.Request) -> httpx.Response:
        auth = request.headers.get("Authorization", "")
        if auth not in routes_by_token:
            return httpx.Response(401, json={"result": False})
        path = request.url.path
        if path == "/api/User/getUserRoles":
            return httpx.Response(200, json={"result": True, "data": [{"roleId": 5101, "roleName": "Staff"}]})
        if path == "/api/User/getUserTabAndSubMenuMapping":
            return httpx.Response(
                200,
                json={
                    "result": True,
                    "data": {
                        "tabs": [{"tabId": 1, "tabName": "Main"}, {"tabId": 2, "tabName": "Ops"}],
                        "subMenus": routes_by_token[auth],
                    },
                },
            )
        if path == "/api/User/getUserAccessRights":
            return httpx.Response(200, json={"result": True, "data": {"canEdit": True}})
        if path == "/api/Chat/getChatCapabilities":
            return httpx.Response(200, json={"result": True, "data": {"canUseChat": can_use_chat}})
        if path == "/api/Home/getDashBoardStates":
            return httpx.Response(
                200,
                json={"result": True, "data": [{"totalVisitedCount": 42, "totalAdmission": 9, "totalDischarge": 4}]},
            )
        # Patient Registration masters (branch defaults and the Country > State > District > City cascade).
        masters = {
            "/api/Admin/getBranchDetails": [{"defaultCountryId": 1, "defaultStateId": 26, "defaultDistrictId": 712,
                                             "defaultCityId": 9001, "defaultInsuranceCompanyId": 0,
                                             "defaultCorporateId": 1}],
            "/api/Home/getCountryMaster": [{"countryId": 1, "countryName": "India"}],
            "/api/Home/getStateMaster": [{"stateId": 26, "stateName": "Uttar Pradesh"}, {"stateId": 27, "stateName": "Uttarakhand"},
                                         {"stateId": 12, "stateName": "Bihar"}],
            "/api/Home/getDistrictMaster": {
                "26": [{"districtId": 712, "districtName": "Varanasi"}, {"districtId": 700, "districtName": "Lucknow"}],
                "12": [{"districtId": 400, "districtName": "Patna"}],
            },
            "/api/Home/getCityMaster": {
                "712": [{"cityId": 9001, "cityName": "Barki"}, {"cityId": 9002, "cityName": "Sarnath"},
                        {"cityId": 9003, "cityName": "Ajgara"}, {"cityId": 9004, "cityName": "Ajaipur"}],
                "700": [{"cityId": 8001, "cityName": "Lucknow"}],
                "400": [{"cityId": 7001, "cityName": "Patna"}],
            },
            "/api/Home/getAllInsuranceCompanyList": [{"insuranceCompanyId": 0, "insuranceCompanyName": "Self"}],
            "/api/Home/getCorporateListByBranchIdAndInsuranceCompanyId": [{"corporateId": 1, "corporateName": "CASH"}],
        }
        if path in masters:
            rows = masters[path]
            if isinstance(rows, dict):
                parent = request.url.params.get("stateId") or request.url.params.get("districtId") or ""
                rows = rows.get(parent, [])
            return httpx.Response(200, json={"result": True, "data": rows})
        if path == "/api/Store/searchSaleItem":
            return httpx.Response(200, json={"result": True, "data": [{"itemId": 101, "itemName": "Paracetamol 500mg"}]})
        if path == "/api/Store/getSaleItemBatches":
            return httpx.Response(
                200,
                json={
                    "result": True,
                    "data": [
                        {"itemId": 101, "itemName": "Paracetamol 500mg", "batchNo": "B-SOON", "expiryDate": soon, "availableQty": 120, "mrp": 25.0},
                        {"itemId": 101, "itemName": "Paracetamol 500mg", "batchNo": "B-LATE", "expiryDate": later, "availableQty": 300, "mrp": 25.0},
                    ],
                },
            )
        if path == "/api/Chat/updateChatReadPosition":
            if write_calls is not None:
                write_calls.append({"path": path, "params": dict(request.url.params), "body": json.loads(request.content)})
            return httpx.Response(200, json={"result": True, "message": "Updated", "data": {"throughSequence": 15}})
        if path == "/api/Admin/roleMasterList":
            return httpx.Response(200, json={"result": True, "data": [{"roleId": 2, "roleName": "Admin", "isActive": 1}, {"roleId": 5, "roleName": "Pharmacy", "isActive": 1}, {"roleId": 8, "roleName": "Front Office", "isActive": 1}]})
        if path == "/api/Admin/userDepartmentList":
            return httpx.Response(200, json={"result": True, "data": [{"id": 1, "departmentName": "Pharmacy Store", "isActive": 1}]})
        if path == "/api/Admin/userMasterList":
            return httpx.Response(200, json={"result": True, "data": [{"userId": 1, "userName": "Ritik", "firstName": "Ritik", "isActive": 1}]})
        if path in ("/api/Admin/CreateUpdateUserMaster", "/api/Admin/saveUpdateRoleMapping", "/api/Admin/UpdateUserMasterStatus", "/api/Admin/createUpdateRoleMaster"):
            if write_calls is not None:
                body = json.loads(request.content) if request.content else dict(request.url.params)
                write_calls.append({"path": path, "body": body})
            return httpx.Response(200, json={"result": True, "message": "Saved", "data": {"userId": 42, "roleId": 99}})
        if path == "/api/Admin/getRoleIconList":
            return httpx.Response(200, json={"result": True, "data": [{"roleIconId": 7, "iconName": "Technician"}]})
        if path == "/api/Patient/searchPatientDetails":
            return httpx.Response(200, json={"result": True, "data": []})
        return httpx.Response(404, json={"result": False})

    return httpx.MockTransport(handler)


def test_full_platform_hybrid_rag_coverage_and_rbac():
    rag = PlatformHybridRAG()
    stats = rag.stats()
    assert stats["total_routes"] == 106
    assert stats["calculations"] >= 5
    assert stats["policies"] >= 3

    formula_hits = rag.search("Formula Master validation expression", authorized_routes={"formula-master", "dashboard"}, top_k=3)
    assert formula_hits and any(h.chunk.route == "formula-master" for h in formula_hits)

    blocked_hits = rag.search("Formula Master validation expression", authorized_routes={"dashboard"}, top_k=3)
    assert all(h.chunk.route != "formula-master" for h in blocked_hits)
    assert rag.mentioned_unauthorized_routes("Explain Formula Master", {"dashboard"}) == ["formula-master"]


def test_deterministic_his_calculators_and_humanize_cleanup():
    grn = calculate_grn_line(qty=12, rate=120, mrp=150, packing=10, deal_buy=10, deal_free=2, gst_per=12)
    assert grn["total_units"] == 120
    assert grn["gross"] == 1200.0
    assert grn["net_amount"] == 1344.0

    bill = calculate_billing_line(qty=2, rate=500, discount_per=10, paid_amount=400)
    assert bill["net_amount"] == 900.0
    assert bill["balance_due"] == 500.0

    age = calculate_age_from_dob("2000-01-15", reference_date=date(2026, 12, 7))
    assert age == {"age_years": 26, "age_months": 10, "age_days": 22}
    assert calculate_dob_from_age(years=26, months=10, days=22, reference_date=date(2026, 12, 7)) == "2000-01-16"

    val = evaluate_lab_formula("round(obs(101) / (obs(102) * obs(102)), 2)", observations={101: 70, 102: 1.75})
    assert val == 22.86

    cleaned = _humanize_answer(
        "Gross (required: true) (fieldType: number): $$\\text{Gross} = \\text{Rate} \\times \\frac{\\text{Qty}}{1}$$ (HIS_Frontend/src/screens/stockReceiving/grnCalc.ts) with LineDiscPer and SpclDiscPer"
    )
    assert "$$" not in cleaned
    assert "\\text" not in cleaned
    assert "grnCalc.ts" not in cleaned
    assert "required: true" not in cleaned
    assert "fieldType: number" not in cleaned
    assert "LineDiscPer" not in cleaned and "Line Disc %" in cleaned
    assert "SpclDiscPer" not in cleaned and "Spcl. Disc %" in cleaned
    assert "Gross = Rate × (Qty ÷ 1)" in cleaned


def test_enterprise_chat_live_mcp_and_rbac_denial():
    transport = build_his_mock()
    app = create_app(5257, 5173, None, "gemini-3.5-flash-lite", transport=transport)
    with TestClient(app) as client:
        # 1. Expiring medicines query -> runs get_pharmacy_stock_and_expiry with RBAC check
        resp = client.post(
            "/internal/workspace/chat",
            headers={"Authorization": "Bearer valid-pharmacist"},
            json={"branchId": 1, "roleId": 5101, "query": "Pharmacy mein kaun medicines 30 days mein expire hone wali hain?"},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert "get_pharmacy_stock_and_expiry" in data["toolsUsed"]
        assert "Paracetamol" in data["answer"]

        # 2. Dashboard query -> live counts
        dash = client.post(
            "/internal/workspace/chat",
            headers={"Authorization": "Bearer valid-pharmacist"},
            json={"branchId": 1, "roleId": 5101, "query": "Aaj kitne patients admit hue hain?"},
        )
        assert dash.status_code == 200
        assert "get_dashboard_summary" in dash.json()["toolsUsed"]

        # 3. RBAC blocks access to ungranted route (Formula Master for Pharmacist)
        denied = client.post(
            "/internal/workspace/chat",
            headers={"Authorization": "Bearer valid-pharmacist"},
            json={"branchId": 1, "roleId": 5101, "query": "Open Formula Master"},
        )
        assert denied.status_code == 200
        assert denied.json()["outcome"] == "denied"


def test_mcp_rpc_and_approval_idempotency_and_admin_controls():
    writes: list[dict[str, Any]] = []
    llm = FakeLlm([
        json.dumps({
            "action": "propose_write",
            "tool": "mark_staff_chat_read",
            "arguments": {"conversation_id": "conv-99", "through_sequence": 15},
            "summary": "Mark Staff Chat conversation conv-99 as read through sequence 15.",
        }),
    ])
    transport = build_his_mock(write_calls=writes)
    app = create_app(5257, 5173, None, "gemini-3.5-flash-lite", transport=transport, agent_model=llm)
    with TestClient(app) as client:
        init = client.post("/internal/workspace/mcp?branchId=1&roleId=5101", headers={"Authorization": "Bearer valid-pharmacist"},
                           json={"jsonrpc": "2.0", "id": 1, "method": "initialize"})
        assert init.status_code == 200 and init.json()["result"]["protocolVersion"] == "2025-11-25"

        tools_list = client.post("/internal/workspace/mcp?branchId=1&roleId=5101", headers={"Authorization": "Bearer valid-pharmacist"},
                                 json={"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        tool_names = {t["name"] for t in tools_list.json()["result"]["tools"]}
        assert "get_pharmacy_stock_and_expiry" in tool_names

        calc_rpc = client.post(
            "/internal/workspace/mcp?branchId=1&roleId=5101",
            headers={"Authorization": "Bearer valid-pharmacist"},
            json={"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                  "params": {"name": "calculate_his_values", "arguments": {"formula_type": "grn_line", "params": {"qty": 10, "rate": 50, "mrp": 60, "gst_per": 12}}}},
        )
        assert calc_rpc.status_code == 200
        assert calc_rpc.json()["result"]["structuredContent"]["data"]["result"]["net_amount"] == 560.0

        prop = client.post(
            "/internal/workspace/chat",
            headers={"Authorization": "Bearer valid-pharmacist"},
            json={"branchId": 1, "roleId": 5101, "query": "Mark staff chat conversation conv-99 as read up to 15"},
        )
        preview = prop.json()["approvalPreview"]
        assert preview is not None and preview["toolName"] == "mark_staff_chat_read"
        assert len(writes) == 0

        bad_confirm = client.post(
            "/internal/workspace/approvals/confirm",
            headers={"Authorization": "Bearer valid-pharmacist"},
            json={"branchId": 1, "roleId": 5101, "approvalId": preview["approvalId"], "nonce": "wrong-nonce-123", "confirmation": True},
        )
        assert bad_confirm.status_code == 403
        assert len(writes) == 0

        ok_confirm = client.post(
            "/internal/workspace/approvals/confirm",
            headers={"Authorization": "Bearer valid-pharmacist"},
            json={"branchId": 1, "roleId": 5101, "approvalId": preview["approvalId"], "nonce": preview["nonce"], "confirmation": True},
        )
        assert ok_confirm.status_code == 200
        assert ok_confirm.json()["status"] == "executed" and ok_confirm.json()["replayed"] is False
        assert len(writes) == 1

        replay = client.post(
            "/internal/workspace/approvals/confirm",
            headers={"Authorization": "Bearer valid-pharmacist"},
            json={"branchId": 1, "roleId": 5101, "approvalId": preview["approvalId"], "nonce": preview["nonce"], "confirmation": True},
        )
        assert replay.status_code == 200 and replay.json()["replayed"] is True and len(writes) == 1

        non_admin = client.get("/internal/workspace/admin/overview", params={"branchId": 1, "roleId": 5101},
                               headers={"Authorization": "Bearer valid-pharmacist"})
        assert non_admin.status_code == 403

        admin_ok = client.get("/internal/workspace/admin/overview", params={"branchId": 1, "roleId": 5101},
                              headers={"Authorization": "Bearer valid-admin"})
        assert admin_ok.status_code == 200
        assert admin_ok.json()["knowledgeStats"]["total_routes"] == 106


def test_streaming_sse_and_calculate_endpoint():
    transport = build_his_mock()
    app = create_app(5257, 5173, None, "gemini-3.5-flash-lite", transport=transport)
    with TestClient(app) as client:
        calc = client.post(
            "/internal/workspace/calculate",
            headers={"Authorization": "Bearer valid-pharmacist"},
            json={"branchId": 1, "roleId": 5101, "formulaType": "billing_line", "params": {"qty": 3, "rate": 250, "discount_per": 20}},
        )
        assert calc.status_code == 200
        assert calc.json()["result"]["net_amount"] == 600.0

        stream_resp = client.post(
            "/internal/workspace/chat",
            headers={"Authorization": "Bearer valid-pharmacist"},
            json={"branchId": 1, "roleId": 5101, "query": "How do I receive medical stock against an invoice?", "stream": True},
        )
        assert stream_resp.status_code == 200
        assert "text/event-stream" in stream_resp.headers["content-type"]
        assert '"type": "done"' in stream_resp.text


def test_ui_context_and_training_route_detection():
    transport = build_his_mock()
    app = create_app(5257, 5173, None, "gemini-3.5-flash-lite", transport=transport)
    with TestClient(app) as client:
        resp = client.post(
            "/internal/workspace/chat",
            headers={"Authorization": "Bearer valid-admin"},
            json={
                "branchId": 1,
                "roleId": 5101,
                "contextRoute": "patient-registration",
                "query": "Give me patient training",
                "uiContext": {
                    "screenTitle": "Patient Registration",
                    "activeTabs": ["Patient Details"],
                    "visibleFields": [
                        {"label": "First Name", "required": True, "fieldType": "text", "hint": "Enter First Name"},
                        {"label": "Pincode", "required": False, "fieldType": "text", "hint": "6 digits"},
                    ],
                    "visibleButtons": ["Create", "Reset"],
                    "focusedField": "First Name (required)",
                },
            },
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["trainingRoute"] == "patient-registration"
        assert "First Name" in data["answer"]

        any_route_train = client.post(
            "/internal/workspace/chat",
            headers={"Authorization": "Bearer valid-admin"},
            json={"branchId": 1, "roleId": 5101, "query": "Give me training on User Master step by step"},
        )
        assert any_route_train.status_code == 200
        assert any_route_train.json()["trainingRoute"] == "user-master"


def test_multi_turn_user_registration_and_pharmacy_access_hitl():
    writes: list[dict[str, Any]] = []
    transport = build_his_mock(write_calls=writes)
    app = create_app(5257, 5173, None, "gemini-3.5-flash-lite", transport=transport)
    with TestClient(app) as client:
        t1 = client.post(
            "/internal/workspace/chat",
            headers={"Authorization": "Bearer valid-admin"},
            json={
                "branchId": 1,
                "roleId": 5101,
                "contextRoute": "patient-registration",
                "query": "new user register and give acess of parmency user name Ram",
            },
        )
        assert t1.status_code == 200
        d1 = t1.json()
        assert d1["uiActions"][0] == {"type": "navigate", "route": "user-master", "title": "User Master"}
        assert d1["uiActions"][1] == {"type": "click_button", "label": "Add New User"}
        fill_map = d1["uiActions"][2]["fields"]
        assert fill_map["userName"] == "Ram"
        assert fill_map["userRoleId"] == "Pharmacy"
        assert "Email" in d1["taskState"]["missingRequiredFields"]
        assert len(writes) == 0

        t2 = client.post(
            "/internal/workspace/chat",
            headers={"Authorization": "Bearer valid-admin"},
            json={
                "branchId": 1,
                "roleId": 5101,
                "conversationId": d1["conversationId"],
                "contextRoute": "user-master",
                "query": "Gender Male, DOB 1995-05-10, Email ram@hospital.com, Contact 9876543210, Password Ram@12345",
            },
        )
        assert t2.status_code == 200
        d2 = t2.json()
        assert d2["taskState"]["readyToSubmit"] is True
        preview = d2["approvalPreview"]
        assert preview is not None and preview["toolName"] == "create_his_user"
        assert preview["arguments"]["password"] == "********"
        assert len(writes) == 0

        confirm = client.post(
            "/internal/workspace/approvals/confirm",
            headers={"Authorization": "Bearer valid-admin"},
            json={"branchId": 1, "roleId": 5101, "approvalId": preview["approvalId"], "nonce": preview["nonce"], "confirmation": True},
        )
        assert confirm.status_code == 200
        assert confirm.json()["status"] == "executed"
        assert [w["path"] for w in writes] == ["/api/Admin/CreateUpdateUserMaster", "/api/Admin/saveUpdateRoleMapping"]
        assert writes[1]["body"]["userRoleMappings"][0]["roleId"] == 5


def test_step_by_step_one_by_one_user_creation_qa():
    writes: list[dict[str, Any]] = []
    transport = build_his_mock(write_calls=writes)
    app = create_app(5257, 5173, None, "gemini-3.5-flash-lite", transport=transport)
    with TestClient(app) as client:
        r1 = client.post(
            "/internal/workspace/chat",
            headers={"Authorization": "Bearer valid-admin"},
            json={"branchId": 1, "roleId": 5101, "query": "add new user name is Ram in front office in HIS"},
        ).json()
        cid = r1["conversationId"]
        assert "Step 4 of 8" in r1["answer"] and "Gender" in r1["answer"]
        assert r1["followUps"] == ["Male", "Female", "Other", "Cancel workflow"]

        r2 = client.post(
            "/internal/workspace/chat",
            headers={"Authorization": "Bearer valid-admin"},
            json={"branchId": 1, "roleId": 5101, "conversationId": cid, "query": "Male"},
        ).json()
        assert "Step 5 of 8" in r2["answer"] and "Date of Birth" in r2["answer"]
        assert r2["uiActions"][2]["fields"]["gender"] == "Male"

        r3 = client.post(
            "/internal/workspace/chat",
            headers={"Authorization": "Bearer valid-admin"},
            json={"branchId": 1, "roleId": 5101, "conversationId": cid, "query": "1995-05-10"},
        ).json()
        assert "Step 6 of 8" in r3["answer"] and "Email" in r3["answer"]

        r4 = client.post(
            "/internal/workspace/chat",
            headers={"Authorization": "Bearer valid-admin"},
            json={"branchId": 1, "roleId": 5101, "conversationId": cid, "query": "ram@hospital.com"},
        ).json()
        assert "Step 7 of 8" in r4["answer"] and "Mobile / Contact" in r4["answer"]

        r5 = client.post(
            "/internal/workspace/chat",
            headers={"Authorization": "Bearer valid-admin"},
            json={"branchId": 1, "roleId": 5101, "conversationId": cid, "query": "9876543210"},
        ).json()
        assert "Step 8 of 8" in r5["answer"] and "Password" in r5["answer"]

        r6 = client.post(
            "/internal/workspace/chat",
            headers={"Authorization": "Bearer valid-admin"},
            json={"branchId": 1, "roleId": 5101, "conversationId": cid, "query": "Ram@12345"},
        ).json()
        assert r6["taskState"]["readyToSubmit"] is True
        assert r6["approvalPreview"]["toolName"] == "create_his_user"
        assert r6["approvalPreview"]["arguments"]["userRoleId"] == 8
        assert r6["approvalPreview"]["arguments"]["password"] == "********"


def test_edit_user_and_platform_catalog_tools():
    writes: list[dict[str, Any]] = []
    transport = build_his_mock(write_calls=writes)
    app = create_app(5257, 5173, None, "gemini-3.5-flash-lite", transport=transport)
    with TestClient(app) as client:
        e1 = client.post(
            "/internal/workspace/chat",
            headers={"Authorization": "Bearer valid-admin"},
            json={"branchId": 1, "roleId": 5101, "query": "edit user Ritik"},
        ).json()
        cid = e1["conversationId"]
        assert e1["uiActions"] == [
            {"type": "navigate", "route": "user-master", "title": "User Master"},
            {"type": "search_list", "query": "Ritik"},
            {"type": "click_row_action", "match": "Ritik", "label": "Edit"},
        ]

        e2 = client.post(
            "/internal/workspace/chat",
            headers={"Authorization": "Bearer valid-admin"},
            json={"branchId": 1, "roleId": 5101, "conversationId": cid, "contextRoute": "user-master", "query": "please update their name ritik to RitikVish"},
        ).json()
        assert e2["uiActions"][-1] == {"type": "fill_fields", "fields": {"firstName": "RitikVish", "userName": "RitikVish"}}

        e3 = client.post(
            "/internal/workspace/chat",
            headers={"Authorization": "Bearer valid-admin"},
            json={"branchId": 1, "roleId": 5101, "query": "deactivate user Ritik"},
        ).json()
        prev = e3["approvalPreview"]
        assert prev["toolName"] == "update_user_status"
        conf = client.post(
            "/internal/workspace/approvals/confirm",
            headers={"Authorization": "Bearer valid-admin"},
            json={"branchId": 1, "roleId": 5101, "approvalId": prev["approvalId"], "nonce": prev["nonce"], "confirmation": True},
        )
        assert conf.status_code == 200
        assert writes[-1]["path"] == "/api/Admin/UpdateUserMasterStatus"

        ok_rpc = client.post(
            "/internal/workspace/mcp?branchId=1&roleId=5101",
            headers={"Authorization": "Bearer valid-admin"},
            json={"jsonrpc": "2.0", "id": 10, "method": "tools/call",
                  "params": {"name": "get_screen_guide", "arguments": {"route": "user-master"}}},
        ).json()
        assert ok_rpc["result"]["structuredContent"]["ok"] is True
        denied_rpc = client.post(
            "/internal/workspace/mcp?branchId=1&roleId=5101",
            headers={"Authorization": "Bearer valid-admin"},
            json={"jsonrpc": "2.0", "id": 11, "method": "tools/call",
                  "params": {"name": "get_screen_guide", "arguments": {"route": "stock-receiving"}}},
        ).json()
        assert denied_rpc["result"]["structuredContent"]["ok"] is False


def test_proactive_insights_and_compound_hospital_briefing():
    transport = build_his_mock()
    app = create_app(5257, 5173, None, "gemini-3.5-flash-lite", transport=transport)
    with TestClient(app) as client:
        pharm = client.get(
            "/internal/workspace/proactive?branchId=1&roleId=5101&route=stock-receiving&language=en",
            headers={"Authorization": "Bearer valid-pharmacist"},
        )
        assert pharm.status_code == 200
        pd = pharm.json()
        assert pd["isAdmin"] is False
        assert any(i["id"] == "live-dashboard" and "42 OPD visits" in i["title"] for i in pd["insights"])
        assert any(i["id"] == "pharmacy-expiry" and i["severity"] == "warn" for i in pd["insights"])
        assert any("Discounts" in a["title"] for a in pd["screenActions"])

        adm = client.get(
            "/internal/workspace/proactive?branchId=1&roleId=5101&route=user-master&language=en",
            headers={"Authorization": "Bearer valid-admin"},
        )
        assert adm.status_code == 200
        ad = adm.json()
        assert ad["isAdmin"] is True
        assert not any("pharmacy-expiry" in i["id"] for i in ad["insights"])
        assert any("Create HIS User" in a["title"] for a in ad["screenActions"])

        brief = client.post(
            "/internal/workspace/chat",
            headers={"Authorization": "Bearer valid-admin"},
            json={"branchId": 1, "roleId": 5101, "query": "Give me a full hospital operational briefing right now"},
        )
        assert brief.status_code == 200
        bd = brief.json()
        assert "get_dashboard_summary" in bd["toolsUsed"]
        assert "42" in bd["answer"]


def test_screen_guide_tool_and_patient_guided_flow():
    transport = build_his_mock()
    app = create_app(5257, 5173, None, "gemini-3.5-flash-lite", transport=transport)
    with TestClient(app) as client:
        # 1. Admin overview exposes the curated tools; per-screen tools are retired in favour of get_screen_guide
        ov = client.get(
            "/internal/workspace/admin/overview?branchId=1&roleId=5101",
            headers={"Authorization": "Bearer valid-admin"},
        )
        assert ov.status_code == 200
        tools = ov.json()["tools"]
        assert not [t for t in tools if t["name"].startswith("his_screen_")]
        assert any(t["name"] == "get_screen_guide" for t in tools)
        assert any(t["name"] == "register_his_patient" for t in tools)

        # 2. Screen guide enforces RBAC (valid-admin has patient-registration, not stock-receiving)
        ok_screen = client.post(
            "/internal/workspace/mcp?branchId=1&roleId=5101",
            headers={"Authorization": "Bearer valid-admin"},
            json={"jsonrpc": "2.0", "id": 12, "method": "tools/call",
                  "params": {"name": "get_screen_guide", "arguments": {"route": "patient-registration"}}},
        ).json()
        assert ok_screen["result"]["structuredContent"]["ok"] is True
        denied_screen = client.post(
            "/internal/workspace/mcp?branchId=1&roleId=5101",
            headers={"Authorization": "Bearer valid-admin"},
            json={"jsonrpc": "2.0", "id": 13, "method": "tools/call",
                  "params": {"name": "get_screen_guide", "arguments": {"route": "stock-receiving"}}},
        ).json()
        assert denied_screen["result"]["structuredContent"]["ok"] is False

        # 3. Exact user phrase: "add new patient raj vish and their age is 23 year old , add this patient"
        p1 = client.post(
            "/internal/workspace/chat",
            headers={"Authorization": "Bearer valid-admin"},
            json={
                "branchId": 1,
                "roleId": 5101,
                "contextRoute": "patient-registration",
                "uiContext": {
                    "screenTitle": "Patient Registration",
                    "activeTabs": [],
                    "visibleFields": [
                        {"label": "Title", "required": True, "fieldType": "dropdown", "hint": "", "options": ["Mr.", "Mrs.", "Miss"]},
                        {"label": "Marital Status", "required": False, "fieldType": "dropdown", "hint": "", "options": ["Un-Married", "Married"]},
                    ],
                    "visibleButtons": ["Create"],
                    "focusedField": "",
                },
                "query": "add new patient raj vish and their age is 23 year old , add this patient",
            },
        ).json()
        cid = p1["conversationId"]
        fill = p1["uiActions"][1]["fields"]
        assert fill["FirstName"] == "Raj"
        assert fill["LastName"] == "Vish"
        assert fill["AgeYears"] == "23"
        assert "Mr." in p1["followUps"]

        # Mandatory fields come first (owner 2026-12-08): Title -> Mobile -> State / District / City.
        p2 = client.post(
            "/internal/workspace/chat",
            headers={"Authorization": "Bearer valid-admin"},
            json={"branchId": 1, "roleId": 5101, "conversationId": cid, "contextRoute": "patient-registration", "query": 'Mr.'},
        ).json()
        assert "Contact No. (Self)" in p2["answer"]
        assert p2["taskState"]["missingRequiredFields"] == ["Contact No.(Self)", "Location"]

        p3 = client.post(
            "/internal/workspace/chat",
            headers={"Authorization": "Bearer valid-admin"},
            json={"branchId": 1, "roleId": 5101, "conversationId": cid, "contextRoute": "patient-registration", "query": '9876543210'},
        ).json()
        assert p3["taskState"]["readyToSubmit"] is False
        assert p3["taskState"]["missingRequiredFields"] == ["Location"]
        assert p3["approvalPreview"] is None and p3["followUps"][0] == "Uttar Pradesh, Varanasi, Barki"

        # Location confirmed -> optional fields follow, each skippable, with Save available.
        p4 = client.post(
            "/internal/workspace/chat",
            headers={"Authorization": "Bearer valid-admin"},
            json={"branchId": 1, "roleId": 5101, "conversationId": cid, "contextRoute": "patient-registration", "query": 'Uttar Pradesh, Varanasi, Barki'},
        ).json()
        assert "Middle Name" in p4["answer"]
        assert "Skip" in p4["followUps"] and "Save / Confirm Now" in p4["followUps"]
        assert "Explain this field" in p4["followUps"]

        # Mid-flow field explanation keeps workflow state & re-prompts Middle Name
        p_help = client.post(
            "/internal/workspace/chat",
            headers={"Authorization": "Bearer valid-admin"},
            json={"branchId": 1, "roleId": 5101, "conversationId": cid, "contextRoute": "patient-registration", "query": 'Explain this field'},
        ).json()
        assert "About `Middle Name`" in p_help["answer"]
        assert "Skip" in p_help["followUps"]

        # Skip Middle Name -> advances to Marital Status with Skip
        p5 = client.post(
            "/internal/workspace/chat",
            headers={"Authorization": "Bearer valid-admin"},
            json={"branchId": 1, "roleId": 5101, "conversationId": cid, "contextRoute": "patient-registration", "query": 'Skip'},
        ).json()
        assert "Marital Status" in p5["answer"]
        assert "Skip" in p5["followUps"]

        p6 = client.post(
            "/internal/workspace/chat",
            headers={"Authorization": "Bearer valid-admin"},
            json={"branchId": 1, "roleId": 5101, "conversationId": cid, "contextRoute": "patient-registration", "query": 'Save / Confirm Now'},
        ).json()
        assert p6["approvalPreview"] is not None
        assert p6["approvalPreview"]["arguments"]["CityId"] == 9001
        assert p6["approvalPreview"]["toolName"] == "register_his_patient"
        assert p6["approvalPreview"]["arguments"]["FirstName"] == "Raj"
        assert p6["approvalPreview"]["arguments"]["AgeYears"] == 23


def test_support_engineer_sops_telemetry_and_feedback_learning():
    transport = build_his_mock()
    app = create_app(5257, 5173, None, "gemini-3.5-flash-lite", transport=transport)
    with TestClient(app) as client:
        # 1. Telemetry capture on screen interaction
        tel = client.post(
            "/internal/workspace/telemetry",
            headers={"Authorization": "Bearer valid-pharmacist"},
            json={"branchId": 1, "roleId": 5101, "route": "stock-receiving", "eventType": "validation", "detail": "Shown: Please Enter a valid QTY"},
        )
        assert tel.status_code == 200 and tel.json()["recorded"] is True

        # 2. Chat includes validationErrors + openModalTitle + recentActions & returns thinkingSteps
        chat = client.post(
            "/internal/workspace/chat",
            headers={"Authorization": "Bearer valid-pharmacist"},
            json={
                "branchId": 1,
                "roleId": 5101,
                "contextRoute": "stock-receiving",
                "uiContext": {
                    "screenTitle": "Medical Stock Receiving",
                    "openModalTitle": "Add New Vendor",
                    "validationErrors": ["Please Enter a valid QTY"],
                    "recentActions": ["Opened /stock-receiving", "Clicked Add Line"],
                },
                "query": "Explain the step by step process and why I am seeing this validation",
            },
        )
        assert chat.status_code == 200
        cj = chat.json()
        assert any("Detected on-screen validation" in s for s in cj["thinkingSteps"])
        assert "Please Enter a valid QTY" in cj["answer"]

        # 3. Feedback learning logs cleanly and surfaces inside Admin Overview
        fb = client.post(
            "/internal/workspace/feedback",
            headers={"Authorization": "Bearer valid-admin"},
            json={"branchId": 1, "roleId": 5101, "route": "stock-receiving", "intent": "knowledge",
                  "question": "Stock receiving validation", "rating": "up", "note": "Verify QTY before Add Line"},
        )
        assert fb.status_code == 200 and fb.json()["rating"] == "up"
        ov = client.get(
            "/internal/workspace/admin/overview?branchId=1&roleId=5101",
            headers={"Authorization": "Bearer valid-admin"},
        ).json()
        assert len(ov["recentActivities"]) >= 2
        assert any(f["note"] == "Verify QTY before Add Line" for f in ov["recentFeedback"])


def test_patient_typo_duplicate_check_and_role_switch():
    writes: list[dict[str, Any]] = []
    transport = build_his_mock(write_calls=writes)
    app = create_app(5257, 5173, None, "gemini-3.5-flash-lite", transport=transport)
    with TestClient(app) as client:
        # 1. Exact user typo query: "add new paitient gabru singh and age 46 year"
        p1 = client.post(
            "/internal/workspace/chat",
            headers={"Authorization": "Bearer valid-admin"},
            json={"branchId": 1, "roleId": 5101, "query": "add new paitient gabru singh and age 46 year"},
        ).json()
        assert p1["taskState"]["workflow"] == "patient_registration"
        assert p1["approvalPreview"] is None
        fill = p1["uiActions"][1]["fields"]
        assert fill["FirstName"] == "Gabru"
        assert fill["LastName"] == "Singh"
        assert fill["AgeYears"] == "46"
        assert "search_patients" not in p1["toolsUsed"]  # duplicate check waits for the mobile number

        # 2. User Master step 8 interruption with "add role AT technician" does NOT trap user on Password!
        u1 = client.post(
            "/internal/workspace/chat",
            headers={"Authorization": "Bearer valid-admin"},
            json={
                "branchId": 1,
                "roleId": 5101,
                "uiContext": {
                    "screenTitle": "User Master",
                    "openModalTitle": "Add New User",
                    "visibleFields": [{"label": "User Role", "required": False, "fieldType": "dropdown", "hint": "", "options": ["None", "Admin", "Doctor"]}],
                    "visibleButtons": ["Add New User"],
                    "focusedField": "",
                },
                "query": "add new user ram in front office, gender Male, DOB 23-02-2002, email ram@hospital.com, contact 8808805048",
            },
        ).json()
        cid = u1["conversationId"]
        assert "Step 8 of 8" in u1["answer"]
        assert "userRoleId" not in u1["uiActions"][2]["fields"]

        role_resp = client.post(
            "/internal/workspace/chat",
            headers={"Authorization": "Bearer valid-admin"},
            json={"branchId": 1, "roleId": 5101, "conversationId": cid, "query": "add role AT technician"},
        ).json()
        assert "AT technician" in role_resp["answer"]
        assert role_resp["approvalPreview"]["toolName"] == "create_his_role"
        assert role_resp["approvalPreview"]["arguments"]["roleName"] == "AT technician"
        assert role_resp["uiActions"][0]["route"] == "role-master"

        conf = client.post(
            "/internal/workspace/approvals/confirm",
            headers={"Authorization": "Bearer valid-admin"},
            json={
                "branchId": 1,
                "roleId": 5101,
                "approvalId": role_resp["approvalPreview"]["approvalId"],
                "nonce": role_resp["approvalPreview"]["nonce"],
                "confirmation": True,
            },
        )
        assert conf.status_code == 200
        assert writes[-1]["path"] == "/api/Admin/createUpdateRoleMaster"
        assert writes[-1]["body"]["RoleIconId"] == 7



def test_training_for_a_screen_outside_the_role_never_falls_back_to_the_open_screen():
    # Found in the browser: "Give me Staff Chat training" without staff-chat access opened the
    # Stock Receiving walkthrough (the screen that was open) next to the access refusal.
    from his_ai.enterprise_agent import _detect_training_route

    routes = {"stock-receiving": {"title": "Stock Receiving"}, "bank-master": {"title": "Bank Master"}}
    assert _detect_training_route("Give me Staff Chat training", "stock-receiving", routes, {"staff-chat"}) is None
    assert _detect_training_route("Give me Bank Master training", "stock-receiving", routes, set()) == "bank-master"
    assert _detect_training_route("train me on this screen", "stock-receiving", routes, set()) == "stock-receiving"


def _timeout_on_write(inner: httpx.MockTransport, path: str, exc: Exception) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith(path):
            raise exc
        return inner.handle_request(request)

    return httpx.MockTransport(handler)


def _propose_chat_read(client: TestClient) -> dict[str, Any]:
    prop = client.post("/internal/workspace/chat", headers={"Authorization": "Bearer valid-pharmacist"},
                       json={"branchId": 1, "roleId": 5101, "query": "Mark staff chat conversation conv-99 as read up to 15"})
    return prop.json()["approvalPreview"]


def _confirm(client: TestClient, preview: dict[str, Any], action: str = "confirm") -> httpx.Response:
    return client.post(f"/internal/workspace/approvals/{action}", headers={"Authorization": "Bearer valid-pharmacist"},
                       json={"branchId": 1, "roleId": 5101, "approvalId": preview["approvalId"],
                             "nonce": preview["nonce"], "confirmation": True})


PROPOSE_READ = json.dumps({"action": "propose_write", "tool": "mark_staff_chat_read",
                           "arguments": {"conversation_id": "conv-99", "through_sequence": 15},
                           "summary": "Mark Staff Chat conversation conv-99 as read through sequence 15."})


def test_write_timeout_is_an_unknown_outcome_that_can_be_checked_not_retried():
    """A timeout after the request was sent may still have saved in HIS: never report it as failed or re-run it."""
    transport = _timeout_on_write(build_his_mock(), "/Chat/updateChatReadPosition",
                                  httpx.ReadTimeout("read timed out at http://127.0.0.1:5257/internal"))
    app = create_app(5257, 5173, None, "gemini-3.5-flash-lite", transport=transport, agent_model=FakeLlm([PROPOSE_READ]))
    with TestClient(app) as client:
        preview = _propose_chat_read(client)
        first = _confirm(client, preview)
        assert first.status_code == 202 and first.json()["status"] == "unknown"
        assert "127.0.0.1" not in first.text and "timed out" not in first.text

        again = _confirm(client, preview)
        assert again.status_code == 409, "an unknown write must not run a second time"

        check = _confirm(client, preview, "reconcile")
        assert check.status_code == 202 and check.json()["status"] == "unknown"
        assert "HIS" in check.json()["message"]

        wrong = client.post("/internal/workspace/approvals/reconcile", headers={"Authorization": "Bearer valid-pharmacist"},
                            json={"branchId": 1, "roleId": 5101, "approvalId": preview["approvalId"],
                                  "nonce": "wrong-nonce-123", "confirmation": True})
        assert wrong.status_code == 404


def test_write_failure_never_returns_raw_exception_text():
    transport = _timeout_on_write(build_his_mock(), "/Chat/updateChatReadPosition",
                                  httpx.ConnectError("connect failed to http://10.0.0.5:5257 secret-host"))
    app = create_app(5257, 5173, None, "gemini-3.5-flash-lite", transport=transport, agent_model=FakeLlm([PROPOSE_READ]))
    with TestClient(app) as client:
        preview = _propose_chat_read(client)
        failed = _confirm(client, preview)
        assert failed.status_code == 502 and failed.json()["code"] == "HIS_WRITE_FAILED"
        assert "10.0.0.5" not in failed.text and "secret-host" not in failed.text


def test_reconcile_returns_the_receipt_of_an_executed_write():
    app = create_app(5257, 5173, None, "gemini-3.5-flash-lite", transport=build_his_mock(),
                     agent_model=FakeLlm([PROPOSE_READ]))
    with TestClient(app) as client:
        preview = _propose_chat_read(client)
        assert _confirm(client, preview).status_code == 200
        check = _confirm(client, preview, "reconcile")
        assert check.status_code == 200 and check.json()["status"] == "executed"
