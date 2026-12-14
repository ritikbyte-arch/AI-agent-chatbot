"""Guided filling of any HIS entry screen from the live screen inspector (owner request 2026-12-08)."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from his_ai.guided_form import (
    FormTarget,
    advance,
    detect_form_target,
    screen_fields,
    validate_answer,
)
from his_ai.workflow_engine import normalize_his_typos
from tests.test_agent_loop import ADMIN, FakeChatModel, app_with, chat

ROUTES = {
    "dashboard": {"title": "Dashboard"},
    "vendor-master": {"title": "Vendor Master"},
    "item-master": {"title": "Item Master"},
    "item-category-master": {"title": "Item Category Master"},
    "patient-registration": {"title": "Patient Registration"},
}

VENDOR_SCREEN: dict[str, Any] = {
    "screenTitle": "Vendor Master",
    "visibleFields": [
        {"label": "Search Vendor", "required": False, "fieldType": "search"},
        {"label": "Vendor Name", "required": True, "fieldType": "text"},
        {"label": "GST No", "required": False, "fieldType": "text"},
        {"label": "Vendor Type", "required": True, "fieldType": "dropdown", "options": ["Local", "Interstate"]},
        {"label": "Email", "required": False, "fieldType": "email"},
        {"label": "Mobile No", "required": True, "fieldType": "tel"},
        {"label": "Status", "required": True, "fieldType": "dropdown", "options": ["Active", "Inactive"],
         "filled": True},
    ],
    "visibleButtons": ["Create", "Cancel"],
}
VENDOR = FormTarget("vendor-master", "Vendor Master")


def screen_after(active: dict[str, Any] | None) -> dict[str, Any]:
    """The vendor screen as the inspector reports it once earlier answers were filled on it."""
    done = {k for k, v in (active or {}).items() if v != "__skipped__"}
    return {**VENDOR_SCREEN, "visibleFields": [{**f, "filled": bool(f.get("filled")) or f["label"] in done}
                                               for f in VENDOR_SCREEN["visibleFields"]]}


def turn(question: str, active: dict[str, Any] | None, route: str = "vendor-master",
         screen: dict[str, Any] | None = None, **extra: Any):
    return advance(question=question, language="en", target=VENDOR, current_route=route,
                   ui_context=screen or screen_after(active), active=active, **extra)


def test_detects_the_screen_to_fill_from_the_users_words():
    assert detect_form_target("add new vendor", "dashboard", None, ROUTES) == VENDOR
    assert detect_form_target("Create a vendor named ABC Pharma", None, None, ROUTES) == VENDOR
    assert detect_form_target("naya vendor add karo", None, None, ROUTES) == VENDOR
    assert detect_form_target("add new item", None, None, ROUTES).route == "item-master"  # shortest exact title
    assert detect_form_target("fill this form", "vendor-master", VENDOR_SCREEN, ROUTES) == VENDOR


def test_does_not_treat_questions_reads_or_dedicated_flows_as_form_requests():
    for question in ("How do I add a vendor?", "show new vendors", "add new patient bagvati",
                     "add new spaceship", "Vendor master kaise kholte hain"):
        assert detect_form_target(question, "dashboard", None, ROUTES) is None, question
    assert detect_form_target("fill this form", "dashboard", {"visibleFields": []}, ROUTES) is None


def test_opens_the_screen_first_and_waits_for_its_fields():
    first = turn("add new vendor ABC Pharma", None, route="dashboard")
    assert first.ui_actions == [{"type": "navigate", "route": "vendor-master", "title": "Vendor Master"}]
    assert first.task_state["awaitingScreen"] is True and first.state["__initialText"] == "add new vendor ABC Pharma"


def test_asks_required_fields_first_with_options_and_skips_filled_and_search_fields():
    t1 = turn("Continue", {"__initialText": "add new vendor"})
    assert "Vendor Name" in t1.answer and "Required field 1 of 3" in t1.answer
    t2 = turn("ABC Pharma", t1.state)
    assert t2.ui_actions == [{"type": "fill_fields", "fields": {"Vendor Name": "ABC Pharma"}}]
    assert "Vendor Type" in t2.answer and t2.follow_ups[:2] == ["Local", "Interstate"]
    t3 = turn("interstate", t2.state)
    assert t3.ui_actions[0]["fields"] == {"Vendor Type": "Interstate"}
    assert "Mobile No" in t3.answer  # Status is already set on screen, so it is not asked
    assert all("Search" not in label for label in t3.task_state["missingRequiredFields"])


def test_answers_are_checked_against_the_field_type():
    fields = {f.label: f for f in screen_fields(VENDOR_SCREEN)}
    assert validate_answer(fields["Mobile No"], "98765 00011")[0] == "9876500011"
    assert validate_answer(fields["Mobile No"], "12345")[0] is None
    assert validate_answer(fields["Email"], "not-an-email")[0] is None
    value, _error, choices = validate_answer(fields["Vendor Type"], "Overseas")
    assert value is None and choices == ["Local", "Interstate"]
    state = {"Vendor Name": "ABC", "Vendor Type": "Local", "__expectedField": "Mobile No", "__title": "Vendor Master"}
    retry = turn("12345", state)
    assert "10-digit" in retry.answer and retry.ui_actions == [] and retry.state["__expectedField"] == "Mobile No"


def test_optional_fields_can_be_skipped_but_required_ones_cannot():
    state = {"Vendor Name": "ABC", "__expectedField": "Vendor Type", "__title": "Vendor Master"}
    refused = turn("skip", state)
    assert "can't be skipped" in refused.answer and refused.state["__expectedField"] == "Vendor Type"
    state = {"Vendor Name": "ABC", "Vendor Type": "Local", "Mobile No": "9876500011", "__expectedField": "GST No",
             "__title": "Vendor Master"}
    skipped = turn("Skip", state)
    assert skipped.state["GST No"] == "__skipped__" and "Email" in skipped.answer
    assert "Done — ready to save" in skipped.follow_ups


def test_finishing_fills_the_screen_and_leaves_saving_to_the_screens_own_button():
    early = turn("done", {"Vendor Name": "ABC", "__expectedField": "Vendor Type", "__title": "Vendor Master"})
    assert "still empty" in early.answer and early.state is not None
    state = {"Vendor Name": "ABC", "Vendor Type": "Local", "__expectedField": "Mobile No", "__title": "Vendor Master"}
    t = turn("9876500011", state)
    final = turn("Done — ready to save", t.state)
    assert final.state is None  # the workflow ends; nothing is saved by the assistant
    assert "click **Create**" in final.answer and final.task_state["readyToSubmit"] is True
    assert all(a["type"] != "click_button" for a in final.ui_actions)


def test_labelled_values_in_one_message_are_filled_together():
    t = turn("Vendor Name: ABC Pharma, Mobile No: 9876500011, Vendor Type: local", {"__title": "Vendor Master"})
    assert t.ui_actions[0]["fields"] == {"Vendor Name": "ABC Pharma", "Mobile No": "9876500011", "Vendor Type": "Local"}
    assert "GST No" in t.answer  # only optional fields remain


def test_chat_uses_the_guided_form_for_any_screen_even_with_a_tool_calling_model():
    model = FakeChatModel(["unused"])
    screen = {"screenTitle": "Formula Master", "visibleFields": [
        {"label": "Formula Name", "required": True, "fieldType": "text"},
        {"label": "Formula Type", "required": True, "fieldType": "dropdown", "options": ["Discount", "Tax"]},
    ], "visibleButtons": ["Save"]}
    with TestClient(app_with(model)) as client:
        opened = chat(client, "add new formula", headers=ADMIN, contextRoute="dashboard")
        assert opened["uiActions"][0] == {"type": "navigate", "route": "formula-master", "title": "Formula Master"}
        conv = {"conversationId": opened["conversationId"], "contextRoute": "formula-master", "uiContext": screen}
        asked = chat(client, "Continue", headers=ADMIN, **conv)
        assert "Formula Name" in asked["answer"]
        named = chat(client, "Festive 10", headers=ADMIN, **conv)
        assert named["followUps"][:2] == ["Discount", "Tax"]
        filled = {**screen, "visibleFields": [{**screen["visibleFields"][0], "filled": True},
                                              screen["visibleFields"][1]]}
        done = chat(client, "Discount", headers=ADMIN, **{**conv, "uiContext": filled})
        after = chat(client, "Which medicines expire this month?", headers=ADMIN, contextRoute="formula-master",
                     conversationId=opened["conversationId"])
    assert "click **Save**" in done["answer"] and done["approvalPreview"] is None
    assert {"type": "fill_fields", "fields": {"Formula Type": "Discount"}} in done["uiActions"]
    assert model.calls and after["taskState"] is None  # the finished form no longer captures messages


def test_a_value_the_screen_did_not_take_is_asked_again():
    # "Varanasi" matched several city options, so the dropdown stayed empty: ask again instead of claiming it.
    state = {"Vendor Name": "ABC", "Vendor Type": "Local", "__expectedField": "Mobile No", "__title": "Vendor Master"}
    screen = screen_after({"Vendor Name": "ABC"})  # Vendor Type did not stick
    t = turn("9876500011", state, screen=screen)
    assert "Vendor Type** is not set on the screen" in t.answer
    assert t.state["__expectedField"] == "Vendor Type" and "Vendor Type" not in t.state
    assert t.ui_actions == [{"type": "fill_fields", "fields": {"Mobile No": "9876500011"}}]


def test_guided_form_never_opens_a_screen_outside_the_users_role():
    assert detect_form_target("add new vendor", "dashboard", None, {"dashboard": {"title": "Dashboard"}}) is None


def test_the_model_is_only_asked_to_extract_when_the_request_holds_values():
    from his_ai.guided_form import carries_values

    assert not carries_values("add new vendor", "Vendor Master")
    assert not carries_values("please fill this form", "Bank Master")
    assert carries_values("add new vendor ABC Pharma", "Vendor Master")
    assert carries_values("naya bank add karo SBI", "Bank Master")


# ---- Owner's own form test, 2026-12-09 (Store Item Master / Vendor Master) ----

ITEM_SCREEN: dict[str, Any] = {
    "screenTitle": "Store Item Master",
    "visibleFields": [
        {"label": "Item / Medicine Name", "required": True, "fieldType": "text", "filled": True},
        {"label": "Salt / Generic Name", "required": True, "fieldType": "dropdown"},  # searchable: no options read
        {"label": "Manufacturer", "required": True, "fieldType": "dropdown"},
        {"label": "Packing/Conversion Factor", "required": True, "fieldType": "text"},
        {"label": "HSN Code", "required": True, "fieldType": "text"},
        {"label": "GSTIN Number", "required": False, "fieldType": "text"},
    ],
    "visibleButtons": ["Save"],
}
ITEM = FormTarget("store-item-master", "Store Item Master")
ITEM_RULES = {"Packing/Conversion Factor": ["Packing / conversion factor must be a whole number",
                                            "Packing / conversion factor must be at least 1",
                                            "Packing / conversion factor cannot exceed 99999"]}


def item_turn(question: str, active: dict[str, Any] | None, filled: set[str] = frozenset(), **extra: Any):
    screen = {**ITEM_SCREEN, "visibleFields": [{**f, "filled": bool(f.get("filled")) or f["label"] in filled}
                                               for f in ITEM_SCREEN["visibleFields"]]}
    return advance(question=question, language="en", target=ITEM, current_route="store-item-master",
                   ui_context=screen, active=active, field_rules=ITEM_RULES, **extra)


def _expecting(label: str, **values: str) -> dict[str, Any]:
    return {"__title": "Store Item Master", "__expectedField": label, **values}


def test_a_question_about_the_field_is_answered_not_saved_as_its_value():
    for question in ("Packing/Conversion Factor , what is this means", "what does this mean?",
                     "iska matlab kya hai", "give me salt list"):
        t = item_turn(question, _expecting("Packing/Conversion Factor"))
        assert t.ui_actions == [], question
        assert "Packing/Conversion Factor" not in t.state and t.state["__expectedField"] == "Packing/Conversion Factor"
    help_text = item_turn("what is this means", _expecting("Packing/Conversion Factor")).answer
    assert "at least 1" in help_text and "whole number" in help_text


def test_asking_for_the_options_of_a_searchable_dropdown_explains_how_to_pick_one():
    t = item_turn("give me salt list", _expecting("Salt / Generic Name"))
    assert t.ui_actions == [] and "Salt / Generic Name" not in t.state
    assert "type a few letters" in t.answer


def test_a_searchable_dropdown_value_is_not_claimed_as_filled_until_the_screen_shows_it():
    t = item_turn("Paracetamol", _expecting("Salt / Generic Name"))
    assert t.ui_actions == [{"type": "fill_fields", "fields": {"Salt / Generic Name": "Paracetamol"}}]
    assert "Filled on screen" not in t.answer and "checking on screen" in t.answer
    # Next turn the screen shows it filled: now it is listed as filled.
    nxt = item_turn("Cipla", t.state, filled={"Salt / Generic Name"})
    assert "- **Salt / Generic Name:** Paracetamol" in nxt.answer
    # If the screen shows it empty instead, the user is asked again.
    miss = item_turn("Cipla", t.state)
    assert "Salt / Generic Name** is not set on the screen" in miss.answer


def test_his_field_rules_from_the_screen_guide_are_enforced():
    fields = {f.label: f for f in screen_fields(ITEM_SCREEN)}
    packing = fields["Packing/Conversion Factor"]
    rules = ITEM_RULES["Packing/Conversion Factor"]
    assert validate_answer(packing, "10", rules)[0] == "10"
    assert validate_answer(packing, "0", rules)[0] is None
    assert validate_answer(packing, "2.5", rules)[0] is None
    assert validate_answer(packing, "100000", rules)[0] is None
    assert "at least 1" in validate_answer(packing, "0", rules)[1]


def test_gstin_and_hsn_formats_are_checked():
    fields = {f.label: f for f in screen_fields(ITEM_SCREEN)}
    assert validate_answer(fields["GSTIN Number"], "6687657557ht7")[0] is None
    assert validate_answer(fields["GSTIN Number"], "09aaacs1234a1z5")[0] == "09AAACS1234A1Z5"
    assert validate_answer(fields["HSN Code"], "0000")[0] is None
    assert validate_answer(fields["HSN Code"], "abc")[0] is None
    assert validate_answer(fields["HSN Code"], "3004")[0] == "3004"
    assert validate_answer(fields["HSN Code"], "30049099")[0] == "30049099"


def test_screen_guide_rules_map_to_one_label_and_ambiguous_names_are_skipped():
    from his_ai.guided_form import rules_for_fields

    fields = screen_fields({"visibleFields": [{"label": lbl, "fieldType": "text"} for lbl in (
        "Item / Medicine Name", "Salt / Generic Name", "Packing/Conversion Factor", "Item Code", "HSN Code",
        "Expiry Alert (days)")]})
    rules = [{"field": "Name", "messages": ["Item name is required"]},
             {"field": "Code", "messages": ["Item code cannot exceed 20 characters"]},
             {"field": "Packing", "messages": ["Packing / conversion factor must be at least 1"]},
             {"field": "ExpiryAlertDays", "messages": ["Expiry alert cannot exceed 3650 days"]}]
    assert rules_for_fields(rules, fields) == {
        "Packing/Conversion Factor": ["Packing / conversion factor must be at least 1"],
        "Expiry Alert (days)": ["Expiry alert cannot exceed 3650 days"],
    }


def test_chat_keeps_field_questions_and_bad_values_inside_the_form_without_the_model():
    """The owner's Store Item Master session (2026-12-09) end to end through the chat endpoint."""
    model = FakeChatModel(["unused"])
    screen = {"screenTitle": "Formula Master", "visibleFields": [
        {"label": "Formula Name", "required": True, "fieldType": "text", "filled": True},
        {"label": "Salt / Generic Name", "required": True, "fieldType": "dropdown"},
        {"label": "HSN Code", "required": True, "fieldType": "text"},
    ], "visibleButtons": ["Save"]}
    with TestClient(app_with(model)) as client:
        opened = chat(client, "fill this form", headers=ADMIN, contextRoute="formula-master", uiContext=screen)
        conv = {"conversationId": opened["conversationId"], "contextRoute": "formula-master", "uiContext": screen}
        listed = chat(client, "give me salt list", headers=ADMIN, **conv)
        meaning = chat(client, "Salt / Generic Name , what is this means", headers=ADMIN, **conv)
        typed = chat(client, "Paracetamol", headers=ADMIN, **conv)
        salt_set = {**screen, "visibleFields": [screen["visibleFields"][0], {**screen["visibleFields"][1], "filled": True},
                                                screen["visibleFields"][2]]}
        bad_hsn = chat(client, "0000", headers=ADMIN, **{**conv, "uiContext": salt_set})
    assert model.calls == []
    assert "type a few letters" in listed["answer"] and listed["uiActions"] == []
    assert meaning["uiActions"] == [] and "Salt / Generic Name" in meaning["answer"]
    assert {"type": "fill_fields", "fields": {"Salt / Generic Name": "Paracetamol"}} in typed["uiActions"]
    assert "checking on screen" in typed["answer"]
    assert "HSN code" in bad_hsn["answer"] and not [a for a in bad_hsn["uiActions"] if a["type"] == "fill_fields"]


