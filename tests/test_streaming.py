"""P1 step 5: real token streaming from the model to the browser, and a fair request queue."""

from __future__ import annotations

import asyncio
import json
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from his_ai.model import ChatTurn, OpenAIChatModel, ToolCall
from his_ai.model_queue import ModelBusy, ModelQueue
from tests.test_agent_loop import PHARMACIST, app_with

# ---------------- Request queue ----------------


def test_queue_admits_up_to_capacity_then_waits_in_order():
    async def scenario() -> list[str]:
        queue = ModelQueue(capacity=1, max_waiting=2, wait_timeout=5)
        order: list[str] = []
        positions: list[int] = []
        first_in = asyncio.Event()
        release_first = asyncio.Event()

        async def first() -> None:
            async with queue.slot():
                order.append("first")
                first_in.set()
                await release_first.wait()

        async def later(name: str) -> None:
            async with queue.slot(on_wait=positions.append):
                order.append(name)

        t1 = asyncio.create_task(first())
        await first_in.wait()
        t2 = asyncio.create_task(later("second"))
        await asyncio.sleep(0)
        t3 = asyncio.create_task(later("third"))
        await asyncio.sleep(0)
        assert queue.waiting == 2
        release_first.set()
        await asyncio.gather(t1, t2, t3)
        assert positions == [1, 2]
        assert queue.waiting == 0 and queue.active == 0
        return order

    assert asyncio.run(scenario()) == ["first", "second", "third"]


def test_queue_rejects_when_full_or_after_waiting_too_long():
    async def scenario() -> None:
        queue = ModelQueue(capacity=1, max_waiting=1, wait_timeout=0.05)
        held = asyncio.Event()
        done = asyncio.Event()

        async def holder() -> None:
            async with queue.slot():
                held.set()
                await done.wait()

        task = asyncio.create_task(holder())
        await held.wait()
        waiter = asyncio.create_task(queue.slot().__aenter__())
        await asyncio.sleep(0)
        with pytest.raises(ModelBusy):  # queue already holds one waiter
            async with queue.slot():
                pass
        with pytest.raises(ModelBusy):  # the waiter times out
            await waiter
        assert queue.waiting == 0
        done.set()
        await task
        assert queue.active == 0

    asyncio.run(scenario())


def test_cancelled_waiter_leaves_the_queue_and_never_leaks_a_slot():
    async def scenario() -> None:
        queue = ModelQueue(capacity=1, max_waiting=4, wait_timeout=5)
        held = asyncio.Event()
        done = asyncio.Event()

        async def holder() -> None:
            async with queue.slot():
                held.set()
                await done.wait()

        async def waiter() -> None:
            async with queue.slot():
                pass

        task = asyncio.create_task(holder())
        await held.wait()
        w = asyncio.create_task(waiter())
        await asyncio.sleep(0)
        w.cancel()
        await asyncio.gather(w, return_exceptions=True)
        assert queue.waiting == 0
        done.set()
        await task
        assert queue.active == 0
        async with queue.slot():
            assert queue.active == 1

    asyncio.run(scenario())


# ---------------- Model token streaming ----------------


def _sse(*chunks: dict[str, Any]) -> bytes:
    return b"".join(f"data: {json.dumps(c)}\n\n".encode() for c in chunks) + b"data: [DONE]\n\n"


