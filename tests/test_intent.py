"""Phase 1: the model reads a request into validated JSON and the existing code desks act on it (his_ai/intent.py)."""

from __future__ import annotations

import json
from typing import Any

import pytest
from fastapi.testclient import TestClient

from his_ai.intent import Intent, desk_commands, intent_schema, worth_understanding
from tests.test_agent_loop import FakeChatModel, app_with, chat
from tests.test_vendor_tools import STORE_ADMIN, _app_transport

PHARMACIST = {"Authorization": "Bearer valid-pharmacist"}


class JsonModel(FakeChatModel):
    """A private model that also returns scripted intent JSON."""

    def __init__(self, intents: list[dict[str, Any] | str], turns: list[Any] | None = None):
        super().__init__(turns or [])
        self.intents = list(intents)
        self.json_calls: list[dict[str, Any]] = []

    async def extract_json(self, messages, schema, *, max_tokens=160):
        self.json_calls.append({"messages": messages, "schema": schema})
        item = self.intents.pop(0) if self.intents else {"intent": "unclear"}
        return item if isinstance(item, str) else json.dumps(item)


def _ask(model, question, headers=STORE_ADMIN, **extra):
    with TestClient(app_with(model, _app_transport([]))) as client:
        return chat(client, question, headers=headers, **extra)


def _fills(body):
    out: dict[str, str] = {}
    for action in body["uiActions"]:
        if action["type"] == "fill_fields":
            out |= action["fields"]
    return out


SCREENS = {"vendor-master": "Medical Vendor Master", "purchase-order": "Purchase Order"}


# ---------------- Rendering intents as desk commands ----------------

@pytest.mark.parametrize(("data", "commands"), [
    ({"intent": "navigate", "screen": "vendor-master"}, ["open Medical Vendor Master"]),
    ({"intent": "vendor_view", "vendor": "SRP Group"}, ["show vendor SRP Group"]),
    ({"intent": "vendor_view", "vendor_id": 12}, ["show vendor id 12"]),
    ({"intent": "vendor_list", "status": "inactive"}, ["list inactive vendors"]),
    ({"intent": "vendor_edit", "vendor": "SRP Group", "changes": [{"field": "pincode", "value": "221405"},
                                                                  {"field": "contact", "value": "9123456780"}]},
     ["change pincode of vendor SRP Group to 221405", "change contact number of vendor SRP Group to 9123456780"]),
    ({"intent": "vendor_status", "vendor": "Kashi Medicos", "status": "active"}, ["activate vendor Kashi Medicos"]),
    ({"intent": "purchase_order", "vendor": "SRP Group", "items": [{"name": "crocin", "qty": 200}]},
     ["create PO for vendor SRP Group: crocin 200"]),
    ({"intent": "purchase_order", "items": [{"name": "paracetamol", "qty": 100}]},
     ["add paracetamol 100 to the purchase order"]),
    ({"intent": "patient_registration", "details": "Meena 30 female 9876512345"},
     ["register patient Meena 30 female 9876512345"]),
    ({"intent": "vendor_edit", "vendor": "SRP Group", "changes": []}, []),
    ({"intent": "knowledge"}, []),
    ({"intent": "navigate"}, []),
])
def test_intents_become_the_commands_the_desks_parse(data, commands):
    assert desk_commands(Intent.model_validate(data), SCREENS) == commands


def test_values_are_cleaned_before_they_reach_a_desk():
    intent = Intent.model_validate({"intent": "vendor_edit", "vendor": "SRP<script>", "changes": [
        {"field": "address", "value": "Lanka;\nDROP TABLE"}]})
    assert desk_commands(intent, SCREENS) == ["change address of vendor SRP script to Lanka DROP TABLE"]


def test_schema_offers_only_the_roles_screens_and_tools():
    schema = intent_schema(["vendor-master"], ["get_vendors"])
    assert schema["properties"]["screen"]["enum"] == ["vendor-master"]
    assert schema["properties"]["tools"]["items"]["enum"] == ["get_vendors"]