def test_a_question_naming_another_field_explains_that_field_and_keeps_the_current_step():
    t = item_turn("Packing/Conversion Factor , what is this means", _expecting("Salt / Generic Name"))
    assert t.ui_actions == [] and "Packing/Conversion Factor" not in t.state
    assert "**Packing/Conversion Factor** · required" in t.answer and "at least 1" in t.answer
    assert t.state["__expectedField"] == "Salt / Generic Name"


def test_after_a_dropdown_refuses_a_value_the_next_answer_goes_back_to_that_dropdown():
    """Live test 2026-12-09: "oorss" was refused by Salt, then "Paracetamol" was checked against the next field."""
    first = item_turn("oorss", _expecting("Salt / Generic Name"))
    assert first.state["__expectedField"] == "Manufacturer"
    retry = item_turn("Paracetamol", first.state)  # the screen shows Salt still empty
    assert retry.ui_actions == [{"type": "fill_fields", "fields": {"Salt / Generic Name": "Paracetamol"}}]
    assert "must be a number" not in retry.answer


LIVE_ROUTES: dict[str, Any] = {
    "stock-receiving": {"title": "Stock Receiving"},
    "store-item-master": {"title": "Store Item Master"},
    "lab-stock-receiving": {"title": "Lab Stock Receiving"},
    "lab-stock": {"title": "Lab Stock"},
    "lab-item-master": {"title": "Lab Item Master"},
}


