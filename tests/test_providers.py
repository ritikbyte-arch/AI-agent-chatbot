"""Runtime model selection: local model or Gemini / OpenAI / Claude with an admin-supplied API key."""

import asyncio
import json
import sqlite3

import httpx
import pytest
from fastapi.testclient import TestClient
from test_enterprise_agent import build_his_mock

from his_ai.anthropic_model import AnthropicChatModel, to_anthropic
from his_ai.model import ChatTurn, OpenAIChatModel, ToolCall
from his_ai.native_workspace import create_app
from his_ai.providers import ProviderError, ProviderManager, SecretBox
from his_ai.workspace_store import WorkspaceStore

SECRET = "s" * 40
OPENAI_KEY = "sk-test-0123456789abcdWXYZ"
CLAUDE_KEY = "sk-ant-test-0123456789LAST"
GROQ_KEY = "gsk_test_0123456789abcdGROQ"  # a made-up test value
ADMIN = {"Authorization": "Bearer valid-admin"}
STAFF = {"Authorization": "Bearer valid-pharmacist"}
SCOPE = {"branchId": 1, "roleId": 5101}
PROVIDER_URL = "/internal/workspace/admin/ai-provider"


def test_vendor_evaluation_requires_admin_and_rejects_custom_content(monkeypatch):
    from his_ai import native_workspace
    calls = []

    async def run(manager, provider):
        calls.append(provider)
        return {"provider": provider, "model": "fixture", "checks": [{"name": "City", "passed": True}]}

    monkeypatch.setattr(native_workspace, "evaluate_vendor", run)
    with TestClient(app()) as client:
        url = PROVIDER_URL + "/vendor-evaluation"
        body = SCOPE | {"provider": "gemini"}
        assert client.post(url, json=body).status_code == 401
        assert client.post(url, headers=STAFF, json=body).status_code == 403
        for change in ({"query": "private"}, {"apiKey": OPENAI_KEY}, {"provider": "unknown"}, {"model": "custom"}):
            assert client.post(url, headers=ADMIN, json=body | change).status_code == 400
        assert not calls
        result = client.post(url, headers=ADMIN, json=body)
        assert result.status_code == 200 and result.json()["checks"][0]["passed"]
        assert result.headers["cache-control"] == "no-store"
        assert client.post(url, headers=ADMIN, json=body).status_code == 429
        assert calls == ["gemini"]


def test_vendor_evaluation_never_falls_back_when_cloud_key_is_missing():
    from his_ai.vendor_evaluation import evaluate_vendor
    transport = CloudMock()
    with pytest.raises(ProviderError) as error:
        asyncio.run(evaluate_vendor(manager(transport=transport), "anthropic"))
    assert error.value.code == "API_KEY_REQUIRED"
    assert not transport.requests


def test_vendor_evaluation_keeps_inputs_and_responses_private(monkeypatch):
    from his_ai import vendor_evaluation
    transport = CloudMock()
    providers = manager(transport=transport)
    providers.save("groq", model="fixture-model", api_key=GROQ_KEY, clear_key=False)
    before = providers.status()["active"]
    prompt = json.dumps({"system": "Synthetic only", "user": "Example"})
    monkeypatch.setattr(vendor_evaluation, "_probe", lambda: [prompt])
    with pytest.raises(ProviderError) as error:
        asyncio.run(vendor_evaluation.evaluate_vendor(providers, "groq"))
    assert error.value.code == "PROVIDER_INVALID_RESPONSE"
    assert len(transport.requests) == 1
    sent = json.loads(transport.requests[0].content)
    assert [m["content"] for m in sent["messages"]] == ["Synthetic only", "Example"]
    assert sent["max_tokens"] == 1600 and "tools" not in sent
    assert providers.status()["active"] == before
    assert GROQ_KEY not in str(error.value)


def reply(status: int, payload: dict, content_type: str = "application/json") -> httpx.Response:
    # A real (unread) stream, as from the network, so the model clients' streaming reads are exercised.
    return httpx.Response(status, headers={"Content-Type": content_type}, stream=httpx.ByteStream(json.dumps(payload).encode()))