@pytest.mark.parametrize(("question", "worth"), [
    ("how do I approve a purchase order?", False), ("what is GRN", False), ("GRN kya hota hai", False),
    ("how many beds are free?", True), ("Update the postal code of SRP Group to 221405", True),
    ("order 200 crocin from SRP Group", True),
])
def test_plain_knowledge_questions_skip_the_extra_model_call(question, worth):
    assert worth_understanding(question) is worth


# ---------------- End to end through the chat endpoint ----------------

def test_a_paraphrased_vendor_edit_fills_the_screen_through_the_vendor_desk():
    model = JsonModel([{"intent": "vendor_edit", "vendor": "SRP Group",
                        "changes": [{"field": "pincode", "value": "221405"}]}])
    body = _ask(model, "Please correct the postal address code for SRP Group, it should be 221405")
    assert _fills(body) == {"PinCode": "221405"}
    assert body["uiActions"][0]["type"] == "navigate" and body["uiActions"][0]["route"] == "vendor-master"
    assert model.calls == []  # no agent loop
    assert "vendor-master" in model.json_calls[0]["schema"]["properties"]["screen"]["enum"]


def test_several_changes_are_filled_together():
    model = JsonModel([{"intent": "vendor_edit", "vendor": "SRP Group", "changes": [
        {"field": "pincode", "value": "221405"}, {"field": "contact", "value": "9123456780"}]}])
    body = _ask(model, "change SRP Group pincode to 221405 and phone to 9123456780")
    assert _fills(body) == {"PinCode": "221405", "Contact Number": "9123456780"}


def test_an_invalid_value_is_still_refused_by_the_desk():
    model = JsonModel([{"intent": "vendor_edit", "vendor": "SRP Group",
                        "changes": [{"field": "contact", "value": "12345"}]}])
    body = _ask(model, "SRP Group's phone is now 12345")
    assert _fills(body) == {}


def test_a_role_without_the_screen_gets_no_actions_whatever_the_model_says():
    model = JsonModel([{"intent": "vendor_status", "vendor": "SRP Group", "status": "inactive"}],
                      turns=["I can't do that."])
    body = _ask(model, "we stopped buying from SRP Group, disable them", headers=PHARMACIST)
    assert body["uiActions"] == [] and "get_vendors" not in body["toolsUsed"]
    # the pharmacist's schema never offered Vendor Master
    assert "vendor-master" not in model.json_calls[0]["schema"]["properties"]["screen"]["enum"]


def test_bad_json_falls_back_to_the_agent():
    model = JsonModel(["{not json"], turns=["Here is what I found."])
    body = _ask(model, "SRP Group moved somewhere new")
    assert body["answer"] == "Here is what I found." and len(model.calls) == 1


def test_a_screen_outside_the_role_is_dropped_from_the_intent():
    model = JsonModel([{"intent": "navigate", "screen": "role-master"}], turns=["Role Master is not in your menu."])
    body = _ask(model, "bring up the roles page", headers=PHARMACIST)
    assert not [a for a in body["uiActions"] if a["type"] == "navigate"]


def test_training_intent_opens_the_screen_training():
    model = JsonModel([{"intent": "training", "screen": "vendor-master"}])
    body = _ask(model, "can you train me on the vendor screen")
    assert body["trainingRoute"] == "vendor-master" and model.calls == []


def test_live_data_runs_the_named_read_tool_in_code():
    model = JsonModel([{"intent": "live_data", "tools": ["get_pharmacy_stock_and_expiry"], "days": 30}])
    with TestClient(app_with(model)) as client:  # default mock: pharmacist with Stock Receiving / Pharmacy Sale
        body = chat(client, "medicines going to expire soon")
    assert body["toolsUsed"] == ["get_pharmacy_stock_and_expiry"]
    assert "B-SOON" in body["answer"] and model.calls == []


def test_a_write_tool_named_by_the_model_is_never_run():
    model = JsonModel([{"intent": "live_data", "tools": ["create_update_vendor"]}], turns=["Done reading."])
    body = _ask(model, "save vendor SRP Group now")
    assert "create_update_vendor" not in body["toolsUsed"] and body["approvalPreview"] is None


def test_knowledge_questions_go_straight_to_the_agent():
    model = JsonModel([], turns=["Open the vendor, press Edit, change it and press Update."])
    _ask(model, "how do I edit a vendor's phone number?")
    assert model.json_calls == [] and len(model.calls) == 1