def test_asks_which_screen_instead_of_guessing_between_similar_titles():
    """QA 2026-12-09: "add a new item in item master" opened Lab Item Master; "add stock" opened Lab Stock."""
    item = detect_form_target("Help me add a new item in item master", "dashboard", None, LIVE_ROUTES)
    assert item.route == "" and {r for r, _ in item.candidates} == {"store-item-master", "lab-item-master"}
    stock = detect_form_target("add stock", "dashboard", None, LIVE_ROUTES)
    assert stock.route == "" and {r for r, _ in stock.candidates} == {
        "stock-receiving", "lab-stock-receiving", "lab-stock"}
    # An exact title still opens at once.
    assert detect_form_target("add lab stock", "dashboard", None, LIVE_ROUTES).route == "lab-stock"


def test_screen_choice_chips_open_exactly_that_screen():
    target = detect_form_target("add stock", "dashboard", None, LIVE_ROUTES)
    chips = advance(question="add stock", language="en", target=target, current_route="dashboard",
                    ui_context=None, active=None).follow_ups
    assert len(chips) == 3
    for chip in chips:
        assert detect_form_target(chip, "dashboard", None, LIVE_ROUTES).route, chip


def test_a_form_waiting_for_its_screen_does_not_capture_unrelated_messages():
    """QA 2026-12-09: after "add stock", the next unrelated message ("asdfgh qwerty") opened Lab Stock again."""
    model = FakeChatModel(["Sorry to hear that. Which printer is it?"])
    with TestClient(app_with(model)) as client:
        opened = chat(client, "add new formula", headers=ADMIN, contextRoute="dashboard")
        assert opened["taskState"]["awaitingScreen"]
        other = chat(client, "the printer is not working", headers=ADMIN, contextRoute="dashboard",
                     conversationId=opened["conversationId"])
        resumed = chat(client, "continue", headers=ADMIN, contextRoute="dashboard",
                       conversationId=opened["conversationId"])
    assert model.calls and not other["uiActions"] and other["taskState"] is None
    assert resumed["uiActions"][0]["route"] == "formula-master"  # the paused form is still there to resume


