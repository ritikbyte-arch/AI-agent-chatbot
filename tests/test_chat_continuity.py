"""Owner's vendor chat, 2026-12-10: follow-ups, field meanings, cancel/resume and honest answers.

Each test replays a turn that failed in that chat. Every case here is answered in code (no model call), so it
also stays fast.
"""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from his_ai.enterprise_agent import _without_false_change_claims, relevant_hits
from his_ai.field_glossary import meaning, meaning_answer
from his_ai.guided_form import FormTarget, advance, detect_form_target
from his_ai.screen_review import asks_screen_review
from his_ai.vendor_desk import parse_vendor_followup, parse_vendor_request
from tests.test_agent_loop import FakeChatModel, app_with, chat
from tests.test_vendor_tools import STORE_ADMIN, STORE_KEEPER, _app_transport, _saves

ROUTES = {"dashboard": {"title": "Dashboard"}, "vendor-master": {"title": "Medical Vendor Master"}}
VENDOR = FormTarget("vendor-master", "Medical Vendor Master")
# The labels the live Vendor Master screen reports (owner's screen, 2026-12-10).
SCREEN: dict[str, Any] = {
    "screenTitle": "Medical Vendor Master",
    "visibleFields": [
        {"label": "Vendor Name", "required": True, "fieldType": "text"},
        {"label": "Contact Number", "required": True, "fieldType": "tel"},
        {"label": "Email", "required": False, "fieldType": "email"},
        {"label": "Drug Licence No.", "required": True, "fieldType": "text", "hint": "20B / 21B"},
        {"label": "GSTIN Number", "required": True, "fieldType": "text"},
        {"label": "Credit Days", "required": False, "fieldType": "number"},
        {"label": "Status", "required": True, "fieldType": "dropdown", "options": ["Active", "Inactive"],
         "filled": True},
    ],
    "visibleButtons": ["Save", "Reset"],
}


def screen_with(filled: dict[str, str]) -> dict[str, Any]:
    return {**SCREEN, "visibleFields": [{**f, "filled": bool(f.get("filled")) or f["label"] in filled}
                                        for f in SCREEN["visibleFields"]]}


# ---------------- Vendor names inside everyday sentences ----------------

@pytest.mark.parametrize(("question", "name"), [
    ("mujhe aj Surgical & Drug House vendor ka detail do", "aj Surgical & Drug House"),
    ("give details of aj Surgical & Drug House vendor", "aj Surgical & Drug House"),
    ("Kashi Medicos Distributors ke vendor ka detail do", "Kashi Medicos Distributors"),
])
def test_filler_words_are_not_part_of_the_vendor_name(question: str, name: str):
    request = parse_vendor_request(question)
    assert request is not None and request.action == "show" and request.name == name


def test_a_misspelt_vendor_name_finds_the_closest_vendor():
    model = FakeChatModel(["should not be asked"])
    with TestClient(app_with(model, _app_transport([]))) as client:
        body = chat(client, "show vendor Kashi Medicoss details", headers=STORE_KEEPER)
    assert model.calls == []
    assert "Kashi Medicos" in body["answer"] and "21B-UP-1103" in body["answer"]


# ---------------- "their", "it": the vendor just shown ----------------

@pytest.mark.parametrize(("question", "action", "field", "value"), [
    ("update their mobile no to 8808805048", "edit", "contactNo", "8808805048"),
    ("change its gstin to 09AAACK1234A1Z8", "edit", "gstinNo", "09AAACK1234A1Z8"),
    ("update contact number to 9123456780", "edit", "contactNo", "9123456780"),
    ("deactivate it", "deactivate", None, ""),
    # Owner's chat 2026-12-11, after "Edit vendor ID 15 (rrb)" asked what to change.
    ("change contact number , to this number 8808805045", "edit", "contactNo", "8808805045"),
    ("change contact no to 8808805048", "edit", "contactNo", "8808805048"),
    ("Change the contact number to the number 8808805048.", "edit", "contactNo", "8808805048"),
    ("delete this vendor", "deactivate", None, ""),
])
def test_follow_ups_about_the_vendor_just_shown_are_understood(question: str, action: str, field: str | None,
                                                              value: str):
    request = parse_vendor_followup(question)
    assert request is not None and request.action == action and request.value == value
    assert (request.field.key if request.field else None) == field


def test_follow_up_edit_uses_the_vendor_just_shown_and_asks_for_confirmation():
    writes: list[tuple[str, dict[str, Any]]] = []
    model = FakeChatModel(["should not be asked"])
    with TestClient(app_with(model, _app_transport(writes))) as client:
        shown = chat(client, "Kashi Medicos vendor ka detail do", headers=STORE_KEEPER)
        edit = chat(client, "update their mobile no to 8808805048", headers=STORE_KEEPER,
                    conversationId=shown["conversationId"])
    assert model.calls == []
    assert edit["approvalPreview"]["toolName"] == "create_update_vendor"
    assert edit["approvalPreview"]["arguments"]["vendorId"] == 13
    assert edit["approvalPreview"]["arguments"]["contactNo"] == "8808805048"
    assert _saves(writes) == []  # nothing is written until the user confirms the card