class CloudMock(httpx.MockTransport):
    """Stands in for the OpenAI, Gemini and Anthropic APIs and records what was sent."""

    def __init__(self, valid_keys=(OPENAI_KEY, CLAUDE_KEY, GROQ_KEY)):
        self.requests: list[httpx.Request] = []

        def handler(request: httpx.Request) -> httpx.Response:
            self.requests.append(request)
            key = request.headers.get("x-api-key") or request.headers.get("Authorization", "").removeprefix("Bearer ")
            if key not in valid_keys:
                return reply(401, {"error": {"message": f"bad key {key}"}})
            if request.url.path.endswith("/models"):
                return reply(200, {"data": [
                    {"id": "gpt-5.5"}, {"id": "text-embedding-3-large"}, {"id": "claude-sonnet-5-5"},
                    {"id": "openai/gpt-oss-120b"}, {"id": "meta-llama/llama-prompt-guard-2-86m"},
                    {"id": "openai/gpt-oss-safeguard-20b"}, {"id": "canopylabs/orpheus-v1-english"},
                    {"id": "whisper-large-v3-turbo"}]})
            if request.url.host == "api.anthropic.com":
                return reply(200, {"content": [{"type": "text", "text": "OK"}], "stop_reason": "end_turn"})
            return reply(200, {"choices": [{"message": {"content": "OK"}}]})

        super().__init__(handler)


def manager(store=None, transport=None, **kwargs):
    defaults = {"secret": SECRET, "local_base_url": "http://127.0.0.1:18080/v1", "local_model": "qwen3-4b-instruct",
                "env": {}, "transport": transport or CloudMock()}
    return ProviderManager(store or WorkspaceStore(":memory:", SECRET), **(defaults | kwargs))


def test_api_keys_are_encrypted_at_rest_and_bound_to_their_provider(tmp_path):
    store = WorkspaceStore(tmp_path / "ws.sqlite3", SECRET)
    providers = manager(store)
    providers.save("openai", model="gpt-5.5", api_key=OPENAI_KEY, clear_key=False)

    raw = sqlite3.connect(tmp_path / "ws.sqlite3").execute(
        "SELECT key_cipher, key_hint FROM workspace_ai_providers WHERE provider='openai'").fetchone()
    assert OPENAI_KEY.encode() not in raw[0] and raw[1] == "WXYZ"
    box = SecretBox(SECRET)
    assert box.open("openai", raw[0]) == OPENAI_KEY
    with pytest.raises(ProviderError) as moved:  # a ciphertext copied to another provider does not decrypt
        box.open("anthropic", raw[0])
    assert moved.value.code == "STORED_KEY_UNREADABLE"
    with pytest.raises(ProviderError):
        SecretBox("t" * 40).open("openai", raw[0])


def test_status_never_returns_a_key_and_saving_keys_needs_the_workspace_secret():
    providers = manager()
    providers.save("anthropic", model=None, api_key=CLAUDE_KEY, clear_key=False)
    status = providers.status()
    assert CLAUDE_KEY not in json.dumps(status)
    claude = next(p for p in status["providers"] if p["id"] == "anthropic")
    assert claude["keyConfigured"] and claude["keyHint"] == "••••LAST" and claude["model"] == "claude-sonnet-5-5"

    no_secret = manager(secret=None)
    with pytest.raises(ProviderError) as missing:
        no_secret.save("openai", model="gpt-5.5", api_key=OPENAI_KEY, clear_key=False)
    assert missing.value.code == "WORKSPACE_SECRET_REQUIRED"
    for bad in ("short", "has space in it 123456", "x" * 600):
        with pytest.raises(ProviderError):
            providers.save("openai", model="gpt-5.5", api_key=bad, clear_key=False)
    with pytest.raises(ProviderError):
        providers.save("local", model=None, api_key=OPENAI_KEY, clear_key=False)  # the local model takes no key
    with pytest.raises(ProviderError):
        providers.save("openai", model="../../etc", api_key=None, clear_key=False)


def test_switching_provider_takes_effect_without_restart_and_falls_back_when_unusable():
    default = object()
    providers = manager(default_client=default, local_base_url=None)
    assert providers.current().client is default  # nothing chosen yet: the deployment default answers

    with pytest.raises(ProviderError) as no_key:
        providers.activate("openai")
    assert no_key.value.code == "API_KEY_REQUIRED"
    with pytest.raises(ProviderError) as no_model:  # OpenAI has no default model; the admin must pick one
        providers.save("openai", model=None, api_key=OPENAI_KEY, clear_key=False)
        providers.activate("openai")
    assert no_model.value.code == "MODEL_REQUIRED"

    providers.save("openai", model="gpt-5.5", api_key=None, clear_key=False)  # keeps the saved key
    providers.activate("openai")
    active = providers.current()
    assert active.provider == "openai" and active.external and active.model_name == "gpt-5.5"
    assert isinstance(active.client, OpenAIChatModel) and providers.current() is active  # cached

    providers.save("openai", model=None, api_key=None, clear_key=True)
    assert providers.current().client is default  # key removed: back to the safe default, never a crash