def test_mandatory_fields_come_from_the_screen_or_its_guide_never_a_guess():
    """QA 2026-12-09: "What fields are mandatory there?" got an invented list after 46 s and 5 tool calls."""
    from his_ai.guided_form import required_fields_answer

    guide = {"rules": [{"field": "Vendor Name", "messages": ["Vendor name is required"]},
                       {"field": "Email", "messages": ["Enter a valid email"]},
                       {"field": "Dlno", "messages": ["Drug Licence No. is required"]}]}
    on_screen = required_fields_answer(VENDOR, VENDOR_SCREEN, guide, "en")
    assert "Vendor Name" in on_screen and "Vendor Type" in on_screen and "Mobile No" in on_screen
    assert "GST No" not in on_screen
    from_guide = required_fields_answer(VENDOR, None, guide, "en")
    assert "Vendor name" in from_guide and "Drug Licence No." in from_guide and "Email" not in from_guide
    unknown = required_fields_answer(VENDOR, None, {}, "en")
    assert "when the screen opens" in unknown


def test_chat_answers_mandatory_fields_of_the_form_being_opened_without_the_model():
    model = FakeChatModel(["Item Name, Category and UOM are typically mandatory."])
    with TestClient(app_with(model)) as client:
        opened = chat(client, "add new formula", headers=ADMIN, contextRoute="dashboard")
        asked = chat(client, "What fields are mandatory there?", headers=ADMIN, contextRoute="dashboard",
                     conversationId=opened["conversationId"])
    assert model.calls == []
    assert "Formula Master" in asked["answer"] and "when the screen opens" in asked["answer"]
    assert "typically" not in asked["answer"]


