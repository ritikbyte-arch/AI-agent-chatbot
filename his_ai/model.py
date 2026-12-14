import asyncio
import inspect
import json
import logging
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol
from urllib.parse import urlsplit
from uuid import uuid4

import httpx

from .phi import redact_text

log = logging.getLogger(__name__)

# Busy or briefly unavailable model servers (cloud 429/503 under load). Retried only before any reply text arrives.
RETRY_STATUSES = frozenset({429, 500, 502, 503, 504})
RETRY_DELAYS_S = (1.0, 2.0)
MAX_RETRY_AFTER_S = 5.0
_sleep = asyncio.sleep  # replaced in tests

# Google's OpenAI-compatible endpoint for Gemini (external provider; opt-in only).
GEMINI_OPENAI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai"


class ModelGateway(Protocol):
    async def generate(self, text: str) -> str: ...


class SyntheticModel:
    async def generate(self, text: str) -> str:
        return "Synthetic response from the Phase 1 connection test."


class LoopbackModel:
    MAX_RESPONSE_BYTES = 65_536

    def __init__(self, port: int, model: str, *, schema: dict | None = None, max_tokens: int = 128):
        if type(port) is not int or not 1 <= port <= 65535:
            raise ValueError("Expected a valid loopback model port.")
        self.url = f"http://127.0.0.1:{port}/v1/chat/completions"
        self.model = model
        self.schema = schema
        self.max_tokens = max_tokens

    async def generate(self, text: str) -> str:
        request: dict = {
            "model": self.model,
            "messages": [{"role": "user", "content": text}],
            "max_tokens": self.max_tokens,
            "stream": False,
        }
        if self.schema is not None:
            request.update(response_format={"type": "json_object", "schema": self.schema},
                           max_tokens=max(240, self.max_tokens), temperature=0.1, chat_template_kwargs={"enable_thinking": False})
        async with (
            httpx.AsyncClient(trust_env=False, follow_redirects=False, timeout=40 if self.schema else 5) as client,
            client.stream("POST", self.url, json=request, headers={"Accept-Encoding": "identity"}) as response,
        ):
            response.raise_for_status()
            if response.headers.get("Content-Encoding", "identity").lower() != "identity":
                raise ValueError("The loopback model response must be uncompressed.")
            body = bytearray()
            async for chunk in response.aiter_raw(chunk_size=8192):
                if len(body) + len(chunk) > self.MAX_RESPONSE_BYTES:
                    raise ValueError("The loopback model response exceeded its byte limit.")
                body.extend(chunk)

        choice = json.loads(body)["choices"][0]
        if self.schema is not None and choice.get("finish_reason") != "stop":
            raise ValueError("The local model response is incomplete.")
        message = choice["message"]["content"]
        if not isinstance(message, str) or not message.strip() or len(message) > 8192:
            raise ValueError("Model output failed validation.")
        return message


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any] | None
    error: str | None = None
    # Provider metadata that must be echoed back unchanged (e.g. Gemini thought signatures).
    extra: dict[str, Any] | None = field(default=None, compare=False)


@dataclass(frozen=True)
class ChatTurn:
    content: str
    tool_calls: tuple[ToolCall, ...] = ()


class ChatModel(Protocol):
    """A private chat model with native function calling (OpenAI chat-completions semantics)."""

    async def chat(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]],
                   on_text: Callable[[str], None] | None = None) -> ChatTurn: ...


TextSink = Callable[[str], None]
# Progress of a streamed native tool call: its name and its whole argument text received so far.
ToolArgsSink = Callable[[str, str], None]


class ToolArgsStreamingModel(Protocol):
    """A chat model that also reports how streamed tool-call arguments grow (to show final_answer text early)."""

    async def chat(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]],
                   on_text: TextSink | None = None, on_tool_args: ToolArgsSink | None = None) -> ChatTurn: ...


def streams_tool_args(model: object) -> bool:
    chat = getattr(model, "chat", None)
    return chat is not None and "on_tool_args" in inspect.signature(chat).parameters