def test_a_follow_up_without_a_vendor_shown_is_not_guessed():
    assert parse_vendor_followup("update their mobile no to 8808805048") is not None
    model = FakeChatModel(["Which vendor do you mean?"])
    with TestClient(app_with(model, _app_transport([]))) as client:
        body = chat(client, "update their mobile no to 8808805048", headers=STORE_KEEPER)
    assert body.get("approvalPreview") is None


# ---------------- Field meanings ----------------

def test_field_meanings_are_real_explanations():
    assert "licence" in (meaning("Drug Licence No.") or "").casefold()
    assert "20B" in (meaning("Drug Licence No.") or "")
    assert "GST" in (meaning("GSTIN Number") or "")
    assert meaning("Spaceship Colour") is None


def test_explain_this_field_gives_the_meaning_inside_the_form():
    state = {"Vendor Name": "guru medico", "Contact Number": "8808805049", "__expectedField": "Drug Licence No.",
             "__title": "Medical Vendor Master"}
    screen = screen_with({"Vendor Name": "x", "Contact Number": "x"})
    for question in ("Explain this field", "what is drug licence no means"):
        out = advance(question=question, language="en", target=VENDOR, current_route="vendor-master",
                      ui_context=screen, active=state)
        assert "20B" in out.answer and "licence" in out.answer.casefold() and "sell" in out.answer.casefold()
        assert out.state is not None and out.state["__expectedField"] == "Drug Licence No."
        assert "Drug Licence No." not in (out.ui_actions[0]["fields"] if out.ui_actions else {})


def test_meaning_questions_outside_a_form_are_answered_without_the_model():
    assert meaning_answer("what is drug lincence means", "en") is not None
    assert meaning_answer("show all vendors", "en") is None
    model = FakeChatModel(["should not be asked"])
    with TestClient(app_with(model, _app_transport([]))) as client:
        body = chat(client, "what is drug licence means", headers=STORE_KEEPER)
    assert model.calls == [] and "licence" in body["answer"].casefold()


# ---------------- Filling by label, cancel and resume ----------------

def test_a_value_named_by_its_label_fills_that_field():
    state = {"Vendor Name": "guru medico", "Contact Number": "8808805049", "__expectedField": "Drug Licence No.",
             "__title": "Medical Vendor Master"}
    out = advance(question="add drug licence is 40G", language="en", target=VENDOR, current_route="vendor-master",
                  ui_context=screen_with({"Vendor Name": "x", "Contact Number": "x"}), active=state)
    assert out.ui_actions[0]["fields"] == {"Drug Licence No.": "40G"}


def test_start_filling_missing_fields_starts_the_form_on_the_open_screen():
    for question in ("ok, then start filling my missing field", "fill the remaining fields"):
        assert detect_form_target(question, "vendor-master", SCREEN, ROUTES) == VENDOR, question


def test_what_is_remaining_on_my_screen_is_a_screen_review():
    assert asks_screen_review("how my fileld i fill now, what is remaining on my screen")
    assert asks_screen_review("which fields are left")


def test_cancelled_form_can_be_resumed_where_it_stopped():
    model = FakeChatModel(["should not be asked"])
    screen = screen_with({})
    with TestClient(app_with(model, _app_transport([]))) as client:
        opened = chat(client, "add new vendor", headers=STORE_KEEPER, contextRoute="vendor-master", uiContext=screen)
        conv = {"conversationId": opened["conversationId"], "contextRoute": "vendor-master"}
        named = chat(client, "guru medico", headers=STORE_KEEPER, uiContext=screen, **conv)
        assert "Contact Number" in named["answer"]
        after_name = screen_with({"Vendor Name": "guru medico"})
        cancelled = chat(client, "Cancel workflow", headers=STORE_KEEPER, uiContext=after_name, **conv)
        assert "Resume form" in cancelled["followUps"]
        resumed = chat(client, "Resume form", headers=STORE_KEEPER, uiContext=after_name, **conv)
    assert model.calls == []
    assert "Contact Number" in resumed["answer"] and "guru medico" in resumed["answer"]
    assert "Resume form" not in str(resumed.get("uiActions"))


