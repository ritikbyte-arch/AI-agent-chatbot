"""Phase 4 multi-step: a PO from low-stock items or approved PRs uses the screen's own buttons; the user saves."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from his_ai.intent import Intent, desk_commands
from his_ai.po_desk import PR_BUTTON, ROL_BUTTON, parse_po_source
from tests.test_agent_loop import FakeChatModel, app_with, chat
from tests.test_intent import JsonModel
from tests.test_po_desk import BUYER, NO_PO, _transport


@pytest.mark.parametrize(("question", "expected"), [
    ("check low stock and prepare a PO", ("rol", "")),
    ("create PO for low stock items from vendor SRP Group", ("rol", "SRP Group")),
    ("order the items below reorder level", ("rol", "")),
    ("can you prepare a PO for low stock items?", ("rol", "")),
    ("PO banao low stock items ka", ("rol", "")),
    ("make a PO from approved PRs", ("pr", "")),
    ("list pending PRs for PO", None),
    ("how do I make a PO from PRs?", None),
    ("reorder level kya hota hai", None),
    ("low stock medicines", None),
    ("create PO for vendor SRP Group: crocin 200", None),
    # "with/from <vendor>" at the end names the supplier (held-out miss h-ms-01, 2026-12-12)
    ("find low stock items and create a PO for them with SRP Group", ("rol", "SRP Group")),
    ("prepare a PO for low stock items from Kashi Medicos", ("rol", "Kashi Medicos")),
    ("prepare a PO for the low stock items from the store", ("rol", "")),
])
def test_recognises_po_chains(question, expected):
    assert parse_po_source(question) == expected


def _ask(question, headers=BUYER, model=None):
    with TestClient(app_with(model or FakeChatModel(["not used"]), _transport())) as client:
        return chat(client, question, headers=headers)


def test_low_stock_po_presses_get_item_by_rol_and_never_save():
    body = _ask("check low stock and prepare a PO")
    actions = body["uiActions"]
    assert actions[0]["type"] == "navigate" and actions[0]["route"] == "purchase-order"
    assert actions[-1] == {"type": "click_button", "label": ROL_BUTTON}
    assert not [a for a in actions if a.get("label") in ("Save", "Create", "Update")]
    assert "press **Save**" in body["answer"] and body["approvalPreview"] is None


def test_low_stock_po_for_a_vendor_sets_po_by_supplier_first():
    actions = _ask("create PO for low stock items from vendor SRP Group")["uiActions"]
    assert {"type": "fill_fields", "fields": {"Type": "PO By Supplier", "Vendor": "SRP Group"}} in actions
    assert actions.index({"type": "click_button", "label": ROL_BUTTON}) == len(actions) - 1


def test_po_from_approved_prs_opens_check_purchase_request():
    actions = _ask("make a PO from approved PRs")["uiActions"]
    assert actions[1:] == [{"type": "fill_fields", "fields": {"Type": "PO By PR"}},
                           {"type": "click_button", "label": PR_BUTTON}]


def test_a_role_without_purchase_order_gets_no_actions():
    body = _ask("check low stock and prepare a PO", headers=NO_PO)
    assert body["uiActions"] == [] and "access" in body["answer"]


def test_the_intent_reader_routes_paraphrases_to_the_chain():
    assert desk_commands(Intent.model_validate({"intent": "purchase_order", "source": "pr"}), {}) == [
        "prepare a PO from approved purchase requests"]
    model = JsonModel([{"intent": "purchase_order", "source": "rol"}])
    body = _ask("we are running short on medicines, sort out the order", model=model)
    assert body["uiActions"][-1] == {"type": "click_button", "label": ROL_BUTTON}


def test_the_model_cannot_invent_a_po_source_the_user_never_mentioned():
    """Held-out miss h-fu-02: "aur ors 15 bhi" was read as "PO from PRs" and pressed Check Purchase Request."""
    model = JsonModel([{"intent": "purchase_order", "source": "pr", "items": [{"name": "ors", "qty": 15}]}])
    body = _ask("aur ors 15 bhi", model=model)
    assert {"type": "click_button", "label": PR_BUTTON} not in body["uiActions"]
    assert any(a["type"] == "fill_row" and a["item"] == "ors" for a in body["uiActions"])


@pytest.mark.parametrize(("question", "source", "stated"), [
    ("we are running short on medicines, sort out the order", "rol", True),
    ("dawai khatam ho rahi hai, order bana do", "rol", True),
    ("make an order from the approved indents", "pr", True),
    ("aur ors 15 bhi", "pr", False),
    ("order crocin 50", "rol", False),
])
def test_po_source_must_be_stated_by_the_user(question, source, stated):
    from his_ai.po_desk import po_source_stated
    assert po_source_stated(question, source) is stated