def test_follow_ups_give_the_model_the_record_in_focus():
    model = JsonModel([{"intent": "vendor_view", "vendor": "SRP Group"},
                       {"intent": "vendor_edit", "vendor": "SRP Group",
                        "changes": [{"field": "pincode", "value": "221410"}]}])
    with TestClient(app_with(model, _app_transport([]))) as client:
        first = chat(client, "details of SRP Group please", headers=STORE_ADMIN)
        body = chat(client, "change its pin to 221410", headers=STORE_ADMIN, conversationId=first["conversationId"])
    assert _fills(body) == {"PinCode": "221410"}
    context = model.json_calls[-1]["messages"][-1]["content"]
    assert "SRP Group" in context  # the record in focus came from the chat, not from the model's memory


# ---------------- Model busy (found live 2026-12-12: an SOP dump answered "correct the postal code of rrb") -------

class BusyModel(JsonModel):
    async def extract_json(self, messages, schema, *, max_tokens=160):
        self.json_calls.append({"messages": messages, "schema": schema})
        raise TimeoutError

    async def chat(self, messages, tools):
        self.calls.append({"messages": messages, "tools": tools})
        raise TimeoutError


def test_a_busy_model_gets_the_panels_busy_reply_not_a_guide_dump():
    model = BusyModel([])
    with TestClient(app_with(model, _app_transport([]))) as client:
        res = client.post("/internal/workspace/chat", headers=STORE_ADMIN, json={
            "branchId": 1, "roleId": 5101, "query": "please correct the postal code of SRP Group, it should be 221405"})
    # the panel shows "HIS AI is busy" with a retry and keeps the question (assistantIntegrations.ts)
    assert res.status_code == 503 and res.json()["code"] == "WORKSPACE_MODEL_BUSY"
    assert model.calls == []  # the agent is not asked to wait for the same busy model again


def test_a_failed_agent_answer_never_dumps_guides_for_an_action_request():
    model = JsonModel(["{bad json"])  # intent unusable -> agent, whose model then fails

    async def failing_chat(messages, tools):
        raise TimeoutError
    model.chat = failing_chat
    body = _ask(model, "SRP Group moved to a new pin code 221405")
    assert "not answering" in body["answer"] and "Related Platform Details" not in body["answer"]
    assert "SOP" not in body["answer"]


def test_a_busy_model_still_shows_one_guide_section_for_a_how_to_question():
    model = BusyModel([])
    body = _ask(model, "how do I edit a vendor's phone number?")
    assert "busy" in body["answer"].lower() and "Related Platform Details" not in body["answer"]


# ---------------- Cloud reasoning models (live 2026-12-12: Groq gpt-oss-120b) ----------------

@pytest.mark.parametrize(("thinking_off", "expected"), [(True, 160), (False, 1200)])
def test_reasoning_models_get_room_to_think_before_the_json(thinking_off, expected):
    """Groq answered 400 "max completion tokens reached before generating a valid document": hidden reasoning used the
    160-token intent budget. A model built with thinking on gets its normal answer budget instead."""
    import asyncio

    import httpx

    from his_ai.model import OpenAIChatModel
    sent = {}

    def handler(request: httpx.Request) -> httpx.Response:
        sent.update(json.loads(request.content))
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"intent": "chat"}'}}]})

    model = OpenAIChatModel("http://127.0.0.1:9/v1", "m", disable_thinking=thinking_off,
                            transport=httpx.MockTransport(handler))
    asyncio.run(model.extract_json([{"role": "user", "content": "hi"}], {"type": "object"}))
    assert sent["max_tokens"] == expected


class RejectingModel(JsonModel):
    """A cloud provider that refuses the JSON request (400) but answers normal chat."""

    async def extract_json(self, messages, schema, *, max_tokens=160):
        import httpx
        self.json_calls.append({"messages": messages, "schema": schema})
        request = httpx.Request("POST", "https://api.example.test/v1/chat/completions")
        raise httpx.HTTPStatusError("400", request=request, response=httpx.Response(400, request=request))