class OpenAIChatModel:
    """Client for an OpenAI-compatible chat server with native tool calling.

    Normally a private server (vLLM, llama.cpp server, Ollama) on the hospital network. With ``external=True``
    (for example Gemini's OpenAI-compatible endpoint) direct identifiers are masked in every non-system message
    before it leaves the network. The base URL comes from deployment configuration only.
    """

    MAX_RESPONSE_BYTES = 262_144
    supports_streaming = True

    def __init__(self, base_url: str, model: str, *, api_key: str | None = None, timeout: float = 60.0,
                 max_tokens: int = 1200, temperature: float = 0.2, disable_thinking: bool = True,
                 external: bool = False, transport: httpx.AsyncBaseTransport | None = None,
                 token_param: str = "max_tokens", send_temperature: bool = True,
                 reasoning_effort: Literal["low", "medium", "high"] | None = None):
        parsed = urlsplit(base_url)
        if (parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username or parsed.password
                or parsed.query or parsed.fragment):
            raise ValueError("AI_MODEL_BASE_URL must be an http(s) URL without credentials, query or fragment.")
        if not model.strip() or len(model) > 128:
            raise ValueError("AI_MODEL_ID requires a nonempty model name.")
        if not 0 < timeout <= 300 or not 64 <= max_tokens <= 8192:
            raise ValueError("Invalid model timeout or token limit.")
        self.url = base_url.rstrip("/") + "/chat/completions"
        self.model = model
        self.api_key = api_key
        self.timeout = timeout
        self.max_tokens = max_tokens
        self.temperature = temperature
        self.disable_thinking = disable_thinking
        self.external = external
        self.transport = transport
        # OpenAI's current models take max_completion_tokens and only their default temperature.
        if token_param not in ("max_tokens", "max_completion_tokens"):
            raise ValueError("Unsupported token limit parameter.")
        self.token_param = token_param
        # gpt-oss on Groq: "low" keeps the hidden reasoning short enough for the answer to fit the token limit.
        self.reasoning_effort = reasoning_effort
        self.send_temperature = send_temperature

    def _limits(self, max_tokens: int, temperature: float) -> dict[str, Any]:
        return ({self.token_param: max_tokens} | ({"temperature": temperature} if self.send_temperature else {})
                | ({"reasoning_effort": self.reasoning_effort} if self.reasoning_effort else {}))

    async def generate(self, text: str) -> str:
        """Plain completion, used by guided workflows for field extraction."""
        turn = await self.chat([{"role": "user", "content": text}], [])
        if not turn.content:
            raise ValueError("The model returned an empty response.")
        return turn.content

    async def extract_json(self, messages: list[dict[str, Any]], schema: dict[str, Any], *,
                           max_tokens: int = 160) -> str:
        """One reply constrained to ``schema`` (llama.cpp turns it into a grammar; cloud APIs into JSON mode).

        Used to read a request into structured intent. Deterministic (temperature 0) and short; the caller still
        validates the result, because a JSON mode is a request to the server, not a guarantee.
        """
        if self.external:
            messages = [m if m.get("role") == "system" or not isinstance(m.get("content"), str)
                        else m | {"content": redact_text(m["content"])} for m in messages]
        if not self.disable_thinking:
            # Cloud reasoning models (Groq gpt-oss, Gemini, OpenAI) think before the JSON and that counts against the
            # limit: Groq answered 400 "max completion tokens reached" with 160 (live, 2026-12-12).
            max_tokens = max(max_tokens, self.max_tokens)
        request: dict[str, Any] = {
            "model": self.model, "messages": messages, "stream": False,
            "response_format": {"type": "json_schema", "json_schema": {"name": "intent", "schema": schema}},
        } | self._limits(max_tokens, 0)
        if self.disable_thinking:
            request["chat_template_kwargs"] = {"enable_thinking": False}
        headers = {"Accept-Encoding": "identity"} | ({"Authorization": f"Bearer {self.api_key}"} if self.api_key else {})
        async with httpx.AsyncClient(transport=self.transport, trust_env=False, follow_redirects=False,
                                     timeout=self.timeout) as client:
            response = await client.post(self.url, json=request, headers=headers)
            response.raise_for_status()
            self._check_size(len(response.content))
        try:
            content = response.json()["choices"][0]["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise ValueError("The model returned an invalid JSON reply.") from exc
        if not isinstance(content, str) or not content.strip():
            raise ValueError("The model returned an empty JSON reply.")
        return content

    async def warm(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> None:
        """Have the server read a prompt prefix into its cache (one generated token, discarded).

        llama.cpp and vLLM reuse the longest cached prefix, so the user's next question only processes its own text.
        """
        request: dict[str, Any] = {"model": self.model, "messages": messages, "stream": False} | self._limits(1, 0)
        if tools:
            request.update(tools=tools, tool_choice="auto")
        if self.disable_thinking:
            request["chat_template_kwargs"] = {"enable_thinking": False}
        headers = {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}
        async with httpx.AsyncClient(transport=self.transport, trust_env=False, follow_redirects=False,
                                     timeout=self.timeout) as client:
            response = await client.post(self.url, json=request, headers=headers)
            response.raise_for_status()

    async def chat(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]],
                   on_text: TextSink | None = None, on_tool_args: ToolArgsSink | None = None) -> ChatTurn:
        """One chat turn. With ``on_text`` the reply is streamed and each text fragment is passed on as it arrives;
        ``on_tool_args`` (streaming only) is told how each tool call's arguments grow."""
        if self.external:
            messages = [m if m.get("role") == "system" or not isinstance(m.get("content"), str)
                        else m | {"content": redact_text(m["content"])} for m in messages]
        request: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "stream": on_text is not None,
        } | self._limits(self.max_tokens, self.temperature)
        if tools:
            request.update(tools=tools, tool_choice="auto")
        if self.disable_thinking:
            request["chat_template_kwargs"] = {"enable_thinking": False}
        headers = {"Accept-Encoding": "identity"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        try:
            turn = await self._chat_once(request, headers, on_text, on_tool_args)
            if turn.content or turn.tool_calls or not request["stream"]:
                return turn
            # The stream ended with only hidden reasoning (Groq gpt-oss, live 2026-12-12): ask once more, unstreamed,
            # and with tools the model must call one; final_answer is among them, so it can still just answer.
            log.warning("Model stream ended without an answer; asking once more without streaming")
            retry = request | {"stream": False} | ({"tool_choice": "required"} if request.get("tools") else {})
            return await self._chat_once(retry, headers, on_text, on_tool_args)
        except httpx.HTTPStatusError as exc:
            text = _answer_in_failed_tool_call(exc.response, request.get("tools") or [])
            if text is None:
                raise
            if on_text is not None:
                on_text(text)
            return ChatTurn(content=text, tool_calls=())

    async def _chat_once(self, request: dict[str, Any], headers: dict[str, str], on_text: TextSink | None,
                         on_tool_args: ToolArgsSink | None) -> ChatTurn:
        async with (
            httpx.AsyncClient(transport=self.transport, trust_env=False, follow_redirects=False,
                              timeout=self.timeout) as client,
            _open_with_retry(client, self.url, request, headers) as response,
        ):
            if response.headers.get("Content-Encoding", "identity").lower() != "identity":
                raise ValueError("The model response must be uncompressed.")
            if on_text is not None and response.headers.get("Content-Type", "").startswith("text/event-stream"):
                return await self._read_stream(response, on_text, on_tool_args, request.get("tools") or [])
            body = bytearray()
            async for chunk in response.aiter_raw(chunk_size=8192):
                self._check_size(len(body) + len(chunk))
                body.extend(chunk)
        try:
            message = json.loads(body)["choices"][0]["message"]
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise ValueError("The model returned an invalid chat response.") from exc
        content = message.get("content") if isinstance(message, dict) else None
        content = content if isinstance(content, str) else ""  # non-text parts are ignored
        if on_text is not None and content.strip():
            on_text(content.strip())  # the server ignored "stream": deliver the whole reply at once
        return ChatTurn(content=content.strip(), tool_calls=tuple(_tool_call(raw) for raw in message.get("tool_calls") or []))

    def _check_size(self, size: int) -> None:
        if size > self.MAX_RESPONSE_BYTES:
            raise ValueError("The model response exceeded its byte limit.")

    async def _read_stream(self, response: httpx.Response, on_text: TextSink,
                           on_tool_args: ToolArgsSink | None = None,
                           tools: list[dict[str, Any]] | None = None) -> ChatTurn:
        """Assemble an OpenAI streaming reply: text deltas and tool-call fragments keyed by index."""
        content: list[str] = []
        calls: dict[int, dict[str, Any]] = {}
        received = 0
        async for line in response.aiter_lines():
            received += len(line) + 1
            self._check_size(received)
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                break
            try:
                event = json.loads(data)
            except ValueError:
                continue  # keep-alive
            if isinstance(event, dict) and isinstance(event.get("error"), dict):
                # Groq streams tool_use_failed as an event inside a 200 response (live 2026-12-12).
                text = _answer_from_error(event["error"], tools or [])
                if text is None or content or calls:
                    raise ValueError("The model stream reported an error.")
                on_text(text)
                return ChatTurn(content=text, tool_calls=())
            try:
                choice = event["choices"][0]
            except (KeyError, IndexError, TypeError):
                continue  # vendor metadata chunk
            delta = choice.get("delta") if isinstance(choice, dict) else None
            if not isinstance(delta, dict):
                continue
            text = delta.get("content")
            if isinstance(text, str) and text:
                content.append(text)
                on_text(text)
            for fragment in delta.get("tool_calls") or []:
                if isinstance(fragment, dict):
                    call = _merge_tool_fragment(calls, fragment)
                    if on_tool_args is not None:
                        on_tool_args(call["name"], call["arguments"])
        raw_calls = [{"id": c["id"], "function": {"name": c["name"], "arguments": c["arguments"]},
                      "extra_content": c["extra"]} for _, c in sorted(calls.items())]
        return ChatTurn(content="".join(content).strip(), tool_calls=tuple(_tool_call(raw) for raw in raw_calls))


class _open_with_retry:  # lower-case: reads like a function in `async with`
    """POST and open the response stream, retrying busy statuses a couple of times before anything was read."""

    def __init__(self, client: httpx.AsyncClient, url: str, request: dict[str, Any], headers: dict[str, str]):
        self._args = (client, url, request, headers)
        self._cm: Any = None

    async def __aenter__(self) -> httpx.Response:
        client, url, request, headers = self._args
        for attempt in range(len(RETRY_DELAYS_S) + 1):
            self._cm = client.stream("POST", url, json=request, headers=headers)
            response = await self._cm.__aenter__()
            if (response.status_code not in RETRY_STATUSES or attempt == len(RETRY_DELAYS_S)
                    or _retry_after(response) > MAX_RETRY_AFTER_S):
                break  # a provider limit that lasts minutes (Groq tokens per day): retrying only delays the reply
            await self._cm.__aexit__(None, None, None)
            await _sleep(_retry_delay(response, RETRY_DELAYS_S[attempt]))
        try:
            response.raise_for_status()
        except httpx.HTTPStatusError:
            if response.status_code == 400:
                await response.aread()  # small JSON error; kept for _answer_in_failed_tool_call
            await self._cm.__aexit__(None, None, None)
            raise
        return response

    async def __aexit__(self, *exc: object) -> None:
        await self._cm.__aexit__(*exc)


_FAILED_CALL = re.compile(r'^\s*\{\s*"name"\s*:\s*"(?P<name>[\w.-]+)"\s*,\s*"arguments"\s*:\s*(?P<args>.*?)\s*\}?\s*$', re.DOTALL)
MAX_RECOVERED_CHARS = 8000


def _answer_in_failed_tool_call(response: httpx.Response, tools: list[dict[str, Any]]) -> str | None:
    """The plain-text answer Groq's gpt-oss wrapped in a made-up tool call, else None.

    Groq answers 400 ``tool_use_failed`` with the model's text in ``failed_generation`` (live 2026-12-12: every agent
    answer came as ``{"name": "answer", "arguments": <prose>}``). Recovered only when the name is not one of the
    offered tools (or is the final answer) and the arguments are prose, not JSON: a broken call to a real tool fails.
    """
    if response.status_code != 400:
        return None
    try:
        error = response.json().get("error") or {}
    except (ValueError, AttributeError, httpx.ResponseNotRead):
        return None
    return _answer_from_error(error, tools) if isinstance(error, dict) else None


def _answer_from_error(error: dict[str, Any], tools: list[dict[str, Any]]) -> str | None:
    """See :func:`_answer_in_failed_tool_call`; ``error`` is the provider's ``error`` object."""
    generation = error.get("failed_generation") if error.get("code") == "tool_use_failed" else None
    match = _FAILED_CALL.match(generation) if isinstance(generation, str) else None
    if not match:
        return None
    offered = {str((t.get("function") or {}).get("name")) for t in tools if isinstance(t, dict)}
    if match.group("name") in offered - {"final_answer"}:
        return None
    text = match.group("args").strip()
    if not text or text.startswith(("{", "[")):
        return None
    return text[:MAX_RECOVERED_CHARS]


def _retry_after(response: httpx.Response) -> float:
    try:
        return float(response.headers.get("Retry-After", 0))
    except ValueError:
        return 0.0


def is_usage_limit(exc: BaseException) -> bool:
    """True for a provider's usage limit that lasts longer than a short retry (HTTP 429 with a long Retry-After),
    e.g. Groq's daily token allowance (live 2026-12-12: "try again in 19m45s")."""
    return (isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code == 429
            and _retry_after(exc.response) > MAX_RETRY_AFTER_S)


def _retry_delay(response: httpx.Response, default: float) -> float:
    try:
        return min(MAX_RETRY_AFTER_S, max(default, float(response.headers.get("Retry-After", default))))
    except ValueError:
        return default


def _merge_tool_fragment(calls: dict[int, dict[str, Any]], fragment: dict[str, Any]) -> dict[str, Any]:
    index = fragment.get("index", len(calls))
    index = index if isinstance(index, int) else len(calls)
    call = calls.setdefault(index, {"id": None, "name": "", "arguments": "", "extra": None})
    if fragment.get("id"):
        call["id"] = str(fragment["id"])
    raw_function = fragment.get("function")
    function: dict[str, Any] = raw_function if isinstance(raw_function, dict) else {}
    if isinstance(function.get("name"), str):
        call["name"] += function["name"]
    arguments = function.get("arguments")
    if isinstance(arguments, str):
        call["arguments"] += arguments
    elif isinstance(arguments, dict):
        call["arguments"] = json.dumps(arguments)
    if isinstance(fragment.get("extra_content"), dict):
        call["extra"] = (call["extra"] or {}) | fragment["extra_content"]
    return call


def _tool_call(raw: Any) -> ToolCall:
    function = raw.get("function") if isinstance(raw, dict) else None
    if not isinstance(function, dict) or not isinstance(function.get("name"), str):
        return ToolCall(id=str(uuid4()), name="", arguments=None, error="Malformed tool call.")
    call_id = str(raw.get("id") or uuid4())
    extra = raw.get("extra_content") if isinstance(raw.get("extra_content"), dict) else None
    arguments = function.get("arguments")
    if isinstance(arguments, dict):
        return ToolCall(id=call_id, name=function["name"], arguments=arguments, extra=extra)
    try:
        parsed = json.loads(arguments or "{}")
    except (TypeError, ValueError):
        return ToolCall(id=call_id, name=function["name"], arguments=None, error="Tool arguments are not valid JSON.",
                        extra=extra)
    if not isinstance(parsed, dict):
        return ToolCall(id=call_id, name=function["name"], arguments=None,
                        error="Tool arguments must be a JSON object.", extra=extra)
    return ToolCall(id=call_id, name=function["name"], arguments=parsed, extra=extra)
