"""Screen review: the agent checks the open form like a support engineer, without reading any value (2026-12-08)."""

from __future__ import annotations

from his_ai.screen_review import asks_screen_review, review_screen

GUIDES = {
    "vendor-master": {
        "title": "Vendor Master", "module": "Pharmacy & Procurement",
        "rules": [
            {"field": "Vendor Name", "messages": ["Vendor name is required"]},
            {"field": "Contact No", "messages": ["Contact number is required", "Contact number must be 10 digits"]},
            {"field": "Credit Days", "messages": ["Credit days cannot exceed 365"]},
        ],
    },
    "store-item-master": {"title": "Store Item Master"},
}
MENU = {"vendor-master": {"title": "Vendor Master"}, "store-item-master": {"title": "Store Item Master"}}


def ui(fields, errors=(), buttons=("Save",)):
    return {"screenTitle": "Medical Vendor Master", "visibleButtons": list(buttons),
            "validationErrors": list(errors), "visibleFields": [
                {"label": label, "required": required, "filled": filled} for label, required, filled in fields]}


def test_review_requests_in_english_and_hinglish():
    for q in ("review my form", "Can you check this form before I save?", "why can't I save?",
              "save nahi ho raha", "what's missing on this screen", "is form mein kya galat hai",
              "what is wrong here"):
        assert asks_screen_review(q), q
    for q in ("how many admissions today", "train me on vendor master", "what is GSTIN",
              "what is pending in approvals", "check stock of this item", "check my access"):
        assert not asks_screen_review(q), q


def test_review_explains_screen_errors_and_lists_empty_required_fields():
    answer, follow_ups = review_screen(
        "vendor-master",
        ui([("Vendor Name", True, True), ("Contact Number", True, True), ("Drug Licence No.", True, False),
            ("GSTIN Number", True, False), ("Email", False, False)],
           errors=["Contact number must be 10 digits"]),
        MENU, GUIDES)
    assert "1 error on the screen" in answer
    assert "**Contact No**: Contact number must be 10 digits" in answer
    assert "2 required fields are still empty: **Drug Licence No.**, **GSTIN Number**" in answer
    assert "Email" not in answer.split("Next")[0]  # optional fields are not nagged about
    assert "Don't click **Save** yet" in answer
    assert follow_ups[0] == "Explain the Drug Licence No. field"


def test_a_complete_form_points_to_the_screens_own_save_and_the_next_process_step():
    answer, follow_ups = review_screen(
        "vendor-master", ui([("Vendor Name", True, True), ("Contact Number", True, True)]), MENU, GUIDES)
    assert "All 2 required fields are filled and the screen shows no errors" in answer
    assert "Click **Save** on the screen" in answer and "I never save for you" in answer
    assert "Credit days cannot exceed 365" in answer  # format rules worth a last look
    assert "**Store Item Master** (step 2 of 8 in Purchase request to stock)" in answer
    assert "Give me Store Item Master training" in follow_ups


def test_review_needs_an_open_form_and_answers_in_hinglish():
    answer, _ = review_screen("vendor-master", None, MENU, GUIDES)
    assert "open the form" in answer
    hinglish, _ = review_screen("vendor-master", ui([("Vendor Name", True, False)]), MENU, GUIDES, hinglish=True)
    assert "abhi khali hai" in hinglish


def test_chat_reviews_the_open_form_without_a_model_call():
    from fastapi.testclient import TestClient

    from tests.test_agent_loop import PHARMACIST, FakeChatModel, app_with, chat

    model = FakeChatModel(["unused"])
    with TestClient(app_with(model)) as client:
        reply = chat(client, "why can't I save this?", headers=PHARMACIST, contextRoute="stock-receiving",
                     uiContext={"screenTitle": "Medical Stock Receiving", "visibleButtons": ["Save Draft", "Post"],
                                "visibleFields": [{"label": "Vendor", "required": True, "filled": False},
                                                  {"label": "Invoice No", "required": True, "filled": True}]})
    assert reply["provider"] == "screen_review" and not model.calls
    assert "1 required field is still empty: **Vendor**" in reply["answer"]
    assert "Don't click **Save Draft** yet" in reply["answer"]