def test_a_provider_that_rejects_the_intent_request_falls_back_to_the_agent_not_busy():
    """Live 2026-12-12 on Groq: a 400 from the intent call showed "HIS AI is busy" for every action request."""
    model = RejectingModel([], turns=["Which vendor do you mean?"])
    body = _ask(model, "please correct the postal code of SRP Group, it should be 221405")
    assert "busy" not in body["answer"].lower()
    assert model.calls  # the agent answered


# ---------------- Several changes in one sentence, read in code (live 2026-12-12) ----------------

@pytest.mark.parametrize(("question", "expected"), [
    ("update SRP Group email to a@srp.in and credit days to 30",
     ["change email of vendor SRP Group to a@srp.in", "change credit days of vendor SRP Group to 30"]),
    ("change SRP Group pincode to 221405, contact to 9123456780 and gstin to 09AAACS1234A1Z9",
     ["change pincode of vendor SRP Group to 221405", "change contact of vendor SRP Group to 9123456780",
      "change gstin of vendor SRP Group to 09AAACS1234A1Z9"]),
    ("update SRP Group address to Lanka and Sigra, Varanasi", None),  # "and" inside one value
    ("update SRP Group email to a@srp.in", None),  # one change: the desk handles it as before
])
def test_several_changes_in_one_sentence_are_split(question, expected):
    from his_ai.vendor_desk import split_vendor_changes
    assert split_vendor_changes(question) == expected


def test_live_two_change_sentence_fills_both_fields_without_the_model():
    """Live: "update rrb email to orders@rrb.in and credit days to 30" answered "enter a valid email"."""
    model = JsonModel([])
    body = _ask(model, "update SRP Group email to a@srp.in and credit days to 45", contextRoute="vendor-master")
    assert _fills(body) == {"Email": "a@srp.in", "Credit Days": "45"}
    assert model.calls == []
    # a change that is not filled keeps its reason (the synthetic vendor already has 30 credit days)
    same = _ask(JsonModel([]), "update SRP Group email to a@srp.in and credit days to 30", contextRoute="vendor-master")
    assert _fills(same) == {"Email": "a@srp.in"} and "already 30" in same["answer"]


def test_a_navigate_intent_opens_the_screen_and_never_starts_a_form():
    """Live 2026-12-12 on Groq: "take me to the list of users" became "open User Master", which the guided user
    workflow (on for cloud providers) read as "create a user" and started asking for First Name and Password."""
    from tests.test_agent_loop import ADMIN, app_with, chat
    model = JsonModel([{"intent": "navigate", "screen": "user-master"}])
    model.external = True  # a cloud provider: the guided workflows are on
    with TestClient(app_with(model)) as client:
        body = chat(client, "take me to the list of users", headers=ADMIN)
    assert body["uiActions"] == [{"type": "navigate", "route": "user-master", "title": "User Master"}]
    assert body["taskState"] is None and "First Name" not in body["answer"]


# ---------------- Groq gpt-oss writes its answer as text in a made-up tool call (live 2026-12-12) ----------------

def _groq_tool_use_failed(generation: str):
    import httpx
    body = {"error": {"message": "Failed to parse tool call arguments as JSON", "type": "invalid_request_error",
                      "code": "tool_use_failed", "failed_generation": generation}}
    return httpx.MockTransport(lambda request: httpx.Response(400, json=body))


TOOLS = [{"type": "function", "function": {"name": n, "parameters": {"type": "object"}}}
         for n in ("get_vendors", "final_answer")]


def test_a_plain_text_answer_in_a_made_up_tool_call_is_used_as_the_answer():
    import asyncio

    from his_ai.model import OpenAIChatModel
    gen = '{"name": "answer", "arguments": The Dashboard shows **today\'s** activity cards.}'
    model = OpenAIChatModel("http://127.0.0.1:9/v1", "m", transport=_groq_tool_use_failed(gen))
    turn = asyncio.run(model.chat([{"role": "user", "content": "explain the dashboard"}], TOOLS))
    assert turn.content == "The Dashboard shows **today's** activity cards." and turn.tool_calls == ()