# Owner's vendor chat, 2026-12-09: none of these started the guided form, so the model only chatted, never filled
# the screen, and finally claimed "successfully saved".
def test_the_owners_vendor_requests_start_the_guided_form():
    for question in ("add new vendor  their name is SRP Group", "add this vendor SRP group",
                     "so open vender master and add this", "Add new vendor SRP Group"):
        assert detect_form_target(normalize_his_typos(question), "dashboard", None, ROUTES) == VENDOR, question
    fill = normalize_his_typos("fill all above detail on my vender page form and save it")
    assert detect_form_target(fill, "vendor-master", VENDOR_SCREEN, ROUTES) == VENDOR
    assert detect_form_target("fill it on the form", "vendor-master", VENDOR_SCREEN, ROUTES) == VENDOR
    # Longest matching name still wins, and unknown objects still do not open anything.
    assert detect_form_target("add new item category", None, None, ROUTES).route == "item-category-master"
    assert detect_form_target("add new spaceship", "dashboard", None, ROUTES) is None


def test_details_given_earlier_in_the_chat_are_filled_when_the_user_asks():
    model = FakeChatModel(["Noted. What is the formula type?", "Noted."])
    screen = {"screenTitle": "Formula Master", "visibleFields": [
        {"label": "Formula Name", "required": True, "fieldType": "text"},
        {"label": "Formula Type", "required": True, "fieldType": "dropdown", "options": ["Discount", "Tax"]},
    ], "visibleButtons": ["Save"]}
    with TestClient(app_with(model)) as client:
        first = chat(client, "Formula Name: Festive 10", headers=ADMIN, contextRoute="dashboard")
        conv = first["conversationId"]
        chat(client, "Formula Type: Discount", headers=ADMIN, contextRoute="dashboard", conversationId=conv)
        filled = chat(client, "fill all above detail on my formula page form and save it", headers=ADMIN,
                      contextRoute="formula-master", uiContext=screen, conversationId=conv)
    fills = [a for a in filled["uiActions"] if a["type"] == "fill_fields"]
    assert fills and fills[0]["fields"] == {"Formula Name": "Festive 10", "Formula Type": "Discount"}
    assert not [a for a in filled["uiActions"] if a["type"] == "click_button"]  # never saved for the user