def test_gemini_can_use_the_environment_key():
    providers = manager(env={"GEMINI_API_KEY": "AIza-env-key-0123456789"})
    gemini = next(p for p in providers.status()["providers"] if p["id"] == "gemini")
    assert gemini["keySource"] == "environment" and gemini["keyHint"] is None
    providers.activate("gemini")
    assert providers.current().model_name == "gemini-3.5-flash-lite"


def test_connection_test_lists_chat_models_and_maps_bad_keys_to_a_code():
    transport = CloudMock()
    providers = manager(transport=transport)
    result = asyncio.run(providers.test("openai", api_key=OPENAI_KEY, model="gpt-5.5"))
    assert result["ok"] and result["modelOk"] and "text-embedding-3-large" not in result["models"]
    assert all(str(r.url).startswith("https://api.openai.com/v1/") for r in transport.requests)
    sent = json.loads(transport.requests[-1].content)
    assert "max_completion_tokens" in sent and "max_tokens" not in sent and "temperature" not in sent

    bad = asyncio.run(providers.test("openai", api_key="sk-wrong-0123456789abcdef", model=None))
    assert bad == {"ok": False, "code": "INVALID_API_KEY"}  # the provider's error text (echoing the key) is dropped

    claude = asyncio.run(providers.test("anthropic", api_key=CLAUDE_KEY, model="claude-sonnet-5-5"))
    assert claude["ok"] and claude["modelOk"]
    assert transport.requests[-1].headers["x-api-key"] == CLAUDE_KEY
    assert transport.requests[-1].headers["anthropic-version"]


def test_claude_conversion_keeps_tool_calls_and_results_paired():
    system, turns = to_anthropic([
        {"role": "system", "content": "You are the HIS assistant."},
        {"role": "user", "content": "Stock?"},
        {"role": "assistant", "content": "", "tool_calls": [
            {"id": "c1", "type": "function", "function": {"name": "stock", "arguments": '{"days": 30}'}},
            {"id": "c2", "type": "function", "function": {"name": "grn", "arguments": "{}"}}]},
        {"role": "tool", "tool_call_id": "c1", "content": "3 batches"},
        {"role": "tool", "tool_call_id": "c2", "content": "none"},
    ])
    assert system == "You are the HIS assistant."
    assert [t["role"] for t in turns] == ["user", "assistant", "user"]
    assert [b["input"] for b in turns[1]["content"] if b["type"] == "tool_use"] == [{"days": 30}, {}]
    assert [b["tool_use_id"] for b in turns[2]["content"]] == ["c1", "c2"]


def test_claude_streams_text_and_tool_calls():
    events = [
        ("content_block_start", {"index": 0, "content_block": {"type": "text", "text": ""}}),
        ("content_block_delta", {"index": 0, "delta": {"type": "text_delta", "text": "Check"}}),
        ("content_block_start", {"index": 1, "content_block": {"type": "tool_use", "id": "t1", "name": "final_answer"}}),
        ("content_block_delta", {"index": 1, "delta": {"type": "input_json_delta", "partial_json": '{"answer": "Do'}}),
        ("content_block_delta", {"index": 1, "delta": {"type": "input_json_delta", "partial_json": 'ne"}'}}),
        ("message_stop", {}),
    ]
    body = "".join(f"event: {name}\ndata: {json.dumps({'type': name} | data)}\n\n" for name, data in events)
    transport = httpx.MockTransport(lambda r: httpx.Response(
        200, headers={"Content-Type": "text/event-stream"}, stream=httpx.ByteStream(body.encode())))
    model = AnthropicChatModel(CLAUDE_KEY, "claude-sonnet-5-5", transport=transport)
    streamed: list[str] = []

    turn = asyncio.run(model.chat([{"role": "user", "content": "hi"}], [], on_text=streamed.append))
    assert "".join(streamed) == "Check" and turn.content == "Check"
    assert turn.tool_calls == (ToolCall(id="t1", name="final_answer", arguments={"answer": "Done"}),)


