"""'Open <screen>' answers at once with a navigate action (live test 2026-12-10: 26 s through the model, no action)."""

from __future__ import annotations

from fastapi.testclient import TestClient

from his_ai.his_adapter import MenuPage
from his_ai.navigation import navigation_target
from tests.test_agent_loop import ADMIN, FakeChatModel, app_with, chat

PAGES = {
    "patient-registration": MenuPage("patient-registration", "Patient Registration", "Front Office"),
    "opd-billing": MenuPage("opd-billing", "OPD Billing", "Billing"),
    "ipd-billing": MenuPage("ipd-billing", "IPD Billing", "Billing"),
    "vendor-master": MenuPage("vendor-master", "Vendor Master", "Store"),
}


def test_navigation_target_matches_titles_and_hinglish():
    assert navigation_target("Open patient registration", PAGES) == ["patient-registration"]
    assert navigation_target("go to the Vendor Master screen", PAGES) == ["vendor-master"]
    assert navigation_target("take me to opd billing page", PAGES) == ["opd-billing"]
    assert navigation_target("vendor master kholo", PAGES) == ["vendor-master"]
    # Speech-to-text often drops the "h" or joins "khol do" (voice test 2026-12-11: "Vendor master kolo").
    assert navigation_target("Vendor master kolo.", PAGES) == ["vendor-master"]
    assert navigation_target("vendor master kholdo", PAGES) == ["vendor-master"]
    # "vendor page open" (owner's chat 2026-12-11) gave a screen guide instead of opening it.
    assert navigation_target("vendor page open", PAGES) == ["vendor-master"]
    assert navigation_target("Vendor master open kar do", PAGES) == ["vendor-master"]
    assert navigation_target("Open billing", PAGES) == ["opd-billing", "ipd-billing"]  # ambiguous: choices


def test_navigation_target_ignores_other_questions():
    assert navigation_target("How do I open patient registration?", PAGES) == []
    assert navigation_target("Open payroll", PAGES) == []  # not in this user's menu
    assert navigation_target("Open a new GRN for vendor 2 with 10 strips", PAGES) == []


def test_open_screen_navigates_without_the_model():
    model = FakeChatModel([])
    with TestClient(app_with(model)) as client:
        body = chat(client, "Open patient registration", headers=ADMIN)
    assert model.calls == []
    assert body["uiActions"] == [{"type": "navigate", "route": "patient-registration", "title": "Patient Registration"}]
    assert "Patient Registration" in body["answer"]
