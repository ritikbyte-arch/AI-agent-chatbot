"""Claude (Anthropic Messages API) behind the agent's OpenAI-style chat interface.

The agent builds OpenAI chat-completions messages and tool definitions. This adapter converts them to the Messages
API (system prompt, tool_use / tool_result content blocks), streams text deltas, and returns the same ``ChatTurn``.
Claude is an external provider: direct identifiers are masked in every non-system message before it is sent.
"""

from __future__ import annotations

import json
from typing import Any
from uuid import uuid4

import httpx

from .model import ChatTurn, TextSink, ToolCall
from .phi import redact_text

ANTHROPIC_BASE_URL = "https://api.anthropic.com/v1"
ANTHROPIC_VERSION = "2023-06-01"


def to_anthropic(messages: list[dict[str, Any]]) -> tuple[str, list[dict[str, Any]]]:
    """Split OpenAI-style messages into a system prompt and Messages API turns."""
    system: list[str] = []
    turns: list[dict[str, Any]] = []
    for message in messages:
        role = message.get("role")
        content = message.get("content")
        if role == "system":
            system.append(str(content or ""))
        elif role == "tool":
            block = {"type": "tool_result", "tool_use_id": str(message.get("tool_call_id")), "content": str(content or "")}
            last = turns[-1] if turns else None
            if last and last["role"] == "user" and isinstance(last["content"], list) and all(
                    b.get("type") == "tool_result" for b in last["content"]):
                last["content"].append(block)  # parallel tool results go back in one user turn
            else:
                turns.append({"role": "user", "content": [block]})
        elif role == "assistant":
            blocks: list[dict[str, Any]] = [{"type": "text", "text": content}] if isinstance(content, str) and content else []
            for call in message.get("tool_calls") or []:
                function = call.get("function") or {}
                try:
                    arguments = json.loads(function.get("arguments") or "{}")
                except (TypeError, ValueError):
                    arguments = {}
                blocks.append({"type": "tool_use", "id": str(call.get("id")), "name": str(function.get("name")),
                               "input": arguments if isinstance(arguments, dict) else {}})
            if blocks:
                turns.append({"role": "assistant", "content": blocks})
        else:
            text = str(content or "")
            last = turns[-1] if turns else None
            if last and last["role"] == "user" and isinstance(last["content"], str):
                last["content"] += "\n\n" + text
            else:
                turns.append({"role": "user", "content": text})
    if turns and turns[0]["role"] != "user":
        turns.insert(0, {"role": "user", "content": "(Earlier conversation follows.)"})
    return "\n\n".join(system), turns


def to_anthropic_tools(tools: list[dict[str, Any]]) -> list[dict[str, Any]]:
    converted = []
    for tool in tools:
        function = tool.get("function") or {}
        converted.append({"name": function.get("name"), "description": function.get("description", ""),
                          "input_schema": function.get("parameters") or {"type": "object", "properties": {}}})
    return converted


