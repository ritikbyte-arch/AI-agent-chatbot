"""Purchase Order rows typed into the screen (owner decisions 2026-12-11: the AI fills, the user presses Save).

The parser runs in code (no model), RBAC comes from the role's menu, and the assistant never clicks Save.
"""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from his_ai.po_desk import parse_po_request
from his_ai.workflow_engine import sanitize_ui_actions
from tests.test_agent_loop import FakeChatModel, app_with, chat
from tests.test_chat_continuity import _GenerateOnlyModel
from tests.test_enterprise_agent import build_his_mock

BUYER = {"Authorization": "Bearer valid-buyer"}
NO_PO = {"Authorization": "Bearer valid-pharmacist"}


def _transport():
    return build_his_mock(token_routes={
        "Bearer valid-buyer": [
            {"tabId": 1, "subMenuName": "Dashboard", "url": "/dashboard"},
            {"tabId": 2, "subMenuName": "Purchase Order", "url": "/purchase-order"},
        ],
        "Bearer valid-pharmacist": [{"tabId": 1, "subMenuName": "Dashboard", "url": "/dashboard"}],
    })


def _items(text: str) -> list[tuple[str, dict[str, str]]]:
    req = parse_po_request(text)
    assert req is not None, text
    return [(i.name, i.values) for i in req.items]


# ---------------- Parsing ----------------

@pytest.mark.parametrize(("text", "vendor", "items"), [
    ("create PO for vendor rrb: paracetamol 100, dolo 650 qty 50", "rrb",
     [("paracetamol", {"QTY": "100"}), ("dolo 650", {"QTY": "50"})]),
    ("add paracetamol 100 and azithral 500 x 20 to the purchase order", "",
     [("paracetamol", {"QTY": "100"}), ("azithral 500", {"QTY": "20"})]),
    ("rrb vendor ka PO banao: crocin 30 strips", "rrb", [("crocin", {"QTY": "30"})]),
    ("PO me cetrizine 200 add karo", "", [("cetrizine", {"QTY": "200"})]),
    ("make a purchase order for supplier SRP Group with pan 40 50 qty, ors 10 @ 18.5", "SRP Group",
     [("pan 40", {"QTY": "50"}), ("ors", {"QTY": "10", "Rate": "18.5"})]),
    ("create PO for vendor rrb", "rrb", []),
])
def test_po_requests_are_read_into_vendor_and_rows(text, vendor, items):
    req = parse_po_request(text)
    assert req is not None
    assert req.vendor == vendor
    assert [(i.name, i.values) for i in req.items] == items


@pytest.mark.parametrize("text", [
    "how do I create a purchase order?",
    "what is PO",
    "show pending POs",
    "approve PO 12",
    "list purchase orders of this month",
    "add new vendor Test Pharma contact 9876500099",
    "add paracetamol 100",  # no PO named: could be a sale or a GRN
    "PO status for rrb",
])
def test_questions_and_other_screens_are_not_taken_for_a_po(text):
    assert parse_po_request(text) is None


def test_at_most_eight_rows_are_filled_at_once():
    text = "create po: " + ", ".join(f"item{n} {n + 1}" for n in range(10))
    assert len(_items(text)) == 8


# ---------------- Screen actions ----------------

def test_a_po_request_opens_the_screen_sets_the_vendor_and_fills_each_row():
    with TestClient(app_with(FakeChatModel([]), _transport())) as client:
        body = chat(client, "create PO for vendor rrb: paracetamol 100, dolo 650 qty 50", headers=BUYER)
    assert body["uiActions"] == [
        {"type": "navigate", "route": "purchase-order", "title": "Purchase Order"},
        {"type": "fill_fields", "fields": {"Type": "PO By Supplier", "Vendor": "rrb"}},
        {"type": "fill_row", "item": "paracetamol", "values": {"QTY": "100"}},
        {"type": "fill_row", "item": "dolo 650", "values": {"QTY": "50"}},
    ]
    assert "**Save**" in body["answer"] and "rrb" in body["answer"]
    assert body.get("approvalPreview") in (None, {})


def test_without_a_vendor_the_rows_keep_their_own_vendor():
    with TestClient(app_with(FakeChatModel([]), _transport())) as client:
        body = chat(client, "add paracetamol 100 to the purchase order", headers=BUYER)
    kinds = [a["type"] for a in body["uiActions"]]
    assert kinds == ["navigate", "fill_row"]


def test_a_role_without_purchase_order_gets_no_actions():
    with TestClient(app_with(FakeChatModel([]), _transport())) as client:
        body = chat(client, "create PO for vendor rrb: paracetamol 100", headers=NO_PO)
    assert body["uiActions"] == []
    assert "Purchase Order" in body["answer"] and "access" in body["answer"]


def test_po_rows_work_when_guided_workflows_run_first():
    with TestClient(app_with(_GenerateOnlyModel(), _transport())) as client:
        body = chat(client, "PO me cetrizine 200 add karo", headers=BUYER)
    assert {"type": "fill_row", "item": "cetrizine", "values": {"QTY": "200"}} in body["uiActions"]


def test_hinglish_reply_uses_the_female_form():
    with TestClient(app_with(FakeChatModel([]), _transport())) as client:
        body = chat(client, "rrb vendor ka PO banao: crocin 30 strips", headers=BUYER, language="hinglish")
    assert "rahi hoon" in body["answer"]


# ---------------- Sanitizer ----------------

def test_fill_row_is_cleaned_and_never_carries_a_password():
    acts: list[dict[str, Any]] = [{"type": "fill_row", "item": " paracetamol ",
                                   "values": {"QTY": "100", "password": "x", "Rate": " 2.5 "}},
                                  {"type": "fill_row", "item": "", "values": {"QTY": "1"}}]
    assert sanitize_ui_actions(acts, set()) == [
        {"type": "fill_row", "item": "paracetamol", "values": {"QTY": "100", "Rate": "2.5"}}]


def test_a_full_po_fits_in_the_action_list():
    acts = [{"type": "navigate", "route": "purchase-order"}, {"type": "fill_fields", "fields": {"Vendor": "rrb"}},
            *({"type": "fill_row", "item": f"item{n}", "values": {"QTY": "1"}} for n in range(8))]
    assert len(sanitize_ui_actions(acts, {"purchase-order"})) == 10


def test_the_pick_one_button_text_is_read_back_into_one_row():
    # The panel's buttons after "several items match" (live test 2026-12-11: "dolo" matched five items).
    assert _items("Add DOLO 650MG TAB qty 50 to the PO") == [("DOLO 650MG TAB", {"QTY": "50"})]
    assert _items("Add DOLO 650MG TAB to the PO") == [("DOLO 650MG TAB", {})]