def test_a_question_about_the_field_being_asked_is_answered_inside_the_form():
    """Owner's vendor chat (2026-12-09): "what do you mean by drug licence" left the form and took 35 s."""
    model = FakeChatModel(["unused"])
    screen = {"screenTitle": "Formula Master", "visibleFields": [
        {"label": "Formula Name", "required": True, "fieldType": "text"},
        {"label": "Drug Licence No.", "required": True, "fieldType": "text"},
    ], "visibleButtons": ["Save"]}
    with TestClient(app_with(model)) as client:
        opened = chat(client, "fill this form", headers=ADMIN, contextRoute="formula-master", uiContext=screen)
        conv = {"conversationId": opened["conversationId"], "contextRoute": "formula-master", "uiContext": screen}
        chat(client, "SRP Group", headers=ADMIN, **conv)
        meaning = chat(client, "what do you mean by drug license", headers=ADMIN, **conv)
        typed = chat(client, "22B", headers=ADMIN, **conv)
    assert model.calls == []
    assert meaning["uiActions"] == [] and "Drug Licence No." in meaning["answer"]
    assert {"type": "fill_fields", "fields": {"Drug Licence No.": "22B"}} in typed["uiActions"]


def test_an_answer_with_a_misspelt_label_prefix_keeps_only_the_value():
    """Owner's vendor chat (2026-12-09): "contect:8808805048" was refused as not a 10-digit number."""
    screen = {"screenTitle": "Vendor Master", "visibleFields": [
        {"label": "Contact Number", "required": True, "fieldType": "text"},
        {"label": "Drug Licence No.", "required": True, "fieldType": "text"},
    ], "visibleButtons": ["Save"]}
    active = {"__title": "Vendor Master", "__expectedField": "Contact Number"}
    for answer in ("contect:8808805048", "contact no - 8808805048", "mob = 8808805048"):
        t = advance(question=answer, language="en", target=FormTarget("vendor-master", "Vendor Master"),
                    current_route="vendor-master", ui_context=screen, active=dict(active))
        assert {"type": "fill_fields", "fields": {"Contact Number": "8808805048"}} in t.ui_actions, answer


