"""The private model can report healthy on /health yet no longer generate (seen on 9 Dec 2026).

The AI service checks real generation instead: a one-token completion with a short, hard time limit, cached so it
never runs on a user's request, plus the outcome of real chats on the local model.
"""

import asyncio
import json
import logging
import time

import httpx
import pytest
from fastapi.testclient import TestClient
from test_enterprise_agent import build_his_mock

from his_ai.model_queue import ModelQueue
from his_ai.native_workspace import RequestModel, create_app
from his_ai.providers import ProviderManager
from his_ai.workspace_store import WorkspaceStore

SECRET = "s" * 40
LOCAL_URL = "http://127.0.0.1:18080/v1"
ADMIN = {"Authorization": "Bearer valid-admin"}
SCOPE = {"branchId": 1, "roleId": 5101}
PROVIDER_URL = "/internal/workspace/admin/ai-provider"


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


class LocalServer(httpx.MockTransport):
    """A llama.cpp server stand-in: 'ok' answers, 'hang' never finishes, 'error' fails, 'empty' sends no choices."""

    def __init__(self, mode: str = "ok"):
        self.mode = mode
        self.requests: list[httpx.Request] = []

        async def handler(request: httpx.Request) -> httpx.Response:
            self.requests.append(request)
            if self.mode == "hang":
                await asyncio.sleep(30)
            if self.mode == "error":
                return httpx.Response(500, json={"error": "slot unavailable"})
            if self.mode == "empty":
                return httpx.Response(200, json={"choices": []})
            return httpx.Response(200, json={"choices": [{"message": {"content": "OK"}, "finish_reason": "length"}]})

        super().__init__(handler)


def manager(server: LocalServer, clock: FakeClock | None = None, **kwargs) -> ProviderManager:
    defaults = {"secret": SECRET, "local_base_url": LOCAL_URL, "local_model": "qwen3-4b-instruct", "env": {},
                "transport": server, "probe_timeout": 0.2, "probe_interval": 60.0, "clock": clock or FakeClock()}
    return ProviderManager(WorkspaceStore(":memory:", SECRET), **(defaults | kwargs))


def local_entry(providers: ProviderManager) -> dict:
    return next(p for p in providers.status()["providers"] if p["id"] == "local")


def test_probe_asks_for_one_token_and_reports_ok():
    server = LocalServer()
    providers = manager(server, local_api_key="local-key-0123456789")
    assert local_entry(providers)["health"]["state"] == "unknown"  # never checked yet: no claim either way

    health = asyncio.run(providers.probe_local())

    assert health["state"] == "ok" and health["code"] is None and health["source"] == "probe"
    request = server.requests[0]
    assert request.url == LOCAL_URL + "/chat/completions"
    sent = json.loads(request.content)
    assert sent["max_tokens"] == 1 and sent["model"] == "qwen3-4b-instruct" and sent["stream"] is False
    assert request.headers["Authorization"] == "Bearer local-key-0123456789"
    assert local_entry(providers)["health"]["state"] == "ok"
    assert local_entry(providers)["available"] is True


def test_a_server_that_hangs_is_reported_degraded_within_the_probe_timeout(caplog):
    providers = manager(LocalServer("hang"), probe_timeout=0.1)

    async def timed() -> tuple[dict, float]:
        loop = asyncio.get_running_loop()
        started = loop.time()
        result = await providers.probe_local()
        return result, loop.time() - started

    with caplog.at_level(logging.WARNING, logger="his_ai.providers"):
        health, elapsed = asyncio.run(timed())

    assert elapsed < 2  # the hard limit holds even when the transport ignores httpx timeouts
    assert health["state"] == "degraded" and health["code"] == "PROVIDER_TIMEOUT"
    entry = local_entry(providers)
    assert entry["health"]["state"] == "degraded" and entry["health"]["code"] == "PROVIDER_TIMEOUT"
    assert any("PROVIDER_TIMEOUT" in r.getMessage() for r in caplog.records)


@pytest.mark.parametrize(("mode", "code"), [("error", "PROVIDER_UNAVAILABLE"), ("empty", "PROVIDER_INVALID_RESPONSE")])
def test_errors_and_empty_replies_are_degraded(mode, code):
    health = asyncio.run(manager(LocalServer(mode)).probe_local())
    assert health["state"] == "degraded" and health["code"] == code


def test_probe_result_is_cached_and_only_due_again_after_the_interval():
    server, clock = LocalServer(), FakeClock()
    providers = manager(server, clock)
    assert providers.local_probe_due()
    asyncio.run(providers.probe_local())
    assert not providers.local_probe_due()
    asyncio.run(providers.probe_local())  # fresh: answered from the cache
    assert len(server.requests) == 1

    clock.now += 61
    assert providers.local_probe_due()
    server.mode = "error"
    assert asyncio.run(providers.probe_local())["state"] == "degraded"
    assert len(server.requests) == 2


def test_concurrent_checks_share_one_probe():
    server = LocalServer()
    providers = manager(server)

    async def many() -> list[dict]:
        return list(await asyncio.gather(*(providers.probe_local() for _ in range(5))))

    results = asyncio.run(many())
    assert len(server.requests) == 1 and {r["state"] for r in results} == {"ok"}