def test_a_broken_call_to_a_real_tool_still_fails():
    import asyncio

    import httpx

    from his_ai.model import OpenAIChatModel
    gen = '{"name": "get_vendors", "arguments": vendor rrb}'
    model = OpenAIChatModel("http://127.0.0.1:9/v1", "m", transport=_groq_tool_use_failed(gen))
    with pytest.raises(httpx.HTTPStatusError):
        asyncio.run(model.chat([{"role": "user", "content": "show rrb"}], TOOLS))


@pytest.mark.parametrize(("model_name", "effort"), [("openai/gpt-oss-120b", "low"), ("llama-3.3-70b-versatile", None)])
def test_groq_gpt_oss_thinks_briefly_so_the_answer_fits(model_name, effort):
    """Live 2026-12-12: gpt-oss spent the whole 1,200-token answer budget reasoning and returned no answer."""
    import asyncio

    import httpx

    from his_ai.providers import ProviderManager
    from his_ai.workspace_store import WorkspaceStore
    sent = {}

    def handler(request: httpx.Request) -> httpx.Response:
        from tests.test_providers import reply
        sent.update(json.loads(request.content))
        return reply(200, {"choices": [{"message": {"content": "ok"}}]})

    store = WorkspaceStore(":memory:", "test-secret-for-reasoning-effort-0123456789")
    manager = ProviderManager(store, secret="test-secret-for-reasoning-effort-0123456789", local_base_url=None,
                              local_model="x", transport=httpx.MockTransport(handler))
    client = manager.build("groq", model_name, "test-key")
    asyncio.run(client.chat([{"role": "user", "content": "hi"}], []))
    assert sent.get("reasoning_effort") == effort


def test_a_streamed_tool_use_failed_error_still_gives_the_answer():
    """Live 2026-12-12: streaming, Groq sends the tool_use_failed error as an SSE event inside a 200 response."""
    import asyncio

    import httpx

    from his_ai.model import OpenAIChatModel
    gen = '{"name": "answer", "arguments": A GRN (Goods Received Note) records what the store received.}'
    error = {"error": {"message": "Failed to parse tool call arguments as JSON", "type": "invalid_request_error",
                       "code": "tool_use_failed", "failed_generation": gen}}
    sse = ('data: {"choices":[{"index":0,"delta":{"role":"assistant","reasoning":"thinking"}}]}\n\n'
           f"data: {json.dumps(error)}\n\n")
    transport = httpx.MockTransport(lambda r: httpx.Response(
        200, headers={"Content-Type": "text/event-stream"}, stream=httpx.ByteStream(sse.encode())))
    shown: list[str] = []
    model = OpenAIChatModel("http://127.0.0.1:9/v1", "m", transport=transport)
    turn = asyncio.run(model.chat([{"role": "user", "content": "what is a GRN?"}], TOOLS, on_text=shown.append))
    assert turn.content == "A GRN (Goods Received Note) records what the store received." and turn.tool_calls == ()
    assert "".join(shown) == turn.content


def test_a_stream_that_ends_with_only_reasoning_is_asked_again_without_streaming():
    """Live 2026-12-12 on Groq gpt-oss: the stream ended ("stop") after the hidden reasoning, with no answer."""
    import asyncio

    import httpx

    from his_ai.model import OpenAIChatModel
    from tests.test_providers import reply
    sse = ('data: {"choices":[{"index":0,"delta":{"role":"assistant","reasoning":"User asks. Provide definition."}}]}\n\n'
           'data: {"choices":[{"index":0,"delta":{},"finish_reason":"stop"}]}\n\ndata: [DONE]\n\n')
    streamed: list[bool] = []
    choices: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        streamed.append(body["stream"])
        choices.append(body.get("tool_choice"))
        if streamed[-1]:
            return httpx.Response(200, headers={"Content-Type": "text/event-stream"}, stream=httpx.ByteStream(sse.encode()))
        return reply(200, {"choices": [{"message": {"content": "A GRN records goods received."}}]})

    shown: list[str] = []
    model = OpenAIChatModel("http://127.0.0.1:9/v1", "m", transport=httpx.MockTransport(handler))
    turn = asyncio.run(model.chat([{"role": "user", "content": "what is a GRN?"}], TOOLS, on_text=shown.append))
    assert streamed == [True, False] and choices == ["auto", "required"]
    assert turn.content == "A GRN records goods received." and "".join(shown) == turn.content


