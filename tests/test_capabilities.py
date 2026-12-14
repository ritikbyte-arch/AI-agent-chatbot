"""Phase 2: "what can you do?" comes from the capability registry and the role's menu, never from the model."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from his_ai.capabilities import asks_capabilities, capability_answer, screen_hints
from tests.test_agent_loop import FakeChatModel, app_with, chat
from tests.test_vendor_tools import STORE_ADMIN, _app_transport

PHARMACIST = {"Authorization": "Bearer valid-pharmacist"}


@pytest.mark.parametrize(("question", "asks"), [
    ("what can you do for me?", True), ("What can you help me with?", True), ("what can I ask you", True),
    ("aap kya kya kar sakti ho", True), ("how can you help", True),
    ("what can you do about the expired stock in batch B-12?", True),
    ("what is GRN", False), ("can you open vendor master", False), ("what can I enter in credit days", False),
])
def test_recognises_the_question(question, asks):
    assert asks_capabilities(question) is asks


def test_lists_only_the_roles_screens_and_never_claims_to_press_save():
    text, follow = capability_answer({"vendor-master": "Medical Vendor Master", "dashboard": "Dashboard"},
                                     ["Vendor list"], "vendor-master", hinglish=False)
    assert "Medical Vendor Master" in text and "Purchase Order" not in text and "Patient" not in text
    assert "never press Save" in text and follow == ["change SRP Group pincode to 221405"]
    assert screen_hints(["dashboard", "purchase-order"]) == {
        "purchase-order": "start a PO for a vendor and fill item rows with quantities"}


def test_the_chat_answers_in_code_for_the_users_role():
    model = FakeChatModel(["should not be used"])
    with TestClient(app_with(model, _app_transport([]))) as client:
        admin = chat(client, "what can you do for me?", headers=STORE_ADMIN)
    with TestClient(app_with(FakeChatModel([]))) as client:
        pharmacist = chat(client, "what can you do for me?", headers=PHARMACIST)
    assert model.calls == [] and admin["provider"] == "capabilities"
    assert "Medical Vendor Master" in admin["answer"]
    assert "Vendor Master" not in pharmacist["answer"] and "Stock" in pharmacist["answer"]