def app(**kwargs):
    return create_app(5257, 5173, None, "gemini-3.5-flash-lite", build_his_mock(), workspace_secret=SECRET,
                      local_model_url="http://127.0.0.1:18080/v1", local_model_id="qwen3-4b-instruct",
                      provider_env={}, provider_transport=CloudMock(), **kwargs)


def test_admin_endpoints_are_admin_only_audited_and_switch_the_answering_model():
    answers: list[str] = []

    class LocalModel:
        model = "qwen3-4b-instruct"

        async def chat(self, messages, tools):
            answers.append("local")
            return ChatTurn(content="", tool_calls=(ToolCall(id="f", name="final_answer", arguments={"answer": "Local."}),))

    with TestClient(app(agent_model=LocalModel())) as client:
        for method, url, body in (("get", PROVIDER_URL, None), ("post", PROVIDER_URL, SCOPE | {"provider": "openai"}),
                                  ("post", PROVIDER_URL + "/test", SCOPE | {"provider": "openai"})):
            kwargs = {"params": SCOPE} if body is None else {"json": body}
            assert getattr(client, method)(url, headers=STAFF, **kwargs).status_code == 403
            assert getattr(client, method)(url, **kwargs).status_code == 401

        status = client.get(PROVIDER_URL, headers=ADMIN, params=SCOPE)
        assert status.status_code == 200 and status.json()["secretConfigured"] is True
        assert status.headers["Cache-Control"] == "no-store"

        bad = client.post(PROVIDER_URL, headers=ADMIN, json=SCOPE | {"provider": "evil", "apiKey": OPENAI_KEY})
        assert bad.status_code == 400

        saved = client.post(PROVIDER_URL, headers=ADMIN, json=SCOPE | {
            "provider": "openai", "model": "gpt-5.5", "apiKey": OPENAI_KEY, "activate": True})
        assert saved.status_code == 200 and OPENAI_KEY not in saved.text
        assert saved.json()["active"] == {"provider": "openai", "model": "gpt-5.5", "external": True}

        tested = client.post(PROVIDER_URL + "/test", headers=ADMIN, json=SCOPE | {"provider": "openai"})
        assert tested.status_code == 200 and tested.json()["ok"] and "gpt-5.5" in tested.json()["models"]

        overview = client.get("/internal/workspace/admin/overview", headers=ADMIN, params=SCOPE).json()
        assert overview["providerStatus"]["active"]["provider"] == "openai"
        assert "admin_ai_provider_activate" in [e["eventType"] for e in overview["recentAuditLogs"]]
        assert OPENAI_KEY not in json.dumps(overview)

        back = client.post(PROVIDER_URL, headers=ADMIN, json=SCOPE | {"provider": "local", "activate": True})
        assert back.json()["active"]["provider"] == "local"


def test_groq_is_a_cloud_provider_with_its_own_key_and_fast_open_models(tmp_path):
    # Owner request 2026-12-11: Groq beside Gemini, OpenAI and Claude, default openai/gpt-oss-120b.
    transport = CloudMock()
    store = WorkspaceStore(tmp_path / "ws.sqlite3", SECRET)
    providers = manager(store, transport=transport)
    groq = next(p for p in providers.status()["providers"] if p["id"] == "groq")
    assert groq["external"] and groq["needsKey"] and groq["defaultModel"] == "openai/gpt-oss-120b"

    result = asyncio.run(providers.test("groq", api_key=GROQ_KEY, model="openai/gpt-oss-120b"))
    assert result["ok"] and result["modelOk"]
    assert all(str(r.url).startswith("https://api.groq.com/openai/v1/") for r in transport.requests)
    # Guard, safety-classifier, speech and voice models cannot answer staff questions.
    assert result["models"] == ["claude-sonnet-5-5", "gpt-5.5", "openai/gpt-oss-120b"]
    sent = json.loads(transport.requests[-1].content)
    assert "chat_template_kwargs" not in sent  # a llama.cpp-only setting

    providers.save("groq", model=None, api_key=GROQ_KEY, clear_key=False)
    assert GROQ_KEY not in json.dumps(providers.status())
    raw = sqlite3.connect(tmp_path / "ws.sqlite3").execute(
        "SELECT key_cipher FROM workspace_ai_providers WHERE provider='groq'").fetchone()
    assert GROQ_KEY.encode() not in raw[0]  # encrypted at rest
    active = providers.activate("groq")
    assert active.provider == "groq" and active.external and active.model_name == "openai/gpt-oss-120b"
