"""Prompt-cache warm-up: opening the assistant pre-reads the user's system prompt and tools while the model is idle."""

import asyncio
import json

import httpx
import pytest
from fastapi.testclient import TestClient
from test_enterprise_agent import build_his_mock

from his_ai.agent_loop import system_prompt
from his_ai.model import ChatTurn, OpenAIChatModel, ToolCall
from his_ai.model_queue import ModelBusy, ModelQueue
from his_ai.native_workspace import create_app

PROACTIVE = "/internal/workspace/proactive?branchId=1&roleId=5101&route=dashboard"


class WarmModel:
    def __init__(self, *, external: bool = False):
        self.external = external
        self.warmed: list[tuple[list[dict], list[dict]]] = []
        self.chats: list[tuple[list[dict], list[dict]]] = []

    async def warm(self, messages, tools):
        self.warmed.append((messages, tools))

    async def chat(self, messages, tools):
        self.chats.append((messages, tools))
        return ChatTurn(content="", tool_calls=(ToolCall(id="f", name="final_answer", arguments={"answer": "ok"}),))


def test_opening_the_assistant_warms_exactly_the_prefix_the_next_question_uses():
    model = WarmModel()
    with TestClient(create_app(5257, 5173, None, "gemini-3.5-flash-lite", build_his_mock(), agent_model=model)) as client:
        headers = {"Authorization": "Bearer valid-pharmacist"}
        assert client.get(PROACTIVE, headers=headers).status_code == 200
        assert len(model.warmed) == 1
        warm_messages, warm_tools = model.warmed[0]
        assert warm_messages[0] == {"role": "system", "content": system_prompt()}
        client.post("/internal/workspace/chat", headers=headers, json={"branchId": 1, "roleId": 5101, "query": "What should I check before saving a GRN?"})
        # (A bare "hi" is answered in code since 2026-12-11 and never reaches the model.)
        chat_messages, chat_tools = model.chats[0]
        # Same system message and the same permitted tools in the same order: the model server reuses the cache.
        assert chat_messages[0] == warm_messages[0] and chat_tools == warm_tools
        names = {t["function"]["name"] for t in warm_tools}
        assert "create_his_user" not in names  # a pharmacist's warm-up never carries tools the role cannot use


def test_warm_up_is_skipped_for_an_external_provider_or_a_busy_model():
    external = WarmModel(external=True)
    with TestClient(create_app(5257, 5173, None, "gemini-3.5-flash-lite", build_his_mock(), agent_model=external)) as client:
        assert client.get(PROACTIVE, headers={"Authorization": "Bearer valid-pharmacist"}).status_code == 200
    assert external.warmed == []  # nothing is sent off the network just to warm a cache

    private = WarmModel()
    app = create_app(5257, 5173, None, "gemini-3.5-flash-lite", build_his_mock(), agent_model=private)
    with TestClient(app) as client:
        app.state.model_queue.active = 1  # a user question is running
        assert client.get(PROACTIVE, headers={"Authorization": "Bearer valid-pharmacist"}).status_code == 200
        app.state.model_queue.active = 0
    assert private.warmed == []


def test_try_slot_never_waits():
    async def run():
        queue = ModelQueue(1, 4, 5)
        async with queue.try_slot():
            assert queue.active == 1
            with pytest.raises(ModelBusy):
                async with queue.try_slot():
                    pass
        assert queue.active == 0

    asyncio.run(run())


def test_model_warm_reads_the_prompt_and_generates_one_token():
    seen = []

    def server(request):
        seen.append(json.loads(request.content))
        return httpx.Response(200, json={"choices": [{"message": {"role": "assistant", "content": "."}}]})

    model = OpenAIChatModel("http://127.0.0.1:18080/v1", "local", transport=httpx.MockTransport(server))
    tools = [{"type": "function", "function": {"name": "t", "parameters": {"type": "object"}}}]
    asyncio.run(model.warm([{"role": "system", "content": "rules"}], tools))
    body = seen[0]
    assert body["max_tokens"] == 1 and body["stream"] is False and body["tools"] == tools
    assert body["messages"][0] == {"role": "system", "content": "rules"}


def test_activating_a_local_model_warms_it_so_the_first_question_is_not_cold():
    model = WarmModel()
    app = create_app(5257, 5173, None, "gemini-3.5-flash-lite", build_his_mock(), agent_model=model,
                     workspace_secret="s" * 40, provider_env={})
    with TestClient(app) as client:
        saved = client.post("/internal/workspace/admin/ai-provider", headers={"Authorization": "Bearer valid-admin"},
                            json={"branchId": 1, "roleId": 5101, "provider": "local", "activate": True})
        assert saved.status_code == 200
        assert len(model.warmed) == 1 and model.warmed[0][0][0]["content"] == system_prompt()