# ---------------- Provider usage limit (live 2026-12-12: Groq "tokens per day ... try again in 19m45s") ----------------

def _limited_transport(calls: list[str]):
    import httpx
    body = {"error": {"message": "Rate limit reached ... on tokens per day (TPD): Limit 200000, Used 199961",
                      "type": "tokens", "code": "rate_limit_exceeded"}}

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        return httpx.Response(429, headers={"Retry-After": "1185"}, json=body)
    return httpx.MockTransport(handler)


def test_a_long_retry_after_is_not_retried():
    import asyncio

    import httpx

    from his_ai.model import OpenAIChatModel
    calls: list[str] = []
    model = OpenAIChatModel("http://127.0.0.1:9/v1", "m", transport=_limited_transport(calls))
    with pytest.raises(httpx.HTTPStatusError):
        asyncio.run(model.chat([{"role": "user", "content": "hi"}], TOOLS))
    assert len(calls) == 1


def test_a_used_up_provider_allowance_is_named_not_called_busy():
    from his_ai.model import OpenAIChatModel
    from tests.test_agent_loop import ADMIN, app_with, chat
    calls: list[str] = []
    model = OpenAIChatModel("http://127.0.0.1:9/v1", "m", transport=_limited_transport(calls), disable_thinking=False,
                            external=True)
    with TestClient(app_with(model)) as client:
        body = chat(client, "what is hsn code", headers=ADMIN)
    assert "usage limit" in body["answer"] and "AI Model" in body["answer"], body["answer"]
    assert "busy" not in body["answer"]


@pytest.mark.parametrize("question", ["open User Master", "Open user master", "user master kholo"])
def test_open_a_screen_without_the_model_never_starts_its_form(question):
    """Voice test 2026-12-12: "यूज़र मास्टर खोलो" while Groq was over its limit (no intent) started the create-user
    form, because the guided user workflow ran before the plain "open a screen" check."""
    from tests.test_agent_loop import ADMIN, app_with, chat
    model = JsonModel([])  # the intent call gives nothing usable
    model.external = True  # a cloud provider: the guided workflows are on
    with TestClient(app_with(model)) as client:
        body = chat(client, question, headers=ADMIN)
    assert body["uiActions"] == [{"type": "navigate", "route": "user-master", "title": "User Master"}], body["answer"]
    assert body["taskState"] is None


@pytest.mark.parametrize(("question", "model_days", "shown", "hidden"), [
    # Live 2026-12-12, local model: "expiring soon" came back with days 30 and "show medicine stock" with days 7, so
    # batches were hidden. The window is the user's number, else 90 days for an expiry question, else none.
    ("Which medicines are expiring soon?", 7, ["B-SOON"], ["B-LATE"]),
    ("show medicine stock", 7, ["B-SOON", "B-LATE"], []),
    ("which medicines expire in 200 days", 30, ["B-SOON", "B-LATE"], []),
    ("medicines expiring in 10 days", 90, [], ["B-SOON", "B-LATE"]),
    ("dawai jo 2 months me expire hogi", 400, ["B-SOON"], ["B-LATE"]),
])
def test_the_expiry_window_comes_from_the_users_words_not_the_model(question, model_days, shown, hidden):
    model = JsonModel([{"intent": "live_data", "tools": ["get_pharmacy_stock_and_expiry"], "days": model_days}])
    with TestClient(app_with(model)) as client:  # mock batches: B-SOON in 12 days, B-LATE in 180 days
        body = chat(client, question)
    assert body["toolsUsed"] == ["get_pharmacy_stock_and_expiry"]
    for batch in shown:
        assert batch in body["answer"], body["answer"]
    for batch in hidden:
        assert batch not in body["answer"], body["answer"]


@pytest.mark.parametrize(("question", "days"), [
    ("Which medicines are expiring soon?", 90), ("near expiry items", 90), ("expire in 45 days", 45),
    ("expiring in 3 weeks", 21), ("2 mahine me expire", 60), ("show medicine stock", None),
    ("expiring in 5 years", 730),
])
def test_expiry_window(question, days):
    from his_ai.enterprise_agent import expiry_window
    assert expiry_window(question) == days
