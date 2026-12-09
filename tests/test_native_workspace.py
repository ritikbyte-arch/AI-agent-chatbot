"""The single chat pipeline: request boundary, removed answer routes, tracing and menu revalidation."""

import httpx
from fastapi.testclient import TestClient
from langsmith import get_tracing_context
from test_enterprise_agent import build_his_mock

from his_ai.model import ChatTurn, ToolCall
from his_ai.native_workspace import create_app

CHAT = "/internal/workspace/chat"
QUESTION = {"branchId": 1, "roleId": 5101, "query": "How do I register a patient?"}


def final(answer: str) -> ChatTurn:
    return ChatTurn(content="", tool_calls=(ToolCall(id="call-final", name="final_answer", arguments={"answer": answer}),))


class CountingTransport(httpx.MockTransport):
    """HIS mock that records every request, so a test can prove nothing reached HIS."""

    def __init__(self, inner: httpx.MockTransport):
        self.paths: list[str] = []

        def handler(request: httpx.Request) -> httpx.Response:
            self.paths.append(request.url.path)
            return inner.handle_request(request)

        super().__init__(handler)


def test_old_answer_routes_are_removed():
    """/knowledge and /reply were merged into /chat (P1 step 6); they must not come back as a second pipeline."""
    client = TestClient(create_app(5257, 5173, None, "gemini-3.5-flash-lite", build_his_mock()))
    headers = {"Authorization": "Bearer valid-admin"}
    assert client.post("/internal/workspace/knowledge", headers=headers, json=QUESTION | {"compose": True}).status_code == 404
    assert client.post("/internal/workspace/reply", headers=headers, json={"branchId": 1, "roleId": 5101, "intent": "intro"}).status_code == 404


def test_chat_boundary_rejects_bad_requests_before_his_or_the_model():
    calls = 0

    class Model:
        async def chat(self, messages, tools):
            nonlocal calls
            calls += 1
            return final("Open Patient Registration.")

    his = CountingTransport(build_his_mock())
    client = TestClient(create_app(5257, 5173, None, "gemini-3.5-flash-lite", his, agent_model=Model()))
    headers = {"Authorization": "Bearer valid-admin", "Origin": "http://localhost:5173"}

    assert client.post(CHAT, json=QUESTION).status_code == 401
    assert client.post(CHAT, headers=headers | {"Authorization": "Basic abc"}, json=QUESTION).status_code == 401
    assert client.post(CHAT, headers=headers | {"Origin": "http://other.test"}, json=QUESTION).status_code == 403
    assert client.post(CHAT, headers=headers, json=QUESTION | {"patientId": "record-marker"}).status_code == 400
    too_large = client.post(CHAT, headers=headers, json=QUESTION | {"query": "x" * 17_000})
    assert too_large.status_code == 413 and too_large.json() == {"code": "REQUEST_TOO_LARGE"}
    assert his.paths == [] and calls == 0

    wrong_role = client.post(CHAT, headers=headers, json=QUESTION | {"roleId": 12})
    assert wrong_role.status_code == 403 and wrong_role.json() == {"code": "HIS_ROLE_REQUIRED"}
    expired = client.post(CHAT, headers=headers | {"Authorization": "Bearer expired"}, json=QUESTION)
    assert expired.status_code == 401
    assert calls == 0

    ok = client.post(CHAT, headers=headers, json=QUESTION)
    assert ok.status_code == 200 and ok.json()["answer"] == "Open Patient Registration." and calls == 1
    assert ok.headers["Cache-Control"] == "no-store"


def test_chat_keeps_his_prompts_out_of_ambient_tracing(monkeypatch):
    monkeypatch.setenv("LANGSMITH_TRACING", "true")
    trace_modes = []

    class Model:
        async def chat(self, messages, tools):
            trace_modes.append(get_tracing_context()["enabled"])
            return final("Use the search box first.")

    client = TestClient(create_app(5257, 5173, None, "gemini-3.5-flash-lite", build_his_mock(), agent_model=Model()))
    response = client.post(CHAT, headers={"Authorization": "Bearer valid-admin"}, json=QUESTION)
    assert response.status_code == 200
    assert trace_modes and not any(trace_modes)


def test_chat_withholds_the_answer_when_the_menu_changes_during_the_turn():
    menu = [{"url": "patient-registration", "subMenuName": "Patient Registration"}]

    class Model:
        async def chat(self, messages, tools):
            menu.clear()  # access is revoked while the model is answering
            return final("Check for an existing registration.")

    transport = build_his_mock(token_routes={"Bearer test-learner": menu})
    app = create_app(5257, 5173, None, "gemini-3.5-flash-lite", transport=transport, agent_model=Model())
    with TestClient(app, headers={"Authorization": "Bearer test-learner"}) as client:
        response = client.post(CHAT, json=QUESTION | {"query": "Walk me through Patient Registration."})
        assert response.status_code == 403
        assert response.json() == {"code": "HIS_SCREEN_REQUIRED"}


def test_health_reports_the_private_chat_model():
    class Model:
        async def chat(self, messages, tools):
            return final("ok")

    with_model = TestClient(create_app(5257, 5173, None, "gemini-3.5-flash-lite", build_his_mock(), agent_model=Model()))
    assert with_model.get("/health/ready").json()["privateModelConfigured"] is True
    without = TestClient(create_app(5257, 5173, None, "gemini-3.5-flash-lite", build_his_mock()))
    assert without.get("/health/ready").json()["privateModelConfigured"] is False
