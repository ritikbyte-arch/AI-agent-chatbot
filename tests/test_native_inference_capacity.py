import asyncio
import json

import httpx
from test_enterprise_agent import build_his_mock

from his_ai.model import ChatTurn, ToolCall
from his_ai.native_workspace import create_app


def test_chat_model_rejects_overload_and_disconnect_releases_capacity():
    async def run():
        started = asyncio.Event()
        release = asyncio.Event()
        cancelled = asyncio.Event()
        calls = 0
        provider_down = False

        class Model:
            async def chat(self, _messages, _tools):
                nonlocal calls
                calls += 1
                if provider_down:
                    raise httpx.ConnectError("fixture provider is offline")
                if calls == 1:
                    started.set()
                    try:
                        await release.wait()
                    except asyncio.CancelledError:
                        cancelled.set()
                        raise
                return ChatTurn(content="", tool_calls=(ToolCall(id="c1", name="final_answer", arguments={
                    "answer": "Select the doctor and an appointment slot."}),))

        # No waiting room: a full model rejects at once (the queue itself is covered in test_streaming.py).
        app = create_app(5257, 5176, None, "gemini-3.5-flash-lite", build_his_mock(), agent_model=Model(),
                         model_queue_size=0)
        path = "/internal/workspace/chat"
        question = {"branchId": 1, "roleId": 5101, "query": "How do I register a patient?"}
        inbox = asyncio.Queue()
        inbox.put_nowait({"type": "http.request", "body": json.dumps(question).encode(), "more_body": False})

        async def discard_response(_message):
            pass

        interrupted = asyncio.create_task(app({
            "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "POST", "scheme": "http",
            "path": path, "raw_path": path.encode(), "query_string": b"", "root_path": "", "client": ("127.0.0.1", 1234),
            "headers": [(b"authorization", b"Bearer valid-admin"), (b"content-type", b"application/json")],
            "server": ("127.0.0.1", 8000),
        }, inbox.get, discard_response))
        try:
            await asyncio.wait_for(started.wait(), timeout=2)
            headers = {"Authorization": "Bearer valid-admin"}
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1") as client:
                busy = await asyncio.wait_for(client.post(path, json=question, headers=headers), timeout=2)
                assert busy.status_code == 503 and busy.json() == {"code": "WORKSPACE_MODEL_BUSY"}
                assert busy.headers["Retry-After"] == "2" and calls == 1
                inbox.put_nowait({"type": "http.disconnect"})
                await asyncio.wait_for(cancelled.wait(), timeout=2)
                await asyncio.wait_for(interrupted, timeout=2)
                release.set()
                provider_down = True
                fallback = await client.post(path, json=question, headers=headers)
                # The model failing never leaks provider errors; the agent answers deterministically instead.
                assert fallback.status_code == 200 and "offline" not in fallback.text and calls == 2
                provider_down = False
                recovered = await client.post(path, json=question, headers=headers)
                assert recovered.status_code == 200
                assert recovered.json()["answer"] == "Select the doctor and an appointment slot." and calls == 3
        finally:
            interrupted.cancel()
            await asyncio.gather(interrupted, return_exceptions=True)

    asyncio.run(run())
