"""P1 step 3: schema-driven forms through the private tool-calling agent instead of per-workflow state machines."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.test_agent_loop import ADMIN, FakeChatModel, app_with, chat

PATIENT = {"Title": "Mr", "FirstName": "Rahul", "LastName": "Verma", "Gender": "Male",
           "SelfContactNumber": "9876543210", "AgeYears": 32, "State": "Uttar Pradesh", "District": "Varanasi",
           "City": "Barki"}


def test_private_model_handles_new_write_requests_instead_of_the_legacy_state_machine():
    model = FakeChatModel(["Sure. What is the user's email?"])
    with TestClient(app_with(model)) as client:
        body = chat(client, "Create a new user Anil Kumar", headers=ADMIN, contextRoute="user-master")
    assert len(model.calls) == 1
    assert body["answer"] == "Sure. What is the user's email?"
    assert body["taskState"] is None and body["approvalPreview"] is None


def test_patient_registration_intake_always_uses_the_guided_form():
    """Owner 2026-12-08: the model skipped mandatory fields, so registration intake is deterministic."""
    model = FakeChatModel(["unused"])
    with TestClient(app_with(model)) as client:
        body = chat(client, "Register a new patient Rahul Verma Male 32 yrs", headers=ADMIN,
                    contextRoute="patient-registration")
        how_to = chat(client, "How do I register a patient?", headers=ADMIN)
    assert len(model.calls) == 1  # only the how-to question reached the model
    assert body["taskState"]["collectedFields"]["First Name"] == "Rahul"
    assert how_to["taskState"] is None


def test_write_tools_carry_collection_guidance():
    model = FakeChatModel(["ok"])
    with TestClient(app_with(model)) as client:
        chat(client, "Check today's admissions", headers=ADMIN)
    tools = {t["function"]["name"]: t["function"] for t in model.calls[0]["tools"]}
    # The shared collection rule is stated once in the system prompt; each tool keeps its own precheck guidance.
    assert "one short question at a time" in model.calls[0]["messages"][0]["content"]
    assert "one short question at a time" not in tools["register_his_patient"]["description"]
    assert "search_patients" in tools["register_his_patient"]["description"]


def test_preview_requires_a_fresh_duplicate_check():
    model = FakeChatModel([
        [("register_his_patient", PATIENT)],
        [("search_patients", {"contact_number": "9876543210"}), ("register_his_patient", PATIENT)],
    ])
    with TestClient(app_with(model)) as client:
        body = chat(client, "Register Mr Rahul Verma, male, 32, mobile 9876543210", headers=ADMIN)
    refusal = next(m for m in model.calls[1]["messages"] if m["role"] == "tool")["content"]
    assert "PRECHECK_REQUIRED" in refusal and "search_patients" in refusal
    preview = body["approvalPreview"]
    assert preview is not None and preview["toolName"] == "register_his_patient"
    assert preview["arguments"]["SelfContactNumber"] == "9876543210"
    assert "search_patients" in body["toolsUsed"]


def test_preview_prepares_the_screen_without_saving():
    model = FakeChatModel([[("search_patients", {"contact_number": "9876543210"}), ("register_his_patient", PATIENT)]])
    with TestClient(app_with(model)) as client:
        body = chat(client, "Register Mr Rahul Verma, male, 32, mobile 9876543210", headers=ADMIN)
    actions: list[dict[str, Any]] = body["uiActions"]
    assert actions[0] == {"type": "navigate", "route": "patient-registration", "title": "Patient Registration"}
    fill = next(a for a in actions if a["type"] == "fill_fields")["fields"]
    assert fill["FirstName"] == "Rahul" and fill["SelfContactNumber"] == "9876543210"
    assert not any(a["type"] == "click_button" for a in actions)


def test_passwords_never_reach_screen_actions():
    user = {"firstName": "Priya", "userName": "priya.s", "email": "priya@example.in", "contact": "9000000001",
            "dob": "1994-02-01", "gender": "Female", "password": "Secret#123"}
    model = FakeChatModel([[("list_roles_and_users", {"search": "priya"}), ("create_his_user", user)]])
    with TestClient(app_with(model)) as client:
        body = chat(client, "Create user Priya", headers=ADMIN)
    assert body["approvalPreview"]["toolName"] == "create_his_user"
    assert "Secret#123" not in str(body["uiActions"]) and "Secret#123" not in body["approvalPreview"]["summary"]
    assert {"type": "click_button", "label": "Add New User"} in body["uiActions"]


BAGVATI = {"Title": "Miss", "FirstName": "Bagvati", "Gender": "Female", "SelfContactNumber": "9876500011", "AgeYears": 26}
SEARCHED = ("search_patients", {"contact_number": "9876500011"})


def test_registration_asks_to_confirm_the_mandatory_location_with_the_branch_default_as_a_quick_reply():
    model = FakeChatModel([
        [SEARCHED, ("register_his_patient", BAGVATI)],
        [("final_answer", {"answer": "Which State, District and City is Bagvati from?", "follow_ups": ["Anything else?"]})],
    ])
    with TestClient(app_with(model)) as client:
        body = chat(client, "Register Miss Bagvati, 26, 9876500011", headers=ADMIN)
    reply = next(m for m in model.calls[1]["messages"] if m["role"] == "tool" and "FIELD_NEEDS_CHOICE" in m["content"])
    assert "Uttar Pradesh / Varanasi / Barki" in reply["content"]
    assert body["approvalPreview"] is None
    assert body["followUps"] == ["Uttar Pradesh, Varanasi, Barki", "Different location"]


def test_location_names_resolve_to_his_ids_with_typos_and_ids_stay_out_of_the_summary():
    patient = BAGVATI | {"State": "uttar pradesh", "District": "Varansi", "City": "sarnath"}
    model = FakeChatModel([[SEARCHED, ("register_his_patient", patient)]])
    with TestClient(app_with(model)) as client:
        body = chat(client, "Register Miss Bagvati, 26, 9876500011, Sarnath Varanasi UP", headers=ADMIN)
    args = body["approvalPreview"]["arguments"]
    assert (args["StateId"], args["DistrictId"], args["CityId"], args["CorporateId"]) == (26, 712, 9002, 1)
    assert (args["State"], args["District"], args["City"], args["Corporate"]) == ("Uttar Pradesh", "Varanasi", "Sarnath", "CASH")
    summary = body["approvalPreview"]["summary"]
    assert "Sarnath" in summary and "CityId" not in summary and "9002" not in summary


def test_branch_default_choice_and_unknown_or_ambiguous_names():
    defaults = BAGVATI | {"State": "default", "District": "default", "City": "default"}
    unknown = BAGVATI | {"State": "Uttar Pradesh", "District": "Varanasi", "City": "Ramnagar"}
    ambiguous = BAGVATI | {"State": "Uttar", "District": "Varanasi", "City": "Barki"}
    model = FakeChatModel([[SEARCHED, ("register_his_patient", defaults)]])
    with TestClient(app_with(model)) as client:
        body = chat(client, "Register Bagvati with branch default location", headers=ADMIN)
    assert body["approvalPreview"]["arguments"]["City"] == "Barki"

    for patient, expected in ((unknown, "is not a City in HIS in Varanasi"), (ambiguous, "Uttar Pradesh, Uttarakhand")):
        model = FakeChatModel([[SEARCHED, ("register_his_patient", patient)], "Please choose."])
        with TestClient(app_with(model)) as client:
            body = chat(client, "Register Bagvati", headers=ADMIN)
        reply = next(m for m in model.calls[1]["messages"] if m["role"] == "tool" and "FIELD_NEEDS_CHOICE" in m["content"])
        assert expected in reply["content"] and body["approvalPreview"] is None


def test_guided_registration_without_a_tool_calling_model_asks_location_after_the_personal_details():
    """Cloud providers and the no-model fallback use the guided flow; it must not stop at Pincode."""
    from test_enterprise_agent import build_his_mock

    from his_ai.native_workspace import create_app

    app = create_app(5257, 5173, None, "gemini-3.5-flash-lite", transport=build_his_mock())
    with TestClient(app) as client:
        first = chat(client, "Register new patient Miss Bagvati age 26 mobile 9876500011", headers=ADMIN,
                     contextRoute="patient-registration")
        assert first["taskState"]["collectedFields"]["First Name"] == "Bagvati"  # "Miss" is the title, not the name
        conv = {"conversationId": first["conversationId"], "contextRoute": "patient-registration"}
        asked = chat(client, "Save / Confirm Now", headers=ADMIN, **conv)
        assert asked["approvalPreview"] is None
        assert asked["followUps"][0] == "Uttar Pradesh, Varanasi, Barki"
        assert "Uttar Pradesh / Varanasi / Barki" in asked["answer"]
        done = chat(client, "Uttar Pradesh, Varanasi, Sarnath", headers=ADMIN, **conv)
    args = done["approvalPreview"]["arguments"]
    assert (args["StateId"], args["DistrictId"], args["CityId"], args["CorporateId"]) == (26, 712, 9002, 1)
    fill = next(a for a in done["uiActions"] if a["type"] == "fill_fields")["fields"]
    assert fill["CityId"] == "9002" and fill["City"] == "Sarnath"


def test_guided_registration_asks_every_mandatory_field_before_optional_ones():
    """Owner 2026-12-08: State/District/City is mandatory and must not wait behind optional fields."""
    from test_enterprise_agent import build_his_mock

    from his_ai.native_workspace import create_app

    app = create_app(5257, 5173, None, "gemini-3.5-flash-lite", transport=build_his_mock())
    with TestClient(app) as client:
        body = chat(client, "Register new patient Miss Bagvati age 26 mobile 9876500011", headers=ADMIN,
                    contextRoute="patient-registration")
    assert body["followUps"][0] == "Uttar Pradesh, Varanasi, Barki"
    assert body["taskState"]["missingRequiredFields"] == ["Location"]
    assert "Ask the user" not in body["answer"] and "State, District and City are mandatory" in body["answer"]
    assert "Required field" in body["answer"] and "of 15" not in body["answer"]


def test_duplicate_check_waits_for_the_mobile_number():
    """A name-only search is no duplicate check: say nothing until the mobile number is known."""
    from test_enterprise_agent import build_his_mock

    from his_ai.native_workspace import create_app

    app = create_app(5257, 5173, None, "gemini-3.5-flash-lite", transport=build_his_mock())
    with TestClient(app) as client:
        first = chat(client, "add new patient bagvati age 26", headers=ADMIN, contextRoute="patient-registration")
        assert "duplicate" not in first["answer"].casefold()
        assert all(t != "search_patients" for t in first["toolsUsed"])
        conv = {"conversationId": first["conversationId"], "contextRoute": "patient-registration"}
        chat(client, "Miss", headers=ADMIN, **conv)
        with_mobile = chat(client, "9876500011", headers=ADMIN, **conv)
    assert "search_patients" in with_mobile["toolsUsed"]
    assert "9876500011" in with_mobile["answer"] and "duplicate" in with_mobile["answer"].casefold()


def test_appointment_request_never_reads_filler_words_as_a_doctor_name():
    """Live test 2026-12-08: "with any available doctor for patient UHID 1" set Doctor = "for patient UHID"."""
    from datetime import date

    from his_ai.workflow_engine import appointment_fields

    today = date(2026, 12, 8)
    got = appointment_fields("Book an OPD appointment for tomorrow with any available doctor for patient UHID 1", today)
    assert "Doctor" not in got
    assert got["UHID"] == "1" and got["Appointment Date"] == "2026-12-09"

    assert appointment_fields("book with Dr. Rajan Sahi on 10-12-2026", today)["Doctor"] == "Rajan Sahi"
    named = appointment_fields("appointment with doctor Anshu Yadav for UHID GWS/26/0042 today", today)
    assert named["Doctor"] == "Anshu Yadav" and named["UHID"] == "GWS/26/0042"
    assert named["Appointment Date"] == "2026-12-08"


def test_a_name_word_fills_only_one_name_field():
    """Owner test 2026-12-09: "add new patient name Raj vishwakarma age is 27" gave Middle Name "vishwakarma" and
    Last Name "Vishwakarma": the model's extraction repeated the surname as a middle name."""
    from his_ai.workflow_engine import dedupe_name_parts

    collected = {"First Name": "Raj", "Middle Name": "vishwakarma", "Last Name": "Vishwakarma"}
    dedupe_name_parts(collected)
    assert collected == {"First Name": "Raj", "Last Name": "Vishwakarma"}

    real_middle = {"First Name": "Raj", "Middle Name": "Kumar", "Last Name": "Vishwakarma"}
    dedupe_name_parts(real_middle)
    assert real_middle["Middle Name"] == "Kumar"

    skipped = {"First Name": "Raj", "Middle Name": "__skipped__", "Last Name": "Raj"}
    dedupe_name_parts(skipped)
    assert skipped["Middle Name"] == "__skipped__"


@pytest.mark.parametrize(("label", "field_type", "spoken", "value"), [
    ("Contact Number", "tel", "880-880-5046.", "8808805046"),
    ("Mobile Number", "tel", "98765 43210.", "9876543210"),
    ("Pincode", "text", "221010.", "221010"),
    ("Email", "email", "orders@rrb.in.", "orders@rrb.in"),
])
def test_a_spoken_value_with_the_sentence_full_stop_is_accepted(label, field_type, spoken, value):
    """Voice test 2026-12-12: Whisper ends every transcript with "." ("to 880-880-5046."), which failed the check."""
    from his_ai.guided_form import FormField, validate_answer
    assert validate_answer(FormField(label, False, field_type, (), "", False), spoken)[0] == value


def test_a_spoken_vendor_number_is_filled():
    from his_ai.vendor_desk import _validated, parse_vendor_request
    request = parse_vendor_request("Change the contact number of vendor RRB to 880-880-5046.")
    assert _validated(request.field, request.value) == ("8808805046", "")