class AnthropicChatModel:
    """Claude through the Messages API, with native tool use and streamed text."""

    MAX_RESPONSE_BYTES = 262_144
    supports_streaming = True
    external = True

    def __init__(self, api_key: str, model: str, *, timeout: float = 60.0, max_tokens: int = 1200,
                 base_url: str = ANTHROPIC_BASE_URL, transport: httpx.AsyncBaseTransport | None = None):
        if not api_key or not model.strip() or len(model) > 128:
            raise ValueError("Claude needs an API key and a model name.")
        self.api_key = api_key
        self.model = model
        self.timeout = timeout
        self.max_tokens = max_tokens
        self.base_url = base_url.rstrip("/")
        self.transport = transport

    def _headers(self) -> dict[str, str]:
        return {"x-api-key": self.api_key, "anthropic-version": ANTHROPIC_VERSION, "Accept-Encoding": "identity"}

    def _request(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]], max_tokens: int,
                 stream: bool) -> dict[str, Any]:
        masked = [m if m.get("role") == "system" or not isinstance(m.get("content"), str)
                  else m | {"content": redact_text(m["content"])} for m in messages]
        system, turns = to_anthropic(masked)
        request: dict[str, Any] = {"model": self.model, "max_tokens": max_tokens, "messages": turns, "stream": stream}
        if system:
            request["system"] = system
        if tools:
            request["tools"] = to_anthropic_tools(tools)
        return request

    async def generate(self, text: str) -> str:
        turn = await self.chat([{"role": "user", "content": text}], [])
        if not turn.content:
            raise ValueError("The model returned an empty response.")
        return turn.content

    async def list_models(self) -> list[str]:
        async with httpx.AsyncClient(transport=self.transport, trust_env=False, follow_redirects=False,
                                     timeout=self.timeout) as client:
            response = await client.get(self.base_url + "/models", params={"limit": 100}, headers=self._headers())
            response.raise_for_status()
            data = response.json().get("data")
        return [str(item["id"]) for item in data if isinstance(item, dict) and item.get("id")] if isinstance(data, list) else []

    async def chat(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]],
                   on_text: TextSink | None = None) -> ChatTurn:
        request = self._request(messages, tools, self.max_tokens, on_text is not None)
        async with (
            httpx.AsyncClient(transport=self.transport, trust_env=False, follow_redirects=False,
                              timeout=self.timeout) as client,
            client.stream("POST", self.base_url + "/messages", json=request, headers=self._headers()) as response,
        ):
            response.raise_for_status()
            if on_text is not None and response.headers.get("Content-Type", "").startswith("text/event-stream"):
                return await self._read_stream(response, on_text)
            body = bytearray()
            async for chunk in response.aiter_raw(chunk_size=8192):
                if len(body) + len(chunk) > self.MAX_RESPONSE_BYTES:
                    raise ValueError("The model response exceeded its byte limit.")
                body.extend(chunk)
        try:
            blocks = json.loads(body)["content"]
        except (ValueError, KeyError, TypeError) as exc:
            raise ValueError("The model returned an invalid response.") from exc
        turn = _turn_from_blocks(blocks if isinstance(blocks, list) else [])
        if on_text is not None and turn.content:
            on_text(turn.content)
        return turn

    async def _read_stream(self, response: httpx.Response, on_text: TextSink) -> ChatTurn:
        blocks: dict[int, dict[str, Any]] = {}
        received = 0
        async for line in response.aiter_lines():
            received += len(line) + 1
            if received > self.MAX_RESPONSE_BYTES:
                raise ValueError("The model response exceeded its byte limit.")
            if not line.startswith("data:"):
                continue
            try:
                event = json.loads(line[5:].strip())
            except ValueError:
                continue
            kind = event.get("type") if isinstance(event, dict) else None
            if kind == "error":
                raise ValueError("The model stream reported an error.")
            index = event.get("index") if isinstance(event, dict) else None
            if kind == "content_block_start" and isinstance(index, int):
                start = event.get("content_block") or {}
                blocks[index] = {"type": start.get("type"), "id": start.get("id"), "name": start.get("name"),
                                 "text": "", "json": ""}
            elif kind == "content_block_delta" and index in blocks:
                delta = event.get("delta") or {}
                if delta.get("type") == "text_delta" and isinstance(delta.get("text"), str):
                    blocks[index]["text"] += delta["text"]
                    on_text(delta["text"])
                elif delta.get("type") == "input_json_delta" and isinstance(delta.get("partial_json"), str):
                    blocks[index]["json"] += delta["partial_json"]
            elif kind == "message_stop":
                break
        assembled: list[dict[str, Any]] = []
        for _, block in sorted(blocks.items()):
            if block["type"] == "text":
                assembled.append({"type": "text", "text": block["text"]})
            elif block["type"] == "tool_use":
                try:
                    arguments = json.loads(block["json"] or "{}")
                except ValueError:
                    arguments = None
                assembled.append({"type": "tool_use", "id": block["id"], "name": block["name"], "input": arguments})
        return _turn_from_blocks(assembled)


def _turn_from_blocks(blocks: list[Any]) -> ChatTurn:
    text: list[str] = []
    calls: list[ToolCall] = []
    for block in blocks:
        if not isinstance(block, dict):
            continue
        if block.get("type") == "text" and isinstance(block.get("text"), str):
            text.append(block["text"])
        elif block.get("type") == "tool_use" and isinstance(block.get("name"), str):
            arguments = block.get("input")
            call_id = str(block.get("id") or uuid4())
            if isinstance(arguments, dict):
                calls.append(ToolCall(id=call_id, name=block["name"], arguments=arguments))
            else:
                calls.append(ToolCall(id=call_id, name=block["name"], arguments=None,
                                      error="Tool arguments must be a JSON object."))
    return ChatTurn(content="".join(text).strip(), tool_calls=tuple(calls))
