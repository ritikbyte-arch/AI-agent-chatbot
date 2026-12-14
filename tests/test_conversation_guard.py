"""Owner's chats of 2026-12-11 (local model and Groq): small talk, misheard voice and vendor follow-ups.

Every line below got a knowledge-base dump ("Write Off Generation · Step-by-Step Support SOP" for "Thank you."), a
made-up form state, or the same question again and again. These are answered in code now, before any model.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from his_ai.conversation_guard import (
    clean_question,
    is_repeated_noise,
    small_talk_reply,
)
from his_ai.enterprise_agent import _readable_result
from tests.test_agent_loop import FakeChatModel, app_with, chat
from tests.test_chat_continuity import _GenerateOnlyModel
from tests.test_vendor_tools import STORE_ADMIN, VENDORS, _app_transport


def _client(model=None):
    return TestClient(app_with(model or FakeChatModel([]), _app_transport([])))


def _talk(client, *lines, **extra):
    conv, body = None, {}
    for line in lines:
        body = chat(client, line, headers=STORE_ADMIN, contextRoute="vendor-master",
                    **({"conversationId": conv} if conv else {}), **extra)
        conv = body["conversationId"]
    return body


def _fills(body):
    return [a["fields"] for a in body["uiActions"] if a["type"] == "fill_fields"]


# ---------------- Small talk ----------------

@pytest.mark.parametrize("text", ["Thank you.", "Thank you very much.", "thanks", "ok thanks", "Hello", "hi",
                                  "Good morning", "bye", "shukriya", "dhanyavad", "okay"])
def test_small_talk_gets_a_short_reply_not_a_knowledge_dump(text):
    model = FakeChatModel([])
    with _client(model) as client:
        body = _talk(client, text)
    assert "###" not in body["answer"] and "SOP" not in body["answer"]
    assert len(body["answer"]) < 120
    assert model.calls == []


def test_small_talk_reads_only_whole_messages():
    assert small_talk_reply("thank you, now show all vendors", hinglish=False) is None
    assert small_talk_reply("hi rrb vendor", hinglish=False) is None


def test_hinglish_thanks_uses_the_female_form():
    reply = small_talk_reply("thank you", hinglish=True)
    assert reply is not None and ("karun" in reply[0] or "swagat" in reply[0])


# ---------------- Greetings and misheard voice ----------------

def test_a_greeting_before_a_request_does_not_hide_it():
    with _client() as client:
        body = _talk(client, "Hello, open vendor master.")
    assert body["uiActions"][0]["type"] == "navigate" and body["uiActions"][0]["route"] == "vendor-master"


@pytest.mark.parametrize(("heard", "meant"), [
    ("RRVVendor IT 15.", "RRV vendor ID 15."),
    ("OPD, P vendor, IT 15.", "OPD, P vendor, ID 15."),
    ("give details of vendor I.D. 15", "give details of vendor ID 15"),
    ("Hello, open vendor master.", "open vendor master."),
    ("hi there, give vendor list", "give vendor list"),
    ("hi", "hi"),
])
def test_speech_slips_are_cleaned(heard, meant):
    assert clean_question(heard) == meant


def test_a_misheard_vendor_id_still_shows_that_vendor():
    with _client() as client:
        body = _talk(client, "OPD, P vendor, IT 11.")
    assert "SRP Group" in body["answer"] and "(ID 11)" in body["answer"]


def test_the_same_word_over_and_over_is_microphone_noise():
    noise = ", ".join(["OPD"] * 30)
    assert is_repeated_noise(noise)
    assert not is_repeated_noise("OPD registration for OPD patient")
    model = FakeChatModel([])
    with _client(model) as client:
        body = _talk(client, noise)
    assert "again" in body["answer"] and model.calls == []


@pytest.mark.parametrize("text", ["The open order, the vendor.", "Hato ope, other vendor.",
                                  "Vendor may be around here."])
def test_an_unclear_message_gets_a_question_and_choices_not_a_guess(text):
    model = FakeChatModel([])
    with _client(model) as client:
        body = _talk(client, text)
    assert "###" not in body["answer"] and "saved" not in body["answer"].casefold()
    assert any("vendor" in f.casefold() for f in body["followUps"])
    assert model.calls == []


@pytest.mark.parametrize("text", ["vendor list", "give details of vendor id 11", "what is drug licence"])
def test_clear_requests_are_not_taken_for_unclear_ones(text):
    with _client() as client:
        body = _talk(client, text)
    assert "didn't quite catch" not in body["answer"]


# ---------------- Vendor follow-ups ----------------

@pytest.mark.parametrize("model_factory", [FakeChatModel, _GenerateOnlyModel])
def test_asking_for_a_field_then_answering_with_the_value_fills_it(model_factory):
    model = model_factory([]) if model_factory is FakeChatModel else model_factory()
    with _client(model) as client:
        asked = _talk(client, "give details of vendor id 11", "change GSTIN number")
        assert "new **GSTIN**" in asked["answer"] and "SRP Group" in asked["answer"]
        body = _talk(client, "give details of vendor id 11", "change GSTIN number", "09AAACS1234A1Z8")
    assert {"GSTIN Number": "09AAACS1234A1Z8"} in _fills(body)


def test_naming_the_field_without_a_value_asks_for_the_value():
    with _client() as client:
        asked = _talk(client, "update vendor id 11 mobile number")
        body = _talk(client, "update vendor id 11 mobile number", "9876543210")
    assert "new **Contact Number**" in asked["answer"]
    assert {"Contact Number": "9876543210"} in _fills(body)


def test_a_wrong_value_is_explained_and_asked_again_not_looped():
    with _client() as client:
        body = _talk(client, "update vendor id 11 mobile number", "12345")
    assert "10" in body["answer"] and body["uiActions"] == []


@pytest.mark.parametrize(("line", "fields"), [
    ("change creadit  day 60 days", {"Credit Days": "60"}),
    ("change creadit day to 60 days", {"Credit Days": "60"}),
    ("add pincode also 221405", {"PinCode": "221405"}),
    ("change contect 8808805050", {"Contact Number": "8808805050"}),
    ("update mobile number to 8808805050", {"Contact Number": "8808805050"}),
])
def test_follow_ups_with_typos_fill_the_shown_vendor(line, fields):
    with _client(_GenerateOnlyModel()) as client:
        body = _talk(client, "give details of vendor id 11", line)
    assert fields in _fills(body), body["answer"]


# ---------------- Tool results ----------------

def test_a_vendor_lookup_is_never_shown_as_counts():
    data = {"total": 1, "active": 1, "inactive": 0,
            "vendors": [{"vendorId": 11, "vendorName": "SRP Group", "status": "Active", "type": "Medical",
                         "contactNo": "9876500011", "dlno": "20B-UP-1101", "gstinNo": "09AAACS1234A1Z5",
                         "creditDays": 30, "fullAddress": "Lanka, Varanasi"}]}
    text = _readable_result("get_vendors", data)
    assert "**SRP Group** (ID 11)" in text and "record(s)" not in text
    assert VENDORS  # the shared fixture stays the source of vendor rows


# ---------------- What the chat is working on ----------------

def test_the_model_is_told_what_this_chat_is_working_on():
    # Owner 2026-12-11: without it the model made up what it was doing ("the form is open ... except PinCode").
    import json

    model = FakeChatModel(["It has a GSTIN and a drug licence, so yes."])
    with _client(model) as client:
        _talk(client, "give details of vendor id 11", "change GSTIN number", "is this vendor ready for purchase orders?")
    sent = model.calls[-1]["messages"][-1]["content"]
    context = json.loads(sent.split("<untrusted_context>\n", 1)[1].rsplit("\n</untrusted_context>", 1)[0])
    task = context["current_task"]
    assert task["record"] == "SRP Group (ID 11)"
    assert "GSTIN" in task["waiting_for"]
    assert any("GSTIN" in step or "Vendor" in step for step in task.get("last_screen_steps", [])) or "record" in task


def test_the_vendor_stays_in_focus_after_an_already_set_reply():
    # Live replay 2026-12-11: "Credit Days of rrb is already 60." carries no "(ID n)", and the next follow-up
    # ("change contect 8808805050") lost the vendor and went to the model, which asked for the number again.
    with _client(_GenerateOnlyModel()) as client:
        body = _talk(client, "give details of vendor id 11", "change credit days to 30 days",
                     "change contect 8808805050")
    assert {"Contact Number": "8808805050"} in _fills(body)


# ---------------- A vendor named without the word "vendor" ----------------

@pytest.mark.parametrize("text", ["change SRP Group pincode 221405", "update SRP Group's pincode to 221405",
                                  "SRP Group ka pincode 221405 kar do"])
def test_vendor_edit_without_the_word_vendor_on_vendor_master(text):
    # Live 2026-12-11: "change rrb pincode 221405" on Vendor Master went to the model, which made a confirm card.
    with _client(_GenerateOnlyModel()) as client:
        body = _talk(client, text)
    assert {"PinCode": "221405"} in _fills(body)
    assert body.get("approvalPreview") in (None, {}) or body["approvalPreview"].get("deferred")


def test_a_name_and_pincode_elsewhere_is_not_taken_as_a_vendor():
    # On another screen with no vendor in the chat, "change Ramesh pincode ..." may be a patient: not guessed.
    with _client(_GenerateOnlyModel()) as client:
        body = chat(client, "change Ramesh pincode 221405", headers=STORE_ADMIN, contextRoute="patient-registration")
    assert body.get("provider") != "vendor_desk"