def test_a_value_for_the_open_screen_after_cancel_resumes_the_form():
    model = FakeChatModel(["should not be asked"])
    with TestClient(app_with(model, _app_transport([]))) as client:
        opened = chat(client, "add new vendor", headers=STORE_KEEPER, contextRoute="vendor-master",
                      uiContext=screen_with({}))
        conv = {"conversationId": opened["conversationId"], "contextRoute": "vendor-master"}
        chat(client, "Cancel workflow", headers=STORE_KEEPER, uiContext=screen_with({}), **conv)
        filled = chat(client, "add drug licence is 40G", headers=STORE_KEEPER, uiContext=screen_with({}), **conv)
    assert model.calls == []
    fills = [a for a in filled.get("uiActions") or [] if a["type"] == "fill_fields"]
    assert fills and fills[0]["fields"] == {"Drug Licence No.": "40G"}


# ---------------- Honest answers and relevant sources ----------------

def test_a_model_claim_that_the_vendor_is_saved_is_replaced():
    out = _without_false_change_claims("All required fields are filled. The vendor is now saved in the system.", False)
    assert out.startswith("**Nothing has been saved.**") and "now saved" not in out


def test_sources_that_the_answer_and_question_do_not_mention_are_dropped():
    class Chunk:
        def __init__(self, title: str, route: str) -> None:
            self.title, self.route = title, route

    class Hit:
        def __init__(self, title: str, route: str) -> None:
            self.chunk, self.score, self.shared_words, self.word_match = Chunk(title, route), 1.0, 3, 1.0
            self.prior, self.evidence = 1.0, 5.0

    hits: list[Any] = [Hit("Micro Report Master", "micro-report-master"), Hit("Vendor Master", "vendor-master")]
    kept = relevant_hits(hits, live_data=False, mentioned="yes add this vendor. The vendor details are ready.")
    assert [h.chunk.route for h in kept] == ["vendor-master"]


# ---------------- The name typed with the request (live replay 2026-12-10) ----------------

def test_the_name_typed_after_add_new_vendor_fills_the_name_field():
    out = advance(question="add new vendor guru medico", language="en", target=VENDOR,
                  current_route="vendor-master", ui_context=screen_with({}), active=None)
    assert out.ui_actions[0]["fields"] == {"Vendor Name": "guru medico"}
    assert "Contact Number" in out.answer


def test_a_phone_number_is_not_accepted_as_a_name():
    state = {"__expectedField": "Vendor Name", "__title": "Medical Vendor Master"}
    out = advance(question="8808805049", language="en", target=VENDOR, current_route="vendor-master",
                  ui_context=screen_with({}), active=state)
    assert out.ui_actions == [] and out.state is not None and out.state["__expectedField"] == "Vendor Name"
    assert "name" in out.answer.casefold()


# ---------------- Layman wording for the vendor list (owner's chat 2026-12-10) ----------------

@pytest.mark.parametrize("question", [
    "list vendor name", "list all vendors name", "vendor names", "show vendor names list", "vendor ke naam batao",
    "give me all vendor name", "list vendor contact numbers", "vendor ka naam aur number dikhao",
])
def test_asking_for_vendor_names_or_numbers_is_the_list(question: str):
    request = parse_vendor_request(question)
    assert request is not None and request.action == "list", question


def test_an_unknown_vendor_name_goes_to_the_agent_instead_of_a_wrong_not_found():
    model = FakeChatModel(["I looked in Vendor Master and found no vendor called Zebra Pharma."])
    with TestClient(app_with(model, _app_transport([]))) as client:
        body = chat(client, "show vendor Zebra Pharma details", headers=STORE_KEEPER)
    assert model.calls, "the agent should get the question it could not settle in code"
    assert body["provider"] != "vendor_desk"


@pytest.mark.parametrize("question", ["change contact no to 8808805048",
                                      "change contact number , to this number 8808805045"])
def test_vendor_follow_up_is_not_taken_for_a_user_master_edit(question: str):
    # Owner's chat 2026-12-11 as Admin (Vendor Master + User Master): after "show details of rrb vendor", "change
    # contact no to ..." opened User Master and said "I couldn't find user `that user`".
    writes: list[tuple[str, dict[str, Any]]] = []
    model = FakeChatModel(["should not be asked"])
    with TestClient(app_with(model, _app_transport(writes))) as client:
        shown = chat(client, "show details of SRP Group vendor", headers=STORE_ADMIN)
        edit = chat(client, question, headers=STORE_ADMIN, conversationId=shown["conversationId"])
    assert model.calls == []
    assert edit["provider"] == "vendor_desk", edit["answer"]
    assert edit["approvalPreview"]["toolName"] == "create_update_vendor"
    assert edit["approvalPreview"]["arguments"]["vendorId"] == 11
    assert edit["approvalPreview"]["arguments"]["contactNo"] == question[-10:]
    assert not any(a.get("route") == "user-master" for a in edit.get("uiActions") or [])
    assert _saves(writes) == []