def test_recovery_is_logged_and_real_chat_outcomes_count(caplog):
    clock = FakeClock()
    server = LocalServer("error")
    providers = manager(server, clock)
    asyncio.run(providers.probe_local())

    with caplog.at_level(logging.INFO, logger="his_ai.providers"):
        providers.record_local_outcome(True)
    assert local_entry(providers)["health"] == local_entry(providers)["health"] | {"state": "ok", "source": "chat"}
    assert any("recovered" in r.getMessage() for r in caplog.records)
    assert not providers.local_probe_due()  # a real answer just now is proof enough: no probe needed

    providers.record_local_outcome(False, "PROVIDER_TIMEOUT")
    assert local_entry(providers)["health"]["state"] == "degraded"


def test_no_probe_without_a_local_model_server_and_cloud_entries_carry_no_health():
    server = LocalServer()
    providers = manager(server, local_base_url=None)
    assert not providers.local_probe_due()
    assert asyncio.run(providers.probe_local())["state"] == "unknown" and server.requests == []
    assert all(p["health"] is None for p in providers.status()["providers"] if p["id"] != "local")


def test_changing_the_local_model_forgets_the_old_health():
    providers = manager(LocalServer("error"))
    asyncio.run(providers.probe_local())
    providers.save("local", model="qwen3-8b", api_key=None, clear_key=False)
    assert local_entry(providers)["health"]["state"] == "unknown"


def test_request_model_reports_local_generation_outcomes():
    outcomes: list[tuple[bool, str | None]] = []

    class Model:
        def __init__(self, fail: bool):
            self.fail = fail

        async def chat(self, messages, tools):
            if self.fail:
                raise httpx.ReadTimeout("slow")
            return "turn"

    queue = ModelQueue(1, 2, 5.0)

    def record(ok: bool, code: str | None = None) -> None:
        outcomes.append((ok, code))

    asyncio.run(RequestModel(Model(False), queue, None, on_outcome=record).chat([], []))
    with pytest.raises(httpx.ReadTimeout):
        asyncio.run(RequestModel(Model(True), queue, None, on_outcome=record).chat([], []))
    assert outcomes == [(True, None), (False, "PROVIDER_TIMEOUT")]


def app(server: LocalServer, **kwargs):
    return create_app(5257, 5173, None, "gemini-3.5-flash-lite", build_his_mock(), workspace_secret=SECRET,
                      local_model_url=LOCAL_URL, local_model_id="qwen3-4b-instruct", provider_env={},
                      provider_transport=server, **({"model_probe_timeout": 0.2} | kwargs))


def test_health_ready_never_waits_for_the_probe_and_then_reports_the_result():
    server = LocalServer("hang")
    with TestClient(app(server, model_probe_timeout=0.3)) as client:
        started = time.monotonic()
        first = client.get("/health/ready")
        assert time.monotonic() - started < 1  # the launcher's readiness check allows 1 s
        assert first.status_code == 200 and first.json()["privateModelHealth"]["state"] == "unknown"
        for _ in range(50):  # the background probe gives up after 0.3 s
            body = client.get("/health/ready").json()
            if body["privateModelHealth"]["state"] != "unknown":
                break
            time.sleep(0.05)
        assert body["privateModelHealth"] == body["privateModelHealth"] | {"state": "degraded", "code": "PROVIDER_TIMEOUT"}
        assert body["privateModelConfigured"] is True
        assert len(server.requests) == 1  # cached: repeated health checks did not stack probes


def test_admin_status_shows_degraded_local_model_and_ready_says_degraded_when_it_answers():
    server = LocalServer("error")
    with TestClient(app(server)) as client:
        client.post(PROVIDER_URL, headers=ADMIN, json=SCOPE | {"provider": "local", "activate": True})
        client.get(PROVIDER_URL, headers=ADMIN, params=SCOPE)  # starts the background probe
        for _ in range(50):
            local = next(p for p in client.get(PROVIDER_URL, headers=ADMIN, params=SCOPE).json()["providers"]
                         if p["id"] == "local")
            if local["health"]["state"] != "unknown":
                break
            time.sleep(0.05)
        assert local["health"]["state"] == "degraded" and local["health"]["code"] == "PROVIDER_UNAVAILABLE"
        assert client.get("/health/ready").json()["status"] == "degraded"


def test_probe_waits_its_turn_behind_user_requests():
    server = LocalServer()
    application = app(server)
    with TestClient(application) as client:
        application.state.model_queue.active = 1  # a user's question is being answered
        assert client.get("/health/ready").json()["privateModelHealth"]["state"] == "unknown"
        time.sleep(0.1)
        assert server.requests == []  # never competes with, or delays, a user's request
        application.state.model_queue.active = 0


def test_probe_resends_the_cached_agent_prompt_so_it_keeps_the_prompt_cache():
    """Live log 2026-12-10: the 12-token "Reply with OK." probe replaced the agent's ~5,000-token cached prompt on the
    model's single slot, so the next question re-read all of it (21 s for 2,170 tokens)."""
    server = LocalServer()
    providers = manager(server)
    messages = [{"role": "system", "content": "You are HIS AI."}, {"role": "user", "content": "."}]
    tools = [{"type": "function", "function": {"name": "final_answer", "parameters": {"type": "object"}}}]
    providers.set_probe_prompt(messages, tools)

    asyncio.run(providers.probe_local())

    sent = json.loads(server.requests[0].content)
    assert sent["messages"] == messages and sent["tools"] == tools and sent["max_tokens"] == 1