def _model(body: bytes, seen: list[dict[str, Any]] | None = None, content_type: str = "text/event-stream"):
    def handler(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(json.loads(request.content))
        return httpx.Response(200, headers={"Content-Type": content_type}, stream=httpx.ByteStream(body))

    return OpenAIChatModel("http://gpu.internal:8000/v1", "qwen3-32b", transport=httpx.MockTransport(handler))


def test_streamed_text_is_forwarded_as_it_arrives():
    seen: list[dict[str, Any]] = []
    model = _model(_sse(
        {"choices": [{"delta": {"role": "assistant", "content": "Two "}}]},
        {"choices": [{"delta": {"content": "batches "}}]},
        {"choices": [{"delta": {"content": "expire."}, "finish_reason": "stop"}]},
    ), seen)
    deltas: list[str] = []
    turn = asyncio.run(model.chat([{"role": "user", "content": "q"}], [], on_text=deltas.append))
    assert seen[0]["stream"] is True
    assert deltas == ["Two ", "batches ", "expire."]
    assert turn == ChatTurn(content="Two batches expire.", tool_calls=())


def test_streamed_tool_calls_are_assembled_from_fragments():
    model = _model(_sse(
        {"choices": [{"delta": {"tool_calls": [{"index": 0, "id": "c1", "type": "function",
                                                "function": {"name": "get_patient_balance", "arguments": ""}}]}}]},
        {"choices": [{"delta": {"tool_calls": [{"index": 0, "function": {"arguments": "{\"uhid\": "}}]}}]},
        {"choices": [{"delta": {"tool_calls": [{"index": 0, "function": {"arguments": "\"UH1\"}"},
                                                "extra_content": {"google": {"thought_signature": "sig"}}}]}}]},
        {"choices": [{"delta": {"tool_calls": [{"index": 1, "id": "c2",
                                                "function": {"name": "get_grn_drafts", "arguments": "{}"}}]}}]},
        {"choices": [{"delta": {}, "finish_reason": "tool_calls"}]},
    ))
    turn = asyncio.run(model.chat([{"role": "user", "content": "q"}], [{"type": "function"}], on_text=lambda _: None))
    assert turn.tool_calls == (
        ToolCall(id="c1", name="get_patient_balance", arguments={"uhid": "UH1"}),
        ToolCall(id="c2", name="get_grn_drafts", arguments={}),
    )
    assert turn.tool_calls[0].extra == {"google": {"thought_signature": "sig"}}


def test_streaming_falls_back_when_the_server_answers_with_plain_json():
    body = json.dumps({"choices": [{"message": {"role": "assistant", "content": "Done."}}]}).encode()
    deltas: list[str] = []
    turn = asyncio.run(_model(body, content_type="application/json").chat([], [], on_text=deltas.append))
    assert turn.content == "Done." and deltas == ["Done."]


def test_streamed_response_is_byte_limited():
    huge = _sse(*({"choices": [{"delta": {"content": "x" * 4000}}]} for _ in range(80)))
    with pytest.raises(ValueError, match="byte limit"):
        asyncio.run(_model(huge).chat([], [], on_text=lambda _: None))


# ---------------- End-to-end SSE ----------------


class StreamingFakeModel:
    """Scripted model that streams text through on_text like the real client."""

    supports_streaming = True

    def __init__(self, turns: list[tuple[str, list[tuple[str, dict[str, Any]]]]]):
        self.turns = list(turns)

    async def chat(self, messages, tools, on_text=None) -> ChatTurn:
        text, calls = self.turns.pop(0)
        for word in text.split(" "):
            if on_text and word:
                on_text(word + " ")
        return ChatTurn(content=text, tool_calls=tuple(
            ToolCall(id=f"c{i}", name=name, arguments=args) for i, (name, args) in enumerate(calls)))


def _events(client: TestClient, query: str) -> list[dict[str, Any]]:
    with client.stream("POST", "/internal/workspace/chat", headers=PHARMACIST,
                       json={"branchId": 1, "roleId": 5101, "query": query, "stream": True}) as res:
        assert res.status_code == 200
        assert res.headers["content-type"].startswith("text/event-stream")
        body = "".join(res.iter_text())
    return [json.loads(line[6:]) for line in body.splitlines() if line.startswith("data: ")]


def test_chat_streams_progress_tokens_and_final_payload():
    model = StreamingFakeModel([
        ("Let me check.", [("get_grn_drafts", {})]),
        ("There are no unsaved GRN drafts.", []),
    ])
    with TestClient(app_with(model)) as client:
        events = _events(client, "Do I have any unsaved GRN drafts?")
    kinds = [e["type"] for e in events]
    assert kinds[0] == "status"
    assert {"type": "tool", "name": "get_grn_drafts", "title": "Unsaved GRN Drafts"} in events
    # text streamed before a tool call is withdrawn so it never mixes with the answer
    assert kinds.index("reset") < kinds.index("tool")
    after_tool = kinds[kinds.index("tool"):]
    streamed = "".join(e["text"] for e in events[kinds.index("tool"):] if e["type"] == "delta")
    assert "delta" in after_tool and streamed.strip() == "There are no unsaved GRN drafts."
    assert kinds[-1] == "done"
    assert events[-1]["payload"]["answer"] == "There are no unsaved GRN drafts."
    assert events[-1]["payload"]["toolsUsed"] == ["get_grn_drafts"]


def test_stream_reports_a_busy_model_as_an_error_event():
    model = StreamingFakeModel([("unused", [])])
    with TestClient(app_with(model, model_queue_size=0)) as client:
        app = client.app
        queue: ModelQueue = app.state.model_queue  # type: ignore[attr-defined]
        queue.active = queue.capacity  # every slot is taken and nobody may wait
        events = _events(client, "Do I have any unsaved GRN drafts?")
        queue.active = 0
    assert events[-1] == {"type": "error", "code": "WORKSPACE_MODEL_BUSY"}


# ---------------- Tool calls written as text (small local models) ----------------

def test_text_tool_calls_are_recognised_in_common_formats():
    from his_ai.agent_loop import text_tool_calls

    names = {"final_answer", "get_dashboard_summary"}
    bare = text_tool_calls('final_answer\n{"answer": "0 admissions today.", "follow_ups": []}', names)
    assert [(c.name, c.arguments) for c in bare] == [("final_answer", {"answer": "0 admissions today.", "follow_ups": []})]
    hermes = text_tool_calls('<tool_call>\n{"name": "get_dashboard_summary", "arguments": {}}\n</tool_call>', names)
    assert [(c.name, c.arguments) for c in hermes] == [("get_dashboard_summary", {})]
    plain_json = text_tool_calls('```json\n{"name": "final_answer", "arguments": {"answer": "Hi"}}\n```', names)
    assert [c.name for c in plain_json] == ["final_answer"]
    assert text_tool_calls("There are 0 admissions today.", names) == []
    assert text_tool_calls('delete_everything {"x": 1}', names) == []  # unknown tools are ignored


def test_stream_gate_holds_back_text_that_is_a_tool_call():
    from his_ai.agent_loop import StreamGate

    shown: list[str] = []
    gate = StreamGate(shown.append, {"final_answer"})
    for piece in ["final", "_answer\n", '{"answer": "x"}']:
        gate.feed(piece)
    # The call itself (name, braces, keys) is never shown; only its answer text streams.
    assert shown == ["x"] and gate.suppressed

    shown.clear()
    gate = StreamGate(shown.append, {"final_answer"})
    for piece in ["There ", "are no ", "drafts."]:
        gate.feed(piece)
    gate.flush()
    assert "".join(shown) == "There are no drafts." and not gate.suppressed


def test_agent_runs_a_final_answer_the_model_wrote_as_text():
    model = StreamingFakeModel([
        ('final_answer\n{"answer": "There are 0 admissions today.", "follow_ups": ["Show discharges"]}', []),
    ])
    with TestClient(app_with(model)) as client:
        events = _events(client, "How many admissions today?")
    assert not [e for e in events if e["type"] == "delta" and "final_answer" in e["text"]]
    done = events[-1]["payload"]
    assert done["answer"] == "There are 0 admissions today."
    assert done["followUps"] == ["Show discharges"]


def test_model_busy_or_unavailable_is_retried_briefly(monkeypatch):
    """Cloud providers answer 503/429 under load; one short retry beats a canned fallback answer."""
    import asyncio

    from his_ai import model as model_module
    from his_ai.model import OpenAIChatModel

    delays: list[float] = []

    async def no_wait(seconds: float) -> None:
        delays.append(seconds)

    monkeypatch.setattr(model_module, "_sleep", no_wait)
    ok_body = json.dumps({"choices": [{"message": {"content": "Hello"}}]}).encode()
    answers = iter([(503, {}, b""), (429, {"Retry-After": "1"}, b""),
                    (200, {"Content-Type": "application/json"}, ok_body)])

    def busy_then_ok(request: httpx.Request) -> httpx.Response:
        status, headers, body = next(answers)
        return httpx.Response(status, headers=headers, stream=httpx.ByteStream(body))

    client = OpenAIChatModel("http://127.0.0.1:9/v1", "m", transport=httpx.MockTransport(busy_then_ok))
    turn = asyncio.run(client.chat([{"role": "user", "content": "hi"}], []))
    assert turn.content == "Hello" and len(delays) == 2

    always_busy = OpenAIChatModel("http://127.0.0.1:9/v1", "m",
                                  transport=httpx.MockTransport(lambda request: httpx.Response(503, stream=httpx.ByteStream(b""))))
    delays.clear()
    with pytest.raises(httpx.HTTPStatusError):
        asyncio.run(always_busy.chat([{"role": "user", "content": "hi"}], []))
    assert len(delays) == 2, "gives up after two retries"

    calls = 0

    def bad_request(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(400, stream=httpx.ByteStream(b""))

    with pytest.raises(httpx.HTTPStatusError):
        asyncio.run(OpenAIChatModel("http://127.0.0.1:9/v1", "m", transport=httpx.MockTransport(bad_request))
                    .chat([{"role": "user", "content": "hi"}], []))
    assert calls == 1, "a client error is not retried"


# ---------------- Streaming the answer out of a final_answer call ----------------
# Live check 2026-12-09: the local model ends almost every turn with final_answer, so its answer arrived only after
# 30-70 s of "Thinking…"; the answer text inside the call's arguments is now shown while it is written.

def test_answer_field_is_decoded_while_its_json_arrives():
    from his_ai.agent_loop import AnswerFieldStream

    shown: list[str] = []
    stream = AnswerFieldStream(shown.append)
    raw = ""
    # Raw JSON text, split mid-key and mid-escape the way a model streams it.
    for piece in [r'{"follow_ups": ["a"], "ans', 'wer": "Line 1\\', r'nTab\t \"q\" \u20', r'b9 50 \ud83d', r'\ude00',
                  r' end", "ui_actions": []}']:
        raw += piece
        stream.update(raw)
    assert "".join(shown) == 'Line 1\nTab\t "q" \u20b9 50 \U0001F600 end'
    assert stream.done and stream.sent


def test_stream_gate_streams_the_answer_of_a_final_answer_written_as_text():
    from his_ai.agent_loop import StreamGate

    shown: list[str] = []
    gate = StreamGate(shown.append, {"final_answer", "get_dashboard_summary"})
    for piece in ["final_answer\n", '{"answer": "There are ', '0 admissions', ' today.", "follow_ups": []}']:
        gate.feed(piece)
    gate.flush()
    assert "".join(shown) == "There are 0 admissions today." and gate.answer_sent

    shown.clear()
    other = StreamGate(shown.append, {"final_answer", "get_dashboard_summary"})
    for piece in ['<tool_call>\n{"name": "get_dashboard_summary", ', '"arguments": {"answer": "x"}}']:
        other.feed(piece)
    assert shown == []  # only a final_answer call is shown


def test_native_final_answer_arguments_are_streamed():
    from his_ai.agent_loop import StreamGate

    model = _model(_sse(
        {"choices": [{"delta": {"tool_calls": [{"index": 0, "id": "c1", "type": "function",
                                                "function": {"name": "final_answer", "arguments": ""}}]}}]},
        {"choices": [{"delta": {"tool_calls": [{"index": 0, "function": {"arguments": "{\"answer\": \"Two "}}]}}]},
        {"choices": [{"delta": {"tool_calls": [{"index": 0, "function": {"arguments": "batches expire.\"}"}}]}}]},
        {"choices": [{"delta": {}, "finish_reason": "tool_calls"}]},
    ))
    shown: list[str] = []
    gate = StreamGate(shown.append, {"final_answer"})
    turn = asyncio.run(model.chat([{"role": "user", "content": "q"}], [{"type": "function"}],
                                  on_text=gate.feed, on_tool_args=gate.tool_args))
    assert shown == ["Two ", "batches expire."]
    assert turn.tool_calls == (ToolCall(id="c1", name="final_answer", arguments={"answer": "Two batches expire."}),)


class FinalAnswerStreamingModel:
    supports_streaming = True

    async def chat(self, messages, tools, on_text=None, on_tool_args=None) -> ChatTurn:
        raw = ""
        for piece in ['{"answer": "No unsaved ', 'GRN drafts.", "follow_ups": []}']:
            raw += piece
            if on_tool_args:
                on_tool_args("final_answer", raw)
        return ChatTurn(content="", tool_calls=(ToolCall(id="c1", name="final_answer", arguments=json.loads(raw)),))


def test_chat_shows_a_final_answer_while_it_is_written_and_keeps_it():
    with TestClient(app_with(FinalAnswerStreamingModel())) as client:
        events = _events(client, "How do I save a GRN?")
    kinds = [e["type"] for e in events]
    streamed = "".join(e["text"] for e in events if e["type"] == "delta")
    assert streamed == "No unsaved GRN drafts."
    assert "reset" not in kinds  # the streamed answer is the answer: nothing to withdraw
    assert kinds[-1] == "done"