def test_the_edit_button_on_a_vendor_card_asks_what_to_change_then_takes_the_answer():
    # "Edit vendor ID 15 (rrb)" (a suggestion button) then "change contact number , to this number ...".
    writes: list[tuple[str, dict[str, Any]]] = []
    with TestClient(app_with(FakeChatModel([]), _app_transport(writes))) as client:
        ask = chat(client, "Edit vendor ID 11 (SRP Group)", headers=STORE_ADMIN)
        edit = chat(client, "change contact number , to this number 8808805045", headers=STORE_ADMIN,
                    conversationId=ask["conversationId"])
    assert ask["provider"] == "vendor_desk" and ask.get("approvalPreview") is None
    assert edit["approvalPreview"]["arguments"] == {"vendorId": 11, "vendorName": "SRP Group",
                                                    "contactNo": "8808805045"}


class _GenerateOnlyModel:
    """A model without tool calling: the app then runs the guided workflows first, as it did live on 2026-12-11."""

    def __init__(self) -> None:
        self.prompts: list[str] = []

    async def generate(self, text: str) -> str:
        self.prompts.append(text)
        return '{"action": "final_answer", "answer": "should not be asked", "follow_ups": []}'


@pytest.mark.parametrize("question", [
    "change contact number of vendor SRP Group to 8808805045",
    "update the vendor SRP Group mobile number to 8808805045",
])
def test_a_named_vendor_edit_is_not_taken_for_a_user_edit_when_workflows_run_first(question: str):
    # Live test 2026-12-11 (owner's Admin role): this opened User Master: "couldn't find user `that user`".
    with TestClient(app_with(_GenerateOnlyModel(), _app_transport([]))) as client:
        body = chat(client, question, headers=STORE_ADMIN)
    assert body["provider"] == "vendor_desk", body["answer"]
    assert body["uiActions"][-1] == {"type": "fill_fields", "fields": {"Contact Number": "8808805045"}}


def test_a_vendor_follow_up_works_when_workflows_run_first():
    with TestClient(app_with(_GenerateOnlyModel(), _app_transport([]))) as client:
        shown = chat(client, "show details of SRP Group vendor", headers=STORE_ADMIN)
        edit = chat(client, "change contact no to 8808805048", headers=STORE_ADMIN,
                    conversationId=shown["conversationId"])
    assert edit["provider"] == "vendor_desk", edit["answer"]


def test_a_user_contact_change_still_goes_to_user_master():
    with TestClient(app_with(_GenerateOnlyModel(), _app_transport([]))) as client:
        body = chat(client, "change contact number of user Rohit to 8808805048", headers=STORE_ADMIN)
    assert body["provider"] != "vendor_desk"


# Owner's live chat 2026-12-12 13:51-13:53 (Groq, so the guided workflows run first): every one of these, typed right
# after Kashi Medicos was shown, opened User Master with "I couldn't find user `that user`".
def _after_vendor_shown(question: str) -> dict:
    with TestClient(app_with(_GenerateOnlyModel(), _app_transport([]))) as client:
        shown = chat(client, "show details of SRP Group vendor", headers=STORE_ADMIN)
        return chat(client, question, headers=STORE_ADMIN, conversationId=shown["conversationId"])


@pytest.mark.parametrize(("question", "fields"), [
    ("update mobile number is 9305353353", {"Contact Number": "9305353353"}),
    ("update mobile number is 9305353353 and credit day is 45 days",
     {"Contact Number": "9305353353", "Credit Days": "45"}),
    ("change contact number , to this number 8808805045", {"Contact Number": "8808805045"}),
])
def test_owner_vendor_follow_ups_fill_the_vendor_not_user_master(question: str, fields: dict):
    body = _after_vendor_shown(question)
    assert body["provider"] == "vendor_desk", body["answer"]
    filled = {}
    for action in body["uiActions"]:
        if action["type"] == "fill_fields":
            filled |= action["fields"]
    assert filled == fields


@pytest.mark.parametrize("question", ["and update mobile no also", "update contact number"])
def test_a_vendor_follow_up_without_a_value_asks_for_it(question: str):
    body = _after_vendor_shown(question)
    assert body["provider"] == "vendor_desk", body["answer"]
    assert "Contact Number" in body["answer"] and "that user" not in body["answer"]


def test_a_user_word_still_reaches_user_master_after_a_vendor_was_shown():
    body = _after_vendor_shown("change contact number of user Rohit to 8808805048")
    assert body["provider"] != "vendor_desk"


def test_an_unparsed_field_change_after_a_vendor_never_opens_user_master():
    body = _after_vendor_shown("update mobile pls, new one coming")
    assert "that user" not in body["answer"] and body["provider"] != "workflow_agent", body["answer"]
