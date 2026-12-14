"""Medical Vendor Master in the assistant: list, view, edit and deactivate vendors under the role's own access.

RBAC is enforced in code, never by the model: every vendor tool needs Vendor Master in the role's menu, and every
change is only a confirmation card until the user confirms it.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from his_ai.his_adapter import HisAuthError, HisPlatformAdapter, MenuPage, ResolvedScope
from his_ai.mcp_tools import EnterpriseMcpRegistry
from his_ai.vendor_desk import parse_field_question, parse_vendor_request
from tests.test_agent_loop import FakeChatModel, app_with, chat
from tests.test_enterprise_agent import build_his_mock

VENDORS = [
    {"vendorId": 11, "typeId": 1, "type": "Medical", "vendorName": "SRP Group", "contactNo": "9876500011",
     "email": "srp@example.in", "dlno": "20B-UP-1101", "gstinNo": "09AAACS1234A1Z5", "address": "Lanka",
     "fullAddress": "Lanka, Varanasi", "countryId": 1, "stateId": 26, "districtId": 712, "cityId": 9001,
     "pincode": 221005, "creditDays": 30, "isContactVerified": 0, "isEmailVerified": 0, "mappingBranch": "1,2",
     "isActive": 1, "createdBy": "admin", "createdOn": "2026-01-02", "lastModifiedBy": "", "lastModifiedOn": ""},
    {"vendorId": 12, "typeId": 3, "type": "Both", "vendorName": "SRP Pharma Distributors", "contactNo": "9876500012",
     "email": "", "dlno": "20B-UP-1102", "gstinNo": "09AAACS1234A1Z6", "address": "Sigra", "fullAddress": "Sigra",
     "countryId": 1, "stateId": 26, "districtId": 712, "cityId": 9001, "pincode": 221010, "creditDays": None,
     "isContactVerified": 0, "isEmailVerified": 0, "mappingBranch": "1", "isActive": 1, "createdBy": "admin",
     "createdOn": "2026-01-03", "lastModifiedBy": "", "lastModifiedOn": ""},
    {"vendorId": 13, "typeId": 1, "type": "Medical", "vendorName": "Kashi Medicos", "contactNo": "9876500013",
     "email": "", "dlno": "21B-UP-1103", "gstinNo": "09AAACK1234A1Z7", "address": "", "fullAddress": "",
     "countryId": None, "stateId": None, "districtId": None, "cityId": None, "pincode": None, "creditDays": 15,
     "isContactVerified": 0, "isEmailVerified": 0, "mappingBranch": "1", "isActive": 0, "createdBy": "admin",
     "createdOn": "2026-01-04", "lastModifiedBy": "", "lastModifiedOn": ""},
]
LIST_PATH = "/api/Store/getVendorMasterList"
SAVE_PATH = "/api/Store/createUpdateVendorMaster"
STORE_KEEPER = {"Authorization": "Bearer valid-store"}
# An admin who can open both Vendor Master and User Master (owner's chat 2026-12-11).
STORE_ADMIN = {"Authorization": "Bearer valid-store-admin"}
STORE_ROUTES = [
    {"tabId": 1, "subMenuName": "Dashboard", "url": "/dashboard"},
    {"tabId": 2, "subMenuName": "Medical Vendor Master", "url": "/vendor-master"},
]


def _scope(*routes: str) -> ResolvedScope:
    return ResolvedScope(branch_id=1, role_id=5101, token="Bearer t",
                         authorized_routes={r: MenuPage(r, r.replace("-", " ").title()) for r in routes})


def _vendor_handler(seen: list[tuple[str, dict[str, Any]]]):
    def handler(request: httpx.Request) -> httpx.Response | None:
        path = request.url.path
        if path == LIST_PATH:
            seen.append((path, dict(request.url.params)))
            rows = VENDORS
            if request.url.params.get("vendorId"):
                rows = [v for v in rows if str(v["vendorId"]) == request.url.params["vendorId"]]
            if request.url.params.get("isActive") not in (None, ""):
                rows = [v for v in rows if str(v["isActive"]) == request.url.params["isActive"]]
            return httpx.Response(200, json={"result": True, "data": rows})
        if path == SAVE_PATH:
            seen.append((path, json.loads(request.content)))
            return httpx.Response(200, json={"result": True, "message": "Vendor saved successfully",
                                             "data": {"vendorId": 11}})
        return None
    return handler


def _registry() -> tuple[EnterpriseMcpRegistry, list[tuple[str, dict[str, Any]]]]:
    seen: list[tuple[str, dict[str, Any]]] = []
    vendor = _vendor_handler(seen)

    def handler(request: httpx.Request) -> httpx.Response:
        return vendor(request) or httpx.Response(404, json={"result": False})

    return EnterpriseMcpRegistry(HisPlatformAdapter(5257, transport=httpx.MockTransport(handler))), seen


def _app_transport(writes: list[tuple[str, dict[str, Any]]]) -> httpx.MockTransport:
    base = build_his_mock(token_routes={
        "Bearer valid-store": STORE_ROUTES,
        "Bearer valid-store-admin": [*STORE_ROUTES, {"tabId": 4, "subMenuName": "User Master", "url": "/user-master"}],
        "Bearer valid-pharmacist": [{"tabId": 1, "subMenuName": "Dashboard", "url": "/dashboard"}],
    })
    vendor = _vendor_handler(writes)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.headers.get("Authorization") in ("Bearer valid-store", "Bearer valid-store-admin",
                                                    "Bearer valid-pharmacist"):
            hit = vendor(request)
            if hit is not None:
                return hit
        return base.handle_request(request)

    return httpx.MockTransport(handler)


def _saves(seen: list[tuple[str, dict[str, Any]]]) -> list[dict[str, Any]]:
    return [body for path, body in seen if path == SAVE_PATH]


# ---------------- Tools and RBAC ----------------

def test_vendor_tools_need_vendor_master_in_the_role_menu():
    registry, seen = _registry()
    names = {s.name for s in registry.permitted_tools(_scope("dashboard"))}
    assert not {"get_vendors", "create_update_vendor", "set_vendor_status"} & names
    denied = asyncio.run(registry.execute_read_or_calc("get_vendors", {}, _scope("dashboard")))
    assert denied == {"ok": False, "error": "TOOL_ACCESS_DENIED"}
    with pytest.raises(HisAuthError):
        asyncio.run(registry.adapter.execute_confirmed_write(_scope("dashboard"), "set_vendor_status",
                                                             {"vendorId": 11, "isActive": 0}))
    assert seen == []


def test_vendor_list_searches_by_name_and_keeps_only_the_fields_staff_need():
    registry, seen = _registry()
    res = asyncio.run(registry.execute_read_or_calc("get_vendors", {"search": "srp"}, _scope("vendor-master")))
    assert res["ok"] is True
    data = res["data"]
    assert data["total"] == 2 and [v["vendorName"] for v in data["vendors"]] == ["SRP Group", "SRP Pharma Distributors"]
    first = data["vendors"][0]
    assert first["status"] == "Active" and first["gstinNo"] == "09AAACS1234A1Z5" and first["creditDays"] == 30
    assert "createdBy" not in first and "isContactVerified" not in first
    inactive = asyncio.run(registry.execute_read_or_calc("get_vendors", {"is_active": 0}, _scope("vendor-master")))
    assert [v["vendorName"] for v in inactive["data"]["vendors"]] == ["Kashi Medicos"]
    assert seen[-1][1]["isActive"] == "0"


def test_vendor_changes_are_only_proposed_until_confirmed():
    registry, seen = _registry()
    res = asyncio.run(registry.execute_read_or_calc("set_vendor_status", {"vendorId": 11, "isActive": 0},
                                                    _scope("vendor-master")))
    assert res["error"] == "APPROVAL_REQUIRED" and res["requires_confirmation"] is True
    assert _saves(seen) == []


def test_deactivating_a_vendor_saves_the_whole_record_with_only_the_status_changed():
    registry, seen = _registry()
    out = asyncio.run(registry.adapter.execute_confirmed_write(_scope("vendor-master"), "set_vendor_status",
                                                               {"vendorId": 12, "vendorName": "SRP Pharma Distributors",
                                                                "isActive": 0}))
    assert out["executed"] is True
    (body,) = _saves(seen)
    assert body["isActive"] == 0 and body["vendorId"] == 12
    # Everything else is the vendor's own data, including a type other than Medical and its branches.
    assert body["typeId"] == 3 and body["type"] == "Both" and body["mappingBranch"] == "1"
    assert body["gstinNo"] == "09AAACS1234A1Z6" and body["creditDays"] is None and body["email"] == ""


def test_editing_a_vendor_changes_only_the_fields_asked():
    registry, seen = _registry()
    asyncio.run(registry.adapter.execute_confirmed_write(_scope("vendor-master"), "create_update_vendor",
                                                         {"vendorId": 11, "vendorName": "SRP Group",
                                                          "contactNo": "9123456780", "creditDays": 45}))
    (body,) = _saves(seen)
    assert body["contactNo"] == "9123456780" and body["creditDays"] == 45
    assert body["vendorName"] == "SRP Group" and body["dlno"] == "20B-UP-1101" and body["isActive"] == 1
    assert body["pincode"] == 221005 and body["mappingBranch"] == "1,2"


def test_a_new_vendor_needs_every_field_his_requires():
    registry, seen = _registry()
    with pytest.raises(ValueError, match="dlno"):
        asyncio.run(registry.adapter.execute_confirmed_write(_scope("vendor-master"), "create_update_vendor",
                                                             {"vendorName": "New Co", "contactNo": "9000000001",
                                                              "gstinNo": "09AAACN1234A1Z5"}))
    assert _saves(seen) == []


# ---------------- Chat: answered in code, no model ----------------

def test_list_vendors_is_answered_from_his_without_the_model():
    writes: list[tuple[str, dict[str, Any]]] = []
    model = FakeChatModel(["should not be asked"])
    with TestClient(app_with(model, _app_transport(writes))) as client:
        body = chat(client, "show all vendors", headers=STORE_KEEPER)
        inactive = chat(client, "list inactive vendors", headers=STORE_KEEPER)
    assert model.calls == []
    assert body["provider"] == "vendor_desk" and body["toolsUsed"] == ["get_vendors"]
    assert "SRP Group" in body["answer"] and "Kashi Medicos" in body["answer"] and "3 vendors" in body["answer"]
    assert "Kashi Medicos" in inactive["answer"] and "SRP Group" not in inactive["answer"]


def test_show_vendor_gives_its_details():
    writes: list[tuple[str, dict[str, Any]]] = []
    model = FakeChatModel(["should not be asked"])
    with TestClient(app_with(model, _app_transport(writes))) as client:
        body = chat(client, "show vendor Kashi Medicos details", headers=STORE_KEEPER)
    assert model.calls == []
    assert "21B-UP-1103" in body["answer"] and "Inactive" in body["answer"] and "15" in body["answer"]


def test_delete_vendor_marks_it_inactive_after_confirmation():
    writes: list[tuple[str, dict[str, Any]]] = []
    model = FakeChatModel(["should not be asked"])
    with TestClient(app_with(model, _app_transport(writes))) as client:
        body = chat(client, "delete vendor SRP Group", headers=STORE_KEEPER)
        preview = body["approvalPreview"]
        assert model.calls == [] and _saves(writes) == []
        assert preview["toolName"] == "set_vendor_status"
        assert preview["arguments"] == {"vendorId": 11, "vendorName": "SRP Group", "isActive": 0}
        assert "Inactive" in body["answer"] and "no delete" in body["answer"].casefold()
        confirm = client.post("/internal/workspace/approvals/confirm", headers=STORE_KEEPER,
                              json={"branchId": 1, "roleId": 5101, "approvalId": preview["approvalId"],
                                    "nonce": preview["nonce"], "confirmation": True})
    assert confirm.status_code == 200 and confirm.json()["status"] == "executed"
    (saved,) = _saves(writes)
    assert saved["vendorId"] == 11 and saved["isActive"] == 0


def test_a_name_matching_several_vendors_asks_which_one():
    writes: list[tuple[str, dict[str, Any]]] = []
    with TestClient(app_with(FakeChatModel([]), _app_transport(writes))) as client:
        body = chat(client, "deactivate vendor SRP", headers=STORE_KEEPER)
    assert body["approvalPreview"] is None
    assert "Deactivate vendor ID 11 (SRP Group)" in body["followUps"]
    assert "Deactivate vendor ID 12 (SRP Pharma Distributors)" in body["followUps"]


def test_edit_vendor_field_builds_a_confirmation_card_with_the_new_value():
    writes: list[tuple[str, dict[str, Any]]] = []
    with TestClient(app_with(FakeChatModel([]), _app_transport(writes))) as client:
        body = chat(client, "change contact number of vendor Kashi Medicos to 91234 56780", headers=STORE_KEEPER)
        bad = chat(client, "update vendor Kashi Medicos gstin to 12345", headers=STORE_KEEPER)
    preview = body["approvalPreview"]
    assert preview["toolName"] == "create_update_vendor"
    assert preview["arguments"] == {"vendorId": 13, "vendorName": "Kashi Medicos", "contactNo": "9123456780"}
    assert bad["approvalPreview"] is None and "15-character GSTIN" in bad["answer"]
    assert _saves(writes) == []


def test_vendor_named_by_its_bare_number_gets_the_edit_confirmation_card():
    # Owner's Hindi/English chat 2026-12-10: "vendor 12" was searched as a vendor named "12", nothing matched and the
    # local model answered "click Save yourself" (~40 s) instead of the desk's confirmation card.
    writes: list[tuple[str, dict[str, Any]]] = []
    model = FakeChatModel(["should not be asked"])
    with TestClient(app_with(model, _app_transport(writes))) as client:
        body = chat(client, "Change the contact number of vendor 12 to 9000000001", headers=STORE_KEEPER)
    assert model.calls == []
    assert body["provider"] == "vendor_desk"
    preview = body["approvalPreview"]
    assert preview["toolName"] == "create_update_vendor"
    assert preview["arguments"] == {"vendorId": 12, "vendorName": "SRP Pharma Distributors",
                                    "contactNo": "9000000001"}
    assert "press **Update**" in body["answer"]  # filled on screen (owner 2026-12-11); the card is the fallback
    assert _saves(writes) == []


def test_reactivating_an_inactive_vendor_is_offered():
    writes: list[tuple[str, dict[str, Any]]] = []
    with TestClient(app_with(FakeChatModel([]), _app_transport(writes))) as client:
        body = chat(client, "activate vendor Kashi Medicos", headers=STORE_KEEPER)
        already = chat(client, "activate vendor SRP Group", headers=STORE_KEEPER)
    assert body["approvalPreview"]["arguments"] == {"vendorId": 13, "vendorName": "Kashi Medicos", "isActive": 1}
    assert already["approvalPreview"] is None and "already Active" in already["answer"]


def test_a_role_without_vendor_master_is_refused_without_touching_his():
    writes: list[tuple[str, dict[str, Any]]] = []
    with TestClient(app_with(FakeChatModel([]), _app_transport(writes))) as client:
        body = chat(client, "delete vendor SRP Group")  # pharmacist mock role: Dashboard only
    assert body["approvalPreview"] is None
    assert "Vendor Master" in body["answer"] and "access" in body["answer"].casefold()
    assert writes == []


# ---------------- How staff actually ask ----------------

@pytest.mark.parametrize(("question", "expected"), [
    ("give me vendor list", ("list", "", None)),
    ("vender list dikhao", ("list", "", None)),
    ("kitne vendors hain", ("list", "", None)),
    ("show vendor details", ("list", "", None)),
    ("SRP Group vendor details", ("show", "SRP Group", None)),
    ("vendor SRP Group ki details batao", ("show", "SRP Group", None)),
    ("Show vendor ID 11 details", ("show", "", 11)),
    ("remove SRP Group vendor", ("deactivate", "SRP Group", None)),
    ("SRP Group vendor ko hatao", ("deactivate", "SRP Group", None)),
    ("mark vendor Kashi Medicos inactive", ("deactivate", "Kashi Medicos", None)),
    ("Deactivate vendor ID 11 (SRP Group)", ("deactivate", "", 11)),
    ("mark vendor Kashi Medicos as active", ("activate", "Kashi Medicos", None)),
    ("Edit vendor ID 13 (Kashi Medicos)", ("edit", "", 13)),
    # Live UI test 2026-12-09: "Supplier" in the vendor's own name was read as the word "vendor".
    ("delete vendor ZZ Test Lab Supplier", ("deactivate", "ZZ Test Lab Supplier", None)),
    # "vendor 12" with no "ID": the number is the vendor's ID, not a name (owner's chat 2026-12-10).
    ("Change the contact number of vendor 12 to 9000000001", ("edit", "", 12)),
    ("update vendor 12 phone to 9000000001", ("edit", "", 12)),
    ("show vendor 12 details", ("show", "", 12)),
    ("deactivate vendor 12", ("deactivate", "", 12)),
    # A name that only starts with a number stays a name.
    ("show vendor 24 Seven Pharma details", ("show", "24 Seven Pharma", None)),
    ("ZZ Test Lab Supplier vendor details", ("show", "ZZ Test Lab Supplier", None)),
])
def test_vendor_requests_are_read_from_everyday_wording(question: str, expected: tuple[str, str, int | None]):
    request = parse_vendor_request(question)
    assert request is not None and (request.action, request.name, request.vendor_id) == expected


@pytest.mark.parametrize("question", [
    "how do I deactivate a vendor?", "what is vendor master", "add new vendor SRP Group", "explain vendor fields",
    "which vendor supplies paracetamol", "open vendor master", "PO for vendor SRP Group",
])
def test_how_to_questions_and_other_vendor_talk_are_left_to_the_assistant(question: str):
    assert parse_vendor_request(question) is None


# ---------------- One field of a named vendor ----------------
# Live test 2026-12-11: "What is the GSTIN of Guru Medico?" went to the model (14 s) for a lookup.

@pytest.mark.parametrize(("question", "expected"), [
    ("What is the GSTIN of Kashi Medicos?", ("gstinNo", "Kashi Medicos", None, False)),
    ("GSTIN of Guru Medico", ("gstinNo", "Guru Medico", None, False)),
    ("what's the drug licence number of SRP Group", ("dlno", "SRP Group", None, False)),
    ("Kashi Medicos ka GSTIN kya hai", ("gstinNo", "Kashi Medicos", None, False)),
    ("SRP Group ke credit days batao", ("creditDays", "SRP Group", None, False)),
    ("tell me the contact number of vendor SRP Group", ("contactNo", "SRP Group", None, True)),
    ("contact number of vendor 12", ("contactNo", "", 12, True)),
    ("vendor 13 ka email kya hai?", ("email", "", 13, True)),
    ("What is SRP Group's address?", ("address", "SRP Group", None, False)),
])
def test_field_questions_name_the_vendor_and_the_field(question: str, expected: tuple[str, str, int | None, bool]):
    request = parse_field_question(question)
    assert request is not None and request.field is not None
    assert (request.field.key, request.name, request.vendor_id, request.explicit) == expected


@pytest.mark.parametrize("question", [
    "how do I change the GSTIN of a vendor?", "change GSTIN of vendor 12 to 09AAACS1234A1Z5",
    "what is GSTIN", "what is the GSTIN of our hospital", "GSTIN of my branch",
    "what is the full form of GSTIN", "contact number of the patient",
])
def test_other_questions_about_fields_are_left_to_the_assistant(question: str):
    assert parse_field_question(question) is None


def test_field_questions_are_answered_from_his_without_the_model():
    writes: list[tuple[str, dict[str, Any]]] = []
    model = FakeChatModel(["should not be asked"])
    with TestClient(app_with(model, _app_transport(writes))) as client:
        gstin = chat(client, "What is the GSTIN of Kashi Medicos?", headers=STORE_KEEPER)
        typo = chat(client, "drug licence of Kashi Medicoss", headers=STORE_KEEPER)
        empty = chat(client, "email of vendor 13", headers=STORE_KEEPER)
        missing = chat(client, "What is the GSTIN of Guru Medico?", headers=STORE_KEEPER)
        several = chat(client, "GSTIN of SRP", headers=STORE_KEEPER)
    assert model.calls == []
    assert gstin["provider"] == "vendor_desk" and "09AAACK1234A1Z7" in gstin["answer"]
    assert "Kashi Medicos" in gstin["answer"] and "SRP" not in gstin["answer"]
    assert "21B-UP-1103" in typo["answer"]
    assert "no email" in empty["answer"].casefold()
    assert "Guru Medico" in missing["answer"] and "no vendor" in missing["answer"].casefold()
    assert "Show all vendors" in missing["followUps"]
    assert "09AAACS1234A1Z5" in several["answer"] and "09AAACS1234A1Z6" in several["answer"]
    assert writes == [] or all(path == LIST_PATH for path, _ in writes)


def test_a_common_field_of_an_unknown_name_goes_to_the_assistant():
    # "contact number of Ramesh" may be a patient: without the word "vendor" only a real vendor name is answered here.
    writes: list[tuple[str, dict[str, Any]]] = []
    model = FakeChatModel(["Which Ramesh do you mean?"])
    with TestClient(app_with(model, _app_transport(writes))) as client:
        body = chat(client, "what is the contact number of Ramesh Kumar", headers=STORE_KEEPER)
        known = chat(client, "what is the contact number of SRP Group", headers=STORE_KEEPER)
    assert body["provider"] != "vendor_desk"
    assert known["provider"] == "vendor_desk" and "9876500011" in known["answer"]


def test_field_questions_need_vendor_master_access():
    writes: list[tuple[str, dict[str, Any]]] = []
    with TestClient(app_with(FakeChatModel(["x"]), _app_transport(writes))) as client:
        body = chat(client, "What is the GSTIN of Kashi Medicos?")  # pharmacist mock role: Dashboard only
    assert "09AAACK1234A1Z7" not in body["answer"]
    assert writes == []


# ---------------- On screen: the assistant opens the vendor and fills the change (owner 2026-12-11) ----------------

def _screen_steps(body: dict[str, Any]) -> list[tuple[str, Any]]:
    return [(a["type"], a.get("route") or a.get("label") or a.get("query") or a.get("fields"))
            for a in body.get("uiActions") or []]


def test_a_vendor_edit_is_filled_on_screen_and_the_card_is_only_a_fallback():
    # Owner decision 2026-12-11: edits happen on the screen like the demo video; the user presses Update.
    writes: list[tuple[str, dict[str, Any]]] = []
    with TestClient(app_with(FakeChatModel([]), _app_transport(writes))) as client:
        body = chat(client, "change contact number of vendor Kashi Medicos to 9123456780", headers=STORE_KEEPER)
    assert _screen_steps(body) == [
        ("navigate", "vendor-master"),
        ("click_button", "View Vendors"),
        ("search_list", "Kashi Medicos"),
        ("click_row_action", "Edit"),
        ("fill_fields", {"Contact Number": "9123456780"}),
    ]
    assert body["uiActions"][3]["match"] == "Kashi Medicos"
    assert body["approvalPreview"]["deferred"] is True  # shown only if the screen could not be filled
    assert body["approvalPreview"]["arguments"]["contactNo"] == "9123456780"
    assert "press **Update**" in body["answer"] and "Please confirm below" not in body["answer"]
    assert _saves(writes) == []


def test_deactivating_a_vendor_on_screen_sets_its_status_field():
    with TestClient(app_with(FakeChatModel([]), _app_transport([]))) as client:
        body = chat(client, "deactivate vendor SRP Group", headers=STORE_KEEPER)
    assert _screen_steps(body)[-1] == ("fill_fields", {"Status": "Inactive"})
    assert body["approvalPreview"]["toolName"] == "set_vendor_status" and body["approvalPreview"]["deferred"]


def test_an_invalid_value_gets_neither_screen_actions_nor_a_card():
    with TestClient(app_with(FakeChatModel([]), _app_transport([]))) as client:
        body = chat(client, "update vendor Kashi Medicos gstin to 12345", headers=STORE_KEEPER)
    assert not body.get("uiActions") and body["approvalPreview"] is None


def test_the_assistant_never_clicks_save_or_update_for_a_vendor():
    with TestClient(app_with(FakeChatModel([]), _app_transport([]))) as client:
        body = chat(client, "change contact number of vendor Kashi Medicos to 9123456780", headers=STORE_KEEPER)
    labels = [str(a.get("label") or "").casefold() for a in body["uiActions"]]
    assert not {"save", "update", "confirm", "delete"} & set(labels)


def test_screen_labels_are_the_ones_on_the_vendor_form():
    with TestClient(app_with(FakeChatModel([]), _app_transport([]))) as client:
        gst = chat(client, "update vendor Kashi Medicos gstin to 09AAACK1234A1Z9", headers=STORE_KEEPER)
    assert _screen_steps(gst)[-1] == ("fill_fields", {"GSTIN Number": "09AAACK1234A1Z9"})


def test_an_update_button_click_is_never_passed_to_the_screen():
    # The vendor form's own button reads "Update" in edit mode; only "Update User" was blocked before 2026-12-11.
    from his_ai.workflow_engine import sanitize_ui_actions
    actions = sanitize_ui_actions([{"type": "click_button", "label": "Update"},
                                   {"type": "click_button", "label": "View Vendors"}], {"vendor-master"})
    assert actions == [{"type": "click_button", "label": "View Vendors"}]