def test_save_it_lists_the_required_fields_still_empty_instead_of_becoming_a_value():
    """Owner's vendor chat (2026-12-09): "save it" was taken as the GSTIN answer."""
    screen = {"screenTitle": "Vendor Master", "visibleFields": [
        {"label": "GSTIN Number", "required": True, "fieldType": "text"},
    ], "visibleButtons": ["Save"]}
    for text in ("save it", "Save this", "save"):
        t = advance(question=text, language="en", target=FormTarget("vendor-master", "Vendor Master"),
                    current_route="vendor-master", ui_context=screen,
                    active={"__title": "Vendor Master", "__expectedField": "GSTIN Number"})
        assert "still empty: GSTIN Number" in t.answer and "15-character" not in t.answer, text


# ---------------- Values typed inline, no colons (owner 2026-12-11, video-style agent) ----------------

LIVE_VENDOR_SCREEN: dict[str, Any] = {
    "screenTitle": "Medical Vendor Master",
    "visibleFields": [
        {"label": "Vendor Name", "required": True, "fieldType": "text"},
        {"label": "Contact Number", "required": True, "fieldType": "tel"},
        {"label": "Email", "required": False, "fieldType": "email"},
        {"label": "Drug Licence No.", "required": True, "fieldType": "text"},
        {"label": "GSTIN Number", "required": True, "fieldType": "text"},
        {"label": "Status", "required": True, "fieldType": "dropdown", "options": ["Active", "Inactive"],
         "filled": True},
    ],
    "visibleButtons": ["Save", "New Vendor", "View Vendors"],
}
ALL_VALUES = {"Vendor Name": "Test Pharma", "Contact Number": "9876500099", "GSTIN Number": "09AAACS1234A1Z5",
              "Drug Licence No.": "20B-UP-77"}


def _store_fill(question: str) -> tuple[dict[str, Any], list[Any]]:
    from tests.test_vendor_tools import STORE_KEEPER, _app_transport
    model = FakeChatModel(["MODEL ANSWER"])
    with TestClient(app_with(model, _app_transport([]))) as client:
        body = chat(client, question, headers=STORE_KEEPER, contextRoute="vendor-master",
                    uiContext=LIVE_VENDOR_SCREEN)
    fills: dict[str, Any] = {}
    for action in body.get("uiActions") or []:
        if action["type"] == "fill_fields":
            fills.update(action["fields"])
    return fills, model.calls


@pytest.mark.parametrize("question", [
    "add new vendor Test Pharma contact 9876500099 gstin 09AAACS1234A1Z5 dl 20B-UP-77",
    "add new vendor Test Pharma, contact no 9876500099, GSTIN 09AAACS1234A1Z5, drug licence 20B-UP-77",
    # No "add": the details alone are a new vendor (doc 26 §2a: this went to the model and filled nothing).
    "vendor Test Pharma contact 9876500099 gstin 09AAACS1234A1Z5 DL 20B-UP-77",
    "new vendor name Test Pharma mobile 9876500099 gst 09AAACS1234A1Z5 licence no 20B-UP-77",
])
def test_vendor_details_typed_in_one_message_are_all_filled_on_screen(question: str):
    fills, model_calls = _store_fill(question)
    assert fills == ALL_VALUES
    assert model_calls == []


def test_a_question_about_a_vendor_is_not_taken_for_new_details():
    assert normalize_his_typos("vendor SRP Group contact number kya hai?") == "vendor SRP Group contact number kya hai?"
    assert normalize_his_typos("change vendor SRP Group contact 9876500099 gstin 09AAACS1234A1Z5").startswith("change")


def test_a_new_vendor_clears_the_form_first_so_an_open_edit_is_never_overwritten():
    # Live test 2026-12-11: after "change contact of vendor rrb", the form stayed in rrb's edit mode (button
    # "Update"); filling a new vendor there would have renamed rrb on Update. "New Vendor" only clears the form.
    from tests.test_vendor_tools import STORE_KEEPER, _app_transport
    with TestClient(app_with(FakeChatModel([]), _app_transport([]))) as client:
        body = chat(client, "add new vendor Test Pharma contact 9876500099", headers=STORE_KEEPER,
                    contextRoute="vendor-master", uiContext=LIVE_VENDOR_SCREEN)
    kinds = [(a["type"], a.get("label")) for a in body["uiActions"]]
    assert kinds[0] == ("click_button", "New Vendor")
    assert kinds[1][0] == "fill_fields"


def test_later_answers_in_the_form_do_not_clear_it_again():
    from tests.test_vendor_tools import STORE_KEEPER, _app_transport
    with TestClient(app_with(FakeChatModel([]), _app_transport([]))) as client:
        first = chat(client, "add new vendor Test Pharma", headers=STORE_KEEPER, contextRoute="vendor-master",
                     uiContext=LIVE_VENDOR_SCREEN)
        screen = {**LIVE_VENDOR_SCREEN, "visibleFields": [
            {**f, "filled": True} if f["label"] == "Vendor Name" else f for f in LIVE_VENDOR_SCREEN["visibleFields"]]}
        second = chat(client, "9876500099", headers=STORE_KEEPER, contextRoute="vendor-master", uiContext=screen,
                      conversationId=first["conversationId"])
    assert all(a["type"] != "click_button" for a in second["uiActions"])


def test_a_cleared_form_counts_as_empty_so_the_new_name_is_filled():
    # Live test 2026-12-11: the snapshot still showed rrb's name (edit mode), so "Test Pharma" was not filled.
    from tests.test_vendor_tools import STORE_KEEPER, _app_transport
    stale = {**LIVE_VENDOR_SCREEN, "visibleFields": [
        {**f, "filled": True} for f in LIVE_VENDOR_SCREEN["visibleFields"]]}
    with TestClient(app_with(FakeChatModel([]), _app_transport([]))) as client:
        body = chat(client, "vendor Test Pharma contact 9876500099 gstin 09AAACS1234A1Z5 DL 20B-UP-77",
                    headers=STORE_KEEPER, contextRoute="vendor-master", uiContext=stale)
    assert body["uiActions"][0] == {"type": "click_button", "label": "New Vendor"}
    assert body["uiActions"][1]["fields"] == ALL_VALUES
    assert "Status" not in body["answer"]  # a cleared form keeps its dropdown defaults (Status: Active)
