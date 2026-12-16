"""The HIS AI service: one chat agent (LangGraph + MCP tools), approvals, conversations and admin API."""

import asyncio
import json
import logging
import os
import re
import secrets
import time
from collections.abc import AsyncIterator, Callable, Coroutine, Mapping
from pathlib import Path
from typing import Annotated, Any, Literal, TypeVar, cast
from uuid import UUID

import httpx
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator
from starlette.responses import JSONResponse, Response, StreamingResponse
from starlette.types import Receive

from . import training
from .access_cache import AccessCache
from .agent_loop import system_prompt, tool_definitions
from .conversation_guard import clean_question
from .enterprise_agent import (
    EnterpriseRuntime,
    build_proactive_brief,
    run_enterprise_agent,
)
from .his_adapter import HisAuthError, HisPlatformAdapter, ResolvedScope
from .intent import INTENT_TIMEOUT_S
from .knowledge.catalog import CatalogError, ChatLanguage, Language, ScreenRoute
from .knowledge.hybrid_rag import PlatformHybridRAG
from .knowledge.native_guides import GuidePointer
from .knowledge.semantic import from_environment as semantic_index_from_environment
from .knowledge.workflow_catalog import WorkflowCatalog
from .mcp_tools import EnterpriseMcpRegistry
from .memory import screen_steps
from .model import (
    GEMINI_OPENAI_BASE_URL,
    ChatTurn,
    ModelGateway,
    OpenAIChatModel,
    ToolArgsStreamingModel,
    streams_tool_args,
)
from .model_queue import ModelBusy, ModelQueue
from .proactive_checks import ProactiveChecks
from .operation_log import timed, operation, select_provider
from .providers import (
    DEFAULT_PROBE_INTERVAL,
    DEFAULT_PROBE_TIMEOUT,
    ProviderError,
    ProviderManager,
    generation_failure,
)
from .speech import (
    MAX_AUDIO_BYTES,
    SpeechBusy,
    SpeechToText,
    hindi_from_environment,
    wav_duration,
)
from .speech import from_environment as speech_from_environment
from .translation import (
    UNAVAILABLE_NOTE,
    TranslationUnavailable,
    Translator,
    form_reply,
    normalize_digits,
    terms_from,
)
from .translation import from_environment as translation_from_environment
from .vendor_evaluation import evaluate_vendor
from .workspace_store import WorkspaceStore, scope_partition_key

PositiveId = Annotated[int, Field(strict=True, gt=0, le=2_147_483_647)]
PositiveQueryId = Annotated[int, Field(gt=0, le=2_147_483_647)]


class WorkspaceScope(BaseModel):
    model_config = ConfigDict(extra="forbid")
    branchId: PositiveId
    roleId: PositiveId


class UiFieldContext(BaseModel):
    model_config = ConfigDict(extra="forbid")
    label: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
    required: bool = False
    fieldType: Annotated[str, StringConstraints(strip_whitespace=True, max_length=32)] = "input"
    hint: Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)] = ""
    options: list[Annotated[str, StringConstraints(strip_whitespace=True, max_length=80)]] = Field(default_factory=list, max_length=20)
    # Whether the control already holds a value. Only the flag is sent, never the value itself.
    filled: bool = False


class UiScreenContext(BaseModel):
    model_config = ConfigDict(extra="forbid")
    screenTitle: Annotated[str, StringConstraints(strip_whitespace=True, max_length=140)] = ""
    activeTabs: list[Annotated[str, StringConstraints(strip_whitespace=True, max_length=80)]] = Field(default_factory=list, max_length=20)
    visibleFields: list[UiFieldContext] = Field(default_factory=list, max_length=60)
    visibleButtons: list[Annotated[str, StringConstraints(strip_whitespace=True, max_length=60)]] = Field(default_factory=list, max_length=30)
    focusedField: Annotated[str, StringConstraints(strip_whitespace=True, max_length=140)] = ""
    openModalTitle: Annotated[str, StringConstraints(strip_whitespace=True, max_length=140)] = ""
    validationErrors: list[Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]] = Field(default_factory=list, max_length=15)
    recentActions: list[Annotated[str, StringConstraints(strip_whitespace=True, max_length=160)]] = Field(default_factory=list, max_length=15)


class TelemetryRequest(WorkspaceScope):
    route: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
    eventType: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=48)]
    detail: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=240)]


class ScreenSaveAuditRequest(WorkspaceScope):
    """The user's click on the chat's "Press Save" button and what HIS answered (doc 29 §6.1: audit gap).

    Labels and outcomes only: no field values, no HIS message text (it can name a patient).
    """

    route: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80,
                                            pattern=r"^[a-z0-9][a-z0-9-]*$")]
    label: Literal["Save", "Update", "Create", "Save changes", "Save draft"]
    outcome: Literal["pressed", "refused_moved", "refused_missing", "his_success", "his_error"]


class FeedbackRequest(WorkspaceScope):
    route: Annotated[str, StringConstraints(strip_whitespace=True, max_length=80)] = "dashboard"
    intent: Annotated[str, StringConstraints(strip_whitespace=True, max_length=48)] = "knowledge"
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
    rating: Literal["up", "down"]
    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=400)] = ""


class EnterpriseChatRequest(WorkspaceScope):
    conversationId: str | None = None
    contextRoute: ScreenRoute | None = None
    uiContext: UiScreenContext | None = None
    previousGuide: GuidePointer | None = None
    language: ChatLanguage = "en"
    stream: bool = False
    query: Annotated[str, StringConstraints(strict=True, strip_whitespace=True, min_length=1, max_length=2000)]


class ApprovalConfirmRequest(WorkspaceScope):
    approvalId: UUID
    nonce: Annotated[str, StringConstraints(strict=True, min_length=8, max_length=128)]
    confirmation: Literal[True]

    @field_validator("confirmation", mode="before")
    @classmethod
    def require_explicit_confirmation(cls, value: object) -> Literal[True]:
        if value is not True:
            raise ValueError("Approval requires a boolean confirmation.")
        return True


class CalculateRequest(WorkspaceScope):
    formulaType: Literal["grn_line", "billing_line", "age_from_dob", "dob_from_age", "lab_formula"]
    params: dict[str, Any]


class ToolToggleRequest(WorkspaceScope):
    enabled: bool


ProviderId = Literal["local", "gemini", "openai", "anthropic", "groq"]
ApiKey = Annotated[str, StringConstraints(strict=True, strip_whitespace=True, min_length=16, max_length=512)]
ModelName = Annotated[str, StringConstraints(strict=True, strip_whitespace=True, max_length=128)]


class VendorEvaluationRequest(WorkspaceScope):
    provider: Literal["gemini", "groq", "anthropic"]


class ProviderTestRequest(WorkspaceScope):
    provider: ProviderId
    apiKey: ApiKey | None = None
    model: ModelName | None = None


class ProviderSaveRequest(WorkspaceScope):
    provider: ProviderId
    apiKey: ApiKey | None = None
    model: ModelName | None = None
    clearKey: bool = False
    activate: bool = False


T = TypeVar("T")


class ClientDisconnected(Exception):
    pass


EventSink = Callable[[dict[str, Any]], None]
OutcomeSink = Callable[[bool, str | None], None]


class RequestModel:
    """Binds a model to one HTTP request: fair queued capacity, live events and cancellation on disconnect.

    With ``receive`` the request's disconnect message cancels the model call. Streaming responses pass ``None``:
    Starlette cancels the whole stream when the client goes away.
    """

    def __init__(self, model: Any, queue: ModelQueue, receive: Receive | None, events: EventSink | None = None,
                 on_outcome: OutcomeSink | None = None):
        self.model = model
        self.queue = queue
        self.receive = receive
        self.events = events
        # Told whether each model call generated or failed in a way that shows the model server is unwell.
        self.on_outcome = on_outcome
        self.external = getattr(model, "external", False)
        # Whether the model can return schema-constrained JSON (Phase 1 understanding, his_ai/intent.py).
        self.supports_json = hasattr(model, "extract_json")

    async def wait_for_disconnect(self) -> None:
        assert self.receive is not None
        while (await self.receive())["type"] != "http.disconnect":
            pass

    async def generate(self, text: str) -> str:
        return await self._bounded(self.model.generate(text))

    async def extract_json(self, messages: list[dict[str, Any]], schema: dict[str, Any], *,
                           max_tokens: int = 160) -> str:
        if not self.supports_json:
            raise ValueError("This model cannot return schema-constrained JSON.")
        # The generation limit starts once this request has the model; time waiting in the queue is not counted.
        return await self._bounded(asyncio.wait_for(self.model.extract_json(messages, schema, max_tokens=max_tokens),
                                                    INTENT_TIMEOUT_S))

    async def chat(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]],
                   on_text: Callable[[str], None] | None = None,
                   on_tool_args: Callable[[str, str], None] | None = None) -> ChatTurn:
        if on_text is not None and getattr(self.model, "supports_streaming", False):
            # Only clients that report tool-argument progress get it (the Claude client streams text only).
            if on_tool_args is not None and streams_tool_args(self.model):
                streaming = cast(ToolArgsStreamingModel, self.model)
                return await self._bounded(streaming.chat(messages, tools, on_text=on_text, on_tool_args=on_tool_args))
            return await self._bounded(self.model.chat(messages, tools, on_text=on_text))
        return await self._bounded(self.model.chat(messages, tools))

    def _emit(self, event: dict[str, Any]) -> None:
        if self.events is not None:
            self.events(event)

    @timed("model.queued_generation")
    async def _bounded(self, call: Coroutine[Any, Any, T]) -> T:
        started = False
        waited = False

        def queued(position: int) -> None:
            nonlocal waited
            waited = True
            self._emit({"type": "queued", "position": position})

        try:
            async with self.queue.slot(on_wait=queued):
                started = True
                if waited:
                    self._emit({"type": "status", "stage": "thinking"})
                if self.receive is None:
                    return self._observed(await call)
                generation = asyncio.create_task(call)
                disconnected = asyncio.create_task(self.wait_for_disconnect())
                try:
                    done, _ = await asyncio.wait((generation, disconnected), return_when=asyncio.FIRST_COMPLETED)
                    if disconnected in done:
                        disconnected.result()
                        raise ClientDisconnected
                    return self._observed(generation.result())
                finally:
                    generation.cancel()
                    disconnected.cancel()
                    await asyncio.gather(generation, disconnected, return_exceptions=True)
        except Exception as exc:
            if started and self.on_outcome is not None and (code := generation_failure(exc)) is not None:
                self.on_outcome(False, code)
            raise
        finally:
            if not started:
                call.close()

    def _observed(self, result: T) -> T:
        if self.on_outcome is not None:
            self.on_outcome(True, None)
        return result


def sse(event: dict[str, Any]) -> str:
    return f"data: {json.dumps(event, ensure_ascii=False)}\n\n"


log = logging.getLogger(__name__)

# Errors raised after the request may have reached HIS: the write could have been saved, so its outcome is unknown.
# A connection that never opened (ConnectError, ConnectTimeout) means nothing was sent.
UNKNOWN_OUTCOME_ERRORS = (httpx.ReadTimeout, httpx.WriteTimeout, httpx.PoolTimeout, httpx.ReadError, httpx.WriteError,
                          httpx.RemoteProtocolError, TimeoutError)
UNKNOWN_OUTCOME_MESSAGE = ("HIS did not confirm whether this action was saved. Open the screen in HIS and check before "
                           "trying again.")


def error(status: int, code: str) -> JSONResponse:
    return JSONResponse({"code": code}, status_code=status, headers={"Cache-Control": "no-store"})


MAX_BODY_BYTES = 16_384
TRANSCRIBE_PATH = "/internal/workspace/transcribe"


class BodyLimit:
    """Rejects POST/PUT bodies over MAX_BODY_BYTES before any handler, HIS call or model call runs.

    The voice route alone takes up to MAX_AUDIO_BYTES (15 s of 16 kHz mono speech).
    """

    def __init__(self, app: Any):
        self.app = app

    async def __call__(self, scope: Any, receive: Receive, send: Any) -> None:
        if scope["type"] != "http" or scope["method"] not in ("POST", "PUT"):
            await self.app(scope, receive, send)
            return
        limit = MAX_AUDIO_BYTES if scope["path"] == TRANSCRIBE_PATH else MAX_BODY_BYTES
        body = bytearray()
        while True:
            packet = await receive()
            if packet["type"] == "http.disconnect":
                return
            chunk = packet.get("body", b"")
            if len(body) + len(chunk) > limit:
                await error(413, "REQUEST_TOO_LARGE")(scope, receive, send)
                return
            body.extend(chunk)
            if not packet.get("more_body"):
                break
        delivered = False

        async def replay() -> Any:
            nonlocal delivered
            if delivered:
                return await receive()  # later messages (http.disconnect) still reach the handler
            delivered = True
            return {"type": "http.request", "body": bytes(body), "more_body": False}

        await self.app(scope, replay, send)


def access_target(question: str) -> str | None:
    normalized = re.sub(r"[?!.]+$", "", question.strip().casefold().replace("’", "'"))
    text = " ".join(normalized.split())
    if text in {"check my his permissions", "check my permissions", "check my his access", "what can i access"}:
        return ""
    match = re.fullmatch(
        r"(?:why (?:can't|cannot) i (?:access|open|use)|why don't i have access to|"
        r"(?:can i|am i allowed to) (?:access|open|use)|do i have access to|check my access to) (?:the )?(.+)",
        text,
    )
    return match[1].removesuffix(" screen") if match else None


def access_reply(data: dict, language: Language) -> str:
    matched = data["matchedAuthorizedScreens"]
    if data["status"] == "available":
        title = matched[0]["title"]
        if language == "hinglish":
            return f"HIS ne verify kiya ki aapke current role aur branch mein {title} screen available hai."
        return f"HIS confirms that your current role and branch can open {title}. The screen applies its own action and record permissions."
    if data["status"] == "capability_unconfirmed":
        if language == "hinglish":
            return "Staff Chat aapke menu mein hai, lekin HIS is branch aur role mein Chat permission verify nahi kar saka."
        return "Staff Chat appears in your menu. HIS could not verify the separate Staff Chat permission for this role and branch."
    if data["status"] == "summary":
        screens = data["totalAuthorizedScreens"]
        if language == "hinglish":
            return f"HIS ne aapke current role aur branch mein {screens} screens verify kiye. Kisi screen ka access check karne ke liye uska menu name batayein."
        return f"HIS verified {screens} screens for your current role and branch. Ask about a specific screen by its menu name."
    if language == "hinglish":
        return "HIS aapke current menu mein is screen ko verify nahi kar saka. Exact menu name aur selected branch/role check karein."
    return "HIS could not verify that screen in your current menu. Check the exact screen name and selected branch and role."


def create_app(his_port: int, frontend_port: int, key: str | None, model: str,
               transport: httpx.AsyncBaseTransport | None = None, *, frontend_host: str = "localhost",
               workflow_catalog: WorkflowCatalog | None = None,
               model_concurrency: int = 1, model_queue_size: int = 8, model_queue_wait: float = 45.0,
               answer_provider: str = "private",
               workspace_db_path: Path | str = ":memory:",
               agent_model: ModelGateway | None = None,
               local_model_url: str | None = None, local_model_id: str = "local-his", model_timeout: float = 60.0,
               workspace_secret: str | None = None, provider_env: Mapping[str, str] | None = None,
               provider_transport: httpx.AsyncBaseTransport | None = None,
               model_probe_timeout: float = DEFAULT_PROBE_TIMEOUT,
               model_probe_interval: float = DEFAULT_PROBE_INTERVAL,
               speech: SpeechToText | None = None, speech_hi: SpeechToText | None = None,
               translator: Translator | None = None) -> FastAPI:
    if not all(type(port) is int and 1 <= port <= 65535 for port in (his_port, frontend_port)):
        raise ValueError("Native HIS requires valid loopback ports")
    if not re.fullmatch(r"gemini-[a-z0-9][a-z0-9.-]{0,95}", model):
        raise ValueError("Invalid Gemini model name")
    if answer_provider not in ("private", "gemini") or (answer_provider == "gemini" and not key):
        raise ValueError("The Gemini answer provider requires a configured API key.")
    if frontend_host not in ("localhost", "127.0.0.1"):
        raise ValueError("Native workspace requires a loopback frontend host")
    if type(model_concurrency) is not int or not 1 <= model_concurrency <= 16:
        raise ValueError("Native model capacity must be between 1 and 16 concurrent requests.")

    model_queue = ModelQueue(model_concurrency, model_queue_size, model_queue_wait)
    proactive_checks = ProactiveChecks()
    rag = PlatformHybridRAG(semantic=semantic_index_from_environment())  # None unless AI_EMBEDDING_* is set
    adapter = HisPlatformAdapter(his_port, transport=transport)
    # Role + menu checked with HIS once and reused (his_ai/access_cache.py); writes and admin pass fresh=True.
    access = AccessCache(adapter.resolve_scope)
    mcp = EnterpriseMcpRegistry(adapter, rag=rag)
    store = WorkspaceStore(workspace_db_path, os.environ.get("AI_WORKSPACE_SECRET") or secrets.token_hex(32))
    for tool_name, enabled in store.load_tool_overrides().items():
        mcp.set_tool_enabled(tool_name, enabled)
    # The answering model can be switched at runtime from the admin panel; agent_model is the deployment default.
    providers = ProviderManager(
        store, secret=workspace_secret if workspace_secret is not None else os.environ.get("AI_WORKSPACE_SECRET"),
        local_base_url=local_model_url, local_model=local_model_id, local_api_key=os.environ.get("AI_MODEL_API_KEY"),
        timeout=model_timeout, default_client=agent_model,
        env=provider_env if provider_env is not None else os.environ, transport=provider_transport,
        probe_timeout=model_probe_timeout, probe_interval=model_probe_interval)
    for branch_id, enabled in store.load_branch_writes().items():
        mcp.set_branch_writes(branch_id, enabled)

    origin = f"http://{frontend_host}:{frontend_port}"
    app = FastAPI(title="HIS Enterprise AI Service", docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(BodyLimit)
    app.state.model_queue = model_queue
    app.state.workspace_store = store

    warm_tasks: set[asyncio.Task[None]] = set()

    def warm_prompt_cache(scope: ResolvedScope, language: Language) -> None:
        """Pre-read this user's system prompt and permitted tools while the private model is idle.

        Called when the assistant opens, so the long, stable part of the prompt is cached by the time the user asks.
        Best effort: skipped when the model is busy or external, and failures never reach the user.
        """
        active = providers.current()
        if active is None or active.external or model_queue.active or model_queue.waiting:
            return
        model = active.client
        if not hasattr(model, "warm"):
            return
        messages = [{"role": "system", "content": system_prompt()}, {"role": "user", "content": "."}]
        tools = tool_definitions(mcp.permitted_tools(scope))
        providers.set_probe_prompt(messages, tools)

        async def run() -> None:
            try:
                async with model_queue.try_slot():
                    await model.warm(messages, tools)
            except (ModelBusy, httpx.HTTPError, TimeoutError, ValueError):
                pass

        task = asyncio.create_task(run())
        warm_tasks.add(task)
        task.add_done_callback(warm_tasks.discard)

    def check_local_model() -> dict[str, Any]:
        """The local model's last known generation health; starts a background probe when the result is stale.

        Never waits for the probe, so health and admin pages stay fast even when the model server hangs. The probe
        runs only when no user request is running or queued, so it can never delay or compete with one.
        """
        if providers.local_probe_due() and not model_queue.active and not model_queue.waiting:
            async def run() -> None:
                try:
                    async with model_queue.try_slot():
                        await providers.probe_local()
                except ModelBusy:
                    pass

            task = asyncio.create_task(run())
            warm_tasks.add(task)
            task.add_done_callback(warm_tasks.discard)
        return providers.local_health.snapshot()

    def record_admin_change(credentials: str, scope: ResolvedScope, event_type: str, tools: list[str], enabled: bool) -> None:
        store.record_audit(
            scope_key=scope_partition_key(credentials, scope.branch_id, scope.role_id),
            branch_id=scope.branch_id,
            role_id=scope.role_id,
            event_type=event_type,
            intent="admin",
            tools=tools,
            provider="admin_console",
            outcome="enabled" if enabled else "disabled",
            latency_ms=0,
        )

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request: Request, exc: RequestValidationError):
        return error(400, "INVALID_WORKSPACE_REQUEST")

    @app.get("/health/ready")
    async def ready():
        try:
            active = await asyncio.to_thread(workflow_catalog.active) if workflow_catalog else None
        except CatalogError:
            return error(503, "WORKFLOW_CATALOG_UNAVAILABLE")
        local_health = check_local_model()
        status = providers.status()
        active_provider = (status["active"] or {}).get("provider")
        return {
            # Still HTTP 200: the service runs and an administrator can switch provider. "degraded" says the model
            # answering questions cannot generate.
            "status": "degraded" if active_provider == "local" and local_health["state"] == "degraded" else "ready",
            "geminiConfigured": bool(key),
            "privateModelConfigured": next(p["available"] for p in status["providers"] if p["id"] == "local"),
            "privateModelHealth": local_health,
            "activeProvider": active_provider,
            "answerProvider": answer_provider,
            "workflowRelease": active[0] if active else None,
            "platformKnowledge": rag.stats(),
            "mcpToolsCount": sum(tool["enabled"] for tool in mcp.all_specs_status()),
            "speechConfigured": speech is not None,
            "hindiSpeechConfigured": speech_hi is not None,
            "translationConfigured": translator is not None,
        }

    def bearer(request: Request) -> str | JSONResponse:
        if request.headers.getlist("Origin") not in ([], [origin]):
            return error(403, "WORKSPACE_ORIGIN_DENIED")
        credentials = request.headers.getlist("Authorization")
        if len(credentials) != 1 or not re.fullmatch(r"Bearer [A-Za-z0-9._~-]{1,8192}", credentials[0]):
            return error(401, "HIS_SESSION_REQUIRED")
        return credentials[0]

    # ---------------- Full Enterprise AI Agent Endpoints ----------------

    @app.get("/internal/workspace/proactive")
    async def workspace_proactive(
        branchId: PositiveQueryId,
        roleId: PositiveQueryId,
        request: Request,
        route: str | None = None,
        language: ChatLanguage = "en",
    ):
        language = "en" if language == "hi" else language  # proactive tips stay English in Hindi chats (phase 1)
        credentials = bearer(request)
        if isinstance(credentials, JSONResponse):
            return credentials
        try:
            scope = await access.get(branchId, roleId, credentials)
        except HisAuthError as exc:
            return error(exc.status, exc.code)
        except (httpx.HTTPError, TimeoutError, ValueError):
            return error(503, "HIS_UNAVAILABLE")
        clean_route = route.strip("/").lower() if route else None
        if clean_route and not re.fullmatch(r"[a-z0-9-]{1,64}", clean_route):
            clean_route = None
        warm_prompt_cache(scope, language)
        brief = await build_proactive_brief(scope, mcp, clean_route, language, checks_cache=proactive_checks,
                                            cache_key=scope_partition_key(credentials, branchId, roleId))
        return JSONResponse(brief, headers={"Cache-Control": "no-store"})

    async def training_scope(request: Request, branch_id: int, role_id: int, *,
                             fresh: bool = False) -> ResolvedScope | JSONResponse:
        credentials = bearer(request)
        if isinstance(credentials, JSONResponse):
            return credentials
        try:
            return await access.get(branch_id, role_id, credentials, fresh=fresh)
        except HisAuthError as exc:
            return error(exc.status, exc.code)
        except (httpx.HTTPError, TimeoutError, ValueError):
            return error(503, "HIS_UNAVAILABLE")

    @app.get("/internal/workspace/training/catalog")
    async def training_catalog(branchId: PositiveQueryId, roleId: PositiveQueryId, request: Request):
        """Every screen the user can open plus the process pipelines, filtered by the verified HIS menu."""
        scope = await training_scope(request, branchId, roleId)
        if isinstance(scope, JSONResponse):
            return scope
        return JSONResponse(training.catalog_for(scope.authorized_routes, mcp.screen_guides),
                            headers={"Cache-Control": "no-store"})

    @app.get("/internal/workspace/training/course")
    async def training_course(branchId: PositiveQueryId, roleId: PositiveQueryId, route: ScreenRoute, request: Request):
        scope = await training_scope(request, branchId, roleId)
        if isinstance(scope, JSONResponse):
            return scope
        course = training.course_for(route, scope.authorized_routes, mcp.screen_guides)
        if course is None:
            return error(403, "HIS_SCREEN_REQUIRED")
        return JSONResponse(course, headers={"Cache-Control": "no-store"})

    @app.get("/internal/workspace/speech")
    async def speech_status(request: Request):
        """Whether voice input is set up, so the chat shows its microphone button only when it can work."""
        credentials = bearer(request)
        if isinstance(credentials, JSONResponse):
            return credentials
        return JSONResponse({"available": speech is not None, "hindi": speech_hi is not None,
                             "translation": translator is not None}, headers={"Cache-Control": "no-store"})

    @app.post(TRANSCRIBE_PATH)
    async def transcribe(branchId: PositiveQueryId, roleId: PositiveQueryId, request: Request,
                         language: Literal["en", "hi"] = "en"):
        """One spoken turn (16 kHz mono WAV) to text. The audio is not stored and the text is not logged.
        language=hi uses the Hindi speech model, which writes Devanagari."""
        credentials = bearer(request)
        if isinstance(credentials, JSONResponse):
            return credentials
        engine = speech_hi if language == "hi" else speech
        if engine is None:
            return error(503, "SPEECH_UNAVAILABLE")
        if request.headers.get("Content-Type", "").split(";")[0].strip().lower() != "audio/wav":
            return error(415, "AUDIO_WAV_REQUIRED")
        audio = await request.body()
        try:
            wav_duration(audio)
        except ValueError:
            return error(400, "INVALID_AUDIO")
        # HIS confirms the session before the speech model runs, so an invalid token cannot use it (the check costs
        # 0.1-0.3 s, measured 2026-12-10).
        scope = await training_scope(request, branchId, roleId)
        if isinstance(scope, JSONResponse):
            return scope
        try:
            text = await engine.transcribe(audio)
        except SpeechBusy:
            return error(503, "SPEECH_BUSY")
        except (httpx.HTTPError, TimeoutError, ValueError):
            return error(503, "SPEECH_UNAVAILABLE")
        return JSONResponse({"text": text}, headers={"Cache-Control": "no-store"})

    @app.post("/internal/workspace/access/warm")
    async def warm_access(body: WorkspaceScope, request: Request):
        """Check the user's HIS role and menu now (after login or a role change) so the first question is fast."""
        credentials = bearer(request)
        if isinstance(credentials, JSONResponse):
            return credentials
        try:
            scope = await access.warm(body.branchId, body.roleId, credentials)
        except HisAuthError as exc:
            return error(exc.status, exc.code)
        except (httpx.HTTPError, TimeoutError, ValueError):
            return error(503, "HIS_UNAVAILABLE")
        return JSONResponse({"ready": True, "screens": len(scope.authorized_routes)},
                            headers={"Cache-Control": "no-store"})

    @app.post("/internal/workspace/access/forget")
    async def forget_access(request: Request):
        """Logout: drop the cached access of this login. Only the caller's own entries are keyed by its token."""
        credentials = bearer(request)
        if isinstance(credentials, JSONResponse):
            return credentials
        access.forget(credentials)
        return JSONResponse({"forgotten": True}, headers={"Cache-Control": "no-store"})

    @app.get("/internal/workspace/memory")
    async def list_memory(branchId: PositiveQueryId, roleId: PositiveQueryId, request: Request):
        """Notes the agent keeps for this user, branch and role (shown so the user can review and clear them)."""
        scope = await training_scope(request, branchId, roleId)
        if isinstance(scope, JSONResponse):
            return scope
        skey = scope_partition_key(str(bearer(request)), branchId, roleId)
        return JSONResponse({"memories": store.list_memory(skey)}, headers={"Cache-Control": "no-store"})

    @app.delete("/internal/workspace/memory")
    async def clear_memory(branchId: PositiveQueryId, roleId: PositiveQueryId, request: Request):
        scope = await training_scope(request, branchId, roleId, fresh=True)
        if isinstance(scope, JSONResponse):
            return scope
        skey = scope_partition_key(str(bearer(request)), branchId, roleId)
        return JSONResponse({"deleted": store.forget_memory(skey)}, headers={"Cache-Control": "no-store"})

    @app.post("/internal/workspace/chat")
    async def enterprise_chat(body: EnterpriseChatRequest, request: Request):
        credentials = bearer(request)
        if isinstance(credentials, JSONResponse):
            return credentials
        try:
            scope = await access.get(body.branchId, body.roleId, credentials)
        except HisAuthError as exc:
            return error(exc.status, exc.code)
        except (httpx.HTTPError, TimeoutError, ValueError):
            return error(503, "HIS_UNAVAILABLE")

        skey = scope_partition_key(credentials, body.branchId, body.roleId)
        conv_id = store.ensure_conversation(body.conversationId, skey, body.branchId, body.roleId, body.query[:80])
        # The model sees the last few turns in full; older user questions become 'earlier topics'.
        history = store.get_history(conv_id, skey, limit=24)
        published = None
        if workflow_catalog:
            try:
                published = await asyncio.to_thread(workflow_catalog.active)
            except CatalogError:
                return error(503, "WORKFLOW_CATALOG_UNAVAILABLE")

        hindi = body.language == "hi"
        agent_language: Language = "hinglish" if body.language == "hinglish" else "en"
        screen_titles = [page.title for page in scope.authorized_routes.values()]

        async def hindi_question() -> tuple[str, bool]:
            """The English question for the agent and whether Hindi translation failed (owner decision 2026-12-10)."""
            state = store.get_workflow_state(conv_id, skey)
            if state and (state.get("collectedFields") or {}).get("__expectedField"):
                # A form is waiting for a value (a name, a phone): translating could change it.
                return form_reply(body.query), False
            if translator is None:
                return normalize_digits(body.query), True
            try:
                return await translator.to_english(body.query, screen_titles), False
            except TranslationUnavailable:
                return normalize_digits(body.query), True

        async def hindi_answer(english: str, tool_results: object, failed: bool) -> str:
            if not failed and translator is not None:
                try:
                    return await translator.to_hindi(english, terms_from(tool_results, answer=english,
                                                                         titles=screen_titles))
                except TranslationUnavailable:
                    pass
            return f"{UNAVAILABLE_NOTE}\n\n{english}"

        @timed("workspace.turn")
        async def answer(receive: Receive | None, events: EventSink | None) -> tuple[int, dict[str, Any]]:
            """Run the agent and persist the turn. Returns (HTTP status, payload or error body)."""
            question, translation_failed = await hindi_question() if hindi else (body.query, False)
            active = providers.current()
            if active:
                select_provider(active.provider, active.model_name)
            client = active.client if active else None
            external = bool(active and active.external)
            # Real answers on the local model double as health checks: a timeout marks it degraded at once.
            on_outcome = providers.record_local_outcome if active and active.provider == "local" else None
            bound = RequestModel(client, model_queue, receive, events, on_outcome) if client is not None else None
            runtime = EnterpriseRuntime(
                rag=rag,
                mcp=mcp,
                store=store,
                chat_model=bound if bound and hasattr(client, "chat") else None,
                # Guided workflows collect patient details, so an external provider is never used for them.
                workflow_model=bound if bound and hasattr(client, "generate") and not external else None,
                legacy_workflows=not (bound and hasattr(client, "chat")) or external,
                events=events,
                # "private" is the established label for the on-premises model; cloud providers use their id.
                provider_label=("private" if active.provider == "local" else active.provider) if active else "local_rag",
            )
            ui_ctx = body.uiContext.model_dump() if body.uiContext else None
            try:
                result = await run_enterprise_agent(
                    {
                        # "Hello, open vendor master", "vendor IT 15" (voice): greeting and slips cleaned first.
                        "question": clean_question(question),
                        "language": agent_language,
                        "scope": scope,
                        "scope_key": skey,
                        "conversation_id": conv_id,
                        "current_route": body.contextRoute,
                        "ui_context": ui_ctx,
                        "published": published,
                        "history": history,
                    },
                    runtime,
                )
                # A model answer takes seconds, during which HIS access may be revoked: check HIS again (~40 ms) and
                # withhold the answer if it changed. Code answers (vendor desk, navigation) take well under a second
                # and use the cached access.
                used_model = result.get("provider") == runtime.provider_label
                confirmed = await access.get(body.branchId, body.roleId, credentials, fresh=used_model)
                if (
                    confirmed.authorized_routes != scope.authorized_routes
                    or confirmed.can_use_chat != scope.can_use_chat
                    or confirmed.staff_chat_in_menu != scope.staff_chat_in_menu
                ):
                    return 403, {"code": "HIS_SCREEN_REQUIRED"}
                if workflow_catalog and published and (await asyncio.to_thread(workflow_catalog.active))[0] != published[0]:
                    return 503, {"code": "WORKFLOW_RELEASE_CHANGED"}
            except ModelBusy:
                return 503, {"code": "WORKSPACE_MODEL_BUSY"}
            except ClientDisconnected:
                return 499, {}
            except HisAuthError as exc:
                return exc.status, {"code": exc.code}
            except (httpx.HTTPError, TimeoutError, ValueError, TypeError):
                return 503, {"code": "HIS_UNAVAILABLE"}

            # History keeps the English text the agent works with (follow-ups, "that vendor"); a Hindi chat also keeps
            # what the user saw, for reloading the conversation. Approval cards and tool results are never translated.
            english = result["answer"]
            shown = await hindi_answer(english, result.get("toolResults"), translation_failed) if hindi else english
            user_meta = {"display": {"language": "hi", "text": body.query}} if hindi and question != body.query else None
            store.append_message(conv_id, skey, "user", question, metadata=user_meta)
            store.append_message(
                conv_id,
                skey,
                "assistant",
                english,
                metadata={
                    "intent": result["intent"],
                    "tools": result["toolsUsed"],
                    "citations": result["citations"],
                    "provider": result["provider"],
                    # Labels only (no typed values): what the assistant did on the screen, for current_task.
                    "screen": screen_steps(result.get("uiActions") or []),
                } | ({"display": {"language": "hi", "text": shown}} if hindi else {}),
            )
            return 200, {k: v for k, v in result.items() if k != "toolResults"} | {
                "answer": shown,
                "conversationId": conv_id,
                "isAdmin": scope.is_admin,
            }

        if not body.stream:
            status, data = await answer(request.receive, None)
            if status == 499:
                return Response(status_code=499)
            resp = JSONResponse(data, status_code=status, headers={"Cache-Control": "no-store"})
            if data.get("code") == "WORKSPACE_MODEL_BUSY":
                resp.headers["Retry-After"] = "2"
            return resp

        def visible(event: dict[str, Any]) -> bool:
            # A Hindi chat gets the translated answer in "done"; streaming the English draft would flash English text.
            return not (hindi and event.get("type") == "delta")

        async def event_stream() -> AsyncIterator[str]:
            events: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
            task = asyncio.create_task(answer(None, events.put_nowait))
            try:
                yield sse({"type": "status", "stage": "started", "conversationId": conv_id})
                while not task.done():
                    getter = asyncio.ensure_future(events.get())
                    await asyncio.wait((getter, task), return_when=asyncio.FIRST_COMPLETED)
                    if getter.done():
                        if visible(event := getter.result()):
                            yield sse(event)
                    else:
                        getter.cancel()
                while not events.empty():
                    if visible(event := events.get_nowait()):
                        yield sse(event)
                status, data = task.result()
                yield sse({"type": "done", "payload": data} if status == 200 else {"type": "error", **data})
            finally:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)

        return StreamingResponse(event_stream(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})

    @app.get("/internal/workspace/conversations")
    async def list_conversations(branchId: PositiveQueryId, roleId: PositiveQueryId, request: Request):
        credentials = bearer(request)
        if isinstance(credentials, JSONResponse):
            return credentials
        try:
            scope = await access.get(branchId, roleId, credentials)
        except HisAuthError as exc:
            return error(exc.status, exc.code)
        except (httpx.HTTPError, TimeoutError, ValueError):
            return error(503, "HIS_UNAVAILABLE")
        skey = scope_partition_key(credentials, branchId, roleId)
        return JSONResponse({
            "conversations": store.list_conversations(skey),
            "isAdmin": scope.is_admin,
            "authorizedScreenCount": len(scope.authorized_routes),
            "permittedTools": [t.name for t in mcp.permitted_tools(scope)],
        }, headers={"Cache-Control": "no-store"})

    @app.get("/internal/workspace/conversations/{conversation_id}")
    async def get_conversation(conversation_id: UUID, branchId: PositiveQueryId, roleId: PositiveQueryId, request: Request):
        credentials = bearer(request)
        if isinstance(credentials, JSONResponse):
            return credentials
        try:
            await access.get(branchId, roleId, credentials)
        except HisAuthError as exc:
            return error(exc.status, exc.code)
        except (httpx.HTTPError, TimeoutError, ValueError):
            return error(503, "HIS_UNAVAILABLE")
        skey = scope_partition_key(credentials, branchId, roleId)
        messages = store.get_history(str(conversation_id), skey, limit=40)
        for message in messages:  # Hindi turns: show what the user saw, not the English kept for the agent
            display = (message.get("metadata") or {}).get("display")
            if isinstance(display, dict) and isinstance(display.get("text"), str):
                message["content"] = display["text"]
        return JSONResponse({"conversationId": str(conversation_id), "messages": messages},
                            headers={"Cache-Control": "no-store"})

    @app.delete("/internal/workspace/conversations/{conversation_id}")
    async def delete_conversation(conversation_id: UUID, branchId: PositiveQueryId, roleId: PositiveQueryId, request: Request):
        credentials = bearer(request)
        if isinstance(credentials, JSONResponse):
            return credentials
        try:
            await access.get(branchId, roleId, credentials, fresh=True)
        except HisAuthError as exc:
            return error(exc.status, exc.code)
        except (httpx.HTTPError, TimeoutError, ValueError):
            return error(503, "HIS_UNAVAILABLE")
        skey = scope_partition_key(credentials, branchId, roleId)
        deleted = store.delete_conversation(str(conversation_id), skey)
        return JSONResponse({"deleted": deleted}, headers={"Cache-Control": "no-store"})

    @app.post("/internal/workspace/approvals/confirm")
    @timed("approval.confirm")
    async def confirm_approval(body: ApprovalConfirmRequest, request: Request):
        credentials = bearer(request)
        if isinstance(credentials, JSONResponse):
            return credentials
        try:
            scope = await access.get(body.branchId, body.roleId, credentials, fresh=True)
        except HisAuthError as exc:
            return error(exc.status, exc.code)
        except (httpx.HTTPError, TimeoutError, ValueError):
            return error(503, "HIS_UNAVAILABLE")
        if not mcp.writes_allowed(scope.branch_id):
            return error(403, "WORKSPACE_WRITES_DISABLED")

        skey = scope_partition_key(credentials, body.branchId, body.roleId)
        claim_state, claimed = store.verify_and_claim_approval(
            approval_id=str(body.approvalId),
            nonce=body.nonce,
            scope_key=skey,
            branch_id=body.branchId,
            role_id=body.roleId,
        )
        if claim_state == "not_found":
            return error(404, "APPROVAL_NOT_FOUND")
        if claim_state == "invalid_nonce":
            return error(403, "APPROVAL_NONCE_INVALID")
        if claim_state == "expired":
            return error(410, "APPROVAL_EXPIRED")
        if claim_state == "already_executed":
            return JSONResponse({"status": "executed", "replayed": True, "receipt": claimed},
                                headers={"Cache-Control": "no-store"})
        if claim_state != "claimed":
            return error(409, "APPROVAL_CONFLICT")

        tool_name = str(claimed["toolName"])
        spec = mcp.get_spec(tool_name)
        if spec is None or not mcp.is_permitted(spec, scope):
            store.complete_approval(str(body.approvalId), "denied", {"error": "TOOL_ACCESS_DENIED"})
            return error(403, "TOOL_ACCESS_DENIED")

        try:
            with operation("tool.write", tool=spec.name) as write:
                exec_res = await adapter.execute_confirmed_write(scope, tool_name, dict(claimed["arguments"]))
            receipt = {"approvalId": str(body.approvalId), "toolName": tool_name, "result": exec_res}
            store.complete_approval(str(body.approvalId), "executed", receipt)
            store.record_audit(
                scope_key=skey,
                branch_id=body.branchId,
                role_id=body.roleId,
                event_type="write_executed",
                intent="write_proposal",
                tools=[tool_name],
                provider="mcp_write",
                outcome="executed",
                latency_ms=round(write["elapsedMs"]),
            )
            return JSONResponse({"status": "executed", "replayed": False, "receipt": receipt},
                                headers={"Cache-Control": "no-store"})
        except HisAuthError as exc:
            store.complete_approval(str(body.approvalId), "denied", {"error": exc.code})
            return error(exc.status, exc.code)
        except UNKNOWN_OUTCOME_ERRORS as exc:
            # Never retried automatically: a second run could save the same record twice.
            log.warning("Write %s outcome unknown (%s)", tool_name, type(exc).__name__)
            store.complete_approval(str(body.approvalId), "unknown", {"error": "HIS_WRITE_OUTCOME_UNKNOWN"})
            return JSONResponse({"status": "unknown", "code": "HIS_WRITE_OUTCOME_UNKNOWN",
                                 "message": UNKNOWN_OUTCOME_MESSAGE}, status_code=202,
                                headers={"Cache-Control": "no-store"})
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
            # Exception text can hold internal addresses or HIS internals: log the type, return a fixed message.
            log.warning("Write %s failed (%s)", tool_name, type(exc).__name__)
            store.complete_approval(str(body.approvalId), "failed", {"error": "HIS_WRITE_FAILED"})
            return JSONResponse({"code": "HIS_WRITE_FAILED", "error": "HIS could not execute this action."},
                                status_code=502, headers={"Cache-Control": "no-store"})

    @app.post("/internal/workspace/approvals/reconcile")
    async def reconcile_approval(body: ApprovalConfirmRequest, request: Request):
        """'Check status' for a write whose outcome was unknown: returns the receipt if it ran; never re-runs it."""
        credentials = bearer(request)
        if isinstance(credentials, JSONResponse):
            return credentials
        try:
            await access.get(body.branchId, body.roleId, credentials, fresh=True)
        except HisAuthError as exc:
            return error(exc.status, exc.code)
        except (httpx.HTTPError, TimeoutError, ValueError):
            return error(503, "HIS_UNAVAILABLE")
        skey = scope_partition_key(credentials, body.branchId, body.roleId)
        found = store.reconcile_approval(str(body.approvalId), skey, body.nonce)
        if found is None:
            return error(404, "APPROVAL_NOT_FOUND")
        state, detail = found
        if state == "executed":
            return JSONResponse({"status": "executed", "replayed": True, "receipt": detail},
                                headers={"Cache-Control": "no-store"})
        return JSONResponse({"status": "unknown", "code": "HIS_WRITE_OUTCOME_UNKNOWN",
                             "message": UNKNOWN_OUTCOME_MESSAGE}, status_code=202, headers={"Cache-Control": "no-store"})

    @app.get("/internal/workspace/approvals/{approval_id}")
    async def approval_lookup(approval_id: UUID, branchId: PositiveQueryId, roleId: PositiveQueryId, request: Request):
        credentials = bearer(request)
        if isinstance(credentials, JSONResponse):
            return credentials
        try:
            await access.get(branchId, roleId, credentials)
        except HisAuthError as exc:
            return error(exc.status, exc.code)
        except (httpx.HTTPError, TimeoutError, ValueError):
            return error(503, "HIS_UNAVAILABLE")
        skey = scope_partition_key(credentials, branchId, roleId)
        rec = store.get_approval(str(approval_id), skey)
        if rec is None:
            return error(404, "APPROVAL_NOT_FOUND")
        return JSONResponse(rec, headers={"Cache-Control": "no-store"})

    @app.post("/internal/workspace/mcp")
    async def mcp_rpc(branchId: PositiveQueryId, roleId: PositiveQueryId, request: Request):
        credentials = bearer(request)
        if isinstance(credentials, JSONResponse):
            return credentials
        try:
            scope = await access.get(branchId, roleId, credentials, fresh=True)
        except HisAuthError as exc:
            return error(exc.status, exc.code)
        except (httpx.HTTPError, TimeoutError, ValueError):
            return error(503, "HIS_UNAVAILABLE")
        try:
            payload = await request.json()
        except ValueError:
            return error(400, "INVALID_MCP_PAYLOAD")
        if not isinstance(payload, dict):
            return error(400, "INVALID_MCP_PAYLOAD")
        return JSONResponse(await mcp.handle_mcp_rpc(payload, scope), headers={"Cache-Control": "no-store"})

    @app.post("/internal/workspace/calculate")
    async def calculate_endpoint(body: CalculateRequest, request: Request):
        credentials = bearer(request)
        if isinstance(credentials, JSONResponse):
            return credentials
        try:
            await access.get(body.branchId, body.roleId, credentials)
        except HisAuthError as exc:
            return error(exc.status, exc.code)
        except (httpx.HTTPError, TimeoutError, ValueError):
            return error(503, "HIS_UNAVAILABLE")
        try:
            return JSONResponse(adapter.calculate_his_values(formula_type=body.formulaType, params=body.params),
                                headers={"Cache-Control": "no-store"})
        except (ValueError, KeyError, TypeError) as exc:
            return JSONResponse({"code": "CALCULATION_ERROR", "detail": str(exc)}, status_code=400)

    @app.get("/internal/workspace/admin/overview")
    async def admin_overview(branchId: PositiveQueryId, roleId: PositiveQueryId, request: Request):
        credentials = bearer(request)
        if isinstance(credentials, JSONResponse):
            return credentials
        try:
            scope = await access.get(branchId, roleId, credentials, fresh=True)
        except HisAuthError as exc:
            return error(exc.status, exc.code)
        except (httpx.HTTPError, TimeoutError, ValueError):
            return error(503, "HIS_UNAVAILABLE")
        if not scope.is_admin:
            return error(403, "ADMIN_ROLE_REQUIRED")
        tools_status = mcp.all_specs_status(branchId)
        audits = store.recent_audit_logs(limit=40, branch_id=branchId)
        check_local_model()
        return JSONResponse({
            "branchId": branchId,
            "roleId": roleId,
            "knowledgeStats": rag.stats(),
            "tools": tools_status,
            "toolStatuses": tools_status,
            "writesEnabled": mcp.writes_allowed(branchId),
            "providerStatus": providers.status(),
            "recentAuditLogs": audits,
            "recentAudits": audits,
            "recentApprovals": store.recent_approvals(limit=25, branch_id=branchId),
            "recentActivities": store.recent_activity_logs(limit=40, branch_id=branchId),
            "recentFeedback": store.recent_feedback(limit=25, branch_id=branchId),
            "quality": store.quality_summary(branchId),
        }, headers={"Cache-Control": "no-store"})

    @app.post("/internal/workspace/telemetry")
    async def record_workspace_telemetry(body: TelemetryRequest, request: Request):
        credentials = bearer(request)
        if isinstance(credentials, JSONResponse):
            return credentials
        try:
            await access.get(body.branchId, body.roleId, credentials)
        except HisAuthError as exc:
            return error(exc.status, exc.code)
        except (httpx.HTTPError, TimeoutError, ValueError):
            return error(503, "HIS_UNAVAILABLE")
        skey = scope_partition_key(credentials, body.branchId, body.roleId)
        store.record_activity(
            scope_key=skey,
            branch_id=body.branchId,
            role_id=body.roleId,
            route=body.route,
            event_type=body.eventType,
            detail=body.detail,
        )
        return JSONResponse({"recorded": True}, headers={"Cache-Control": "no-store"})

    @app.post("/internal/workspace/audit/screen-save")
    async def audit_screen_save(body: ScreenSaveAuditRequest, request: Request):
        """Every chat "Press Save" click lands in the AI audit log, like approval-card writes do."""
        credentials = bearer(request)
        if isinstance(credentials, JSONResponse):
            return credentials
        try:
            scope = await access.get(body.branchId, body.roleId, credentials)
        except HisAuthError as exc:
            return error(exc.status, exc.code)
        except (httpx.HTTPError, TimeoutError, ValueError):
            return error(503, "HIS_UNAVAILABLE")
        if body.route not in scope.authorized_routes:
            return error(403, "HIS_SCREEN_REQUIRED")
        store.record_audit(
            scope_key=scope_partition_key(credentials, body.branchId, body.roleId),
            branch_id=body.branchId,
            role_id=body.roleId,
            event_type="screen_save",
            intent=body.route,
            tools=[body.label],
            provider="user_click",
            outcome=body.outcome,
            latency_ms=0,
        )
        return JSONResponse({"recorded": True}, headers={"Cache-Control": "no-store"})

    @app.post("/internal/workspace/feedback")
    async def submit_workspace_feedback(body: FeedbackRequest, request: Request):
        credentials = bearer(request)
        if isinstance(credentials, JSONResponse):
            return credentials
        try:
            await access.get(body.branchId, body.roleId, credentials)
        except HisAuthError as exc:
            return error(exc.status, exc.code)
        except (httpx.HTTPError, TimeoutError, ValueError):
            return error(503, "HIS_UNAVAILABLE")
        skey = scope_partition_key(credentials, body.branchId, body.roleId)
        saved = store.record_feedback(
            scope_key=skey,
            branch_id=body.branchId,
            role_id=body.roleId,
            route=body.route,
            intent=body.intent,
            question_summary=body.question,
            rating=body.rating,
            note=body.note,
        )
        return JSONResponse(saved, headers={"Cache-Control": "no-store"})

    @app.post("/internal/workspace/admin/tools/{tool_name}")
    async def admin_toggle_tool(tool_name: str, body: ToolToggleRequest, request: Request):
        credentials = bearer(request)
        if isinstance(credentials, JSONResponse):
            return credentials
        try:
            scope = await access.get(body.branchId, body.roleId, credentials, fresh=True)
        except HisAuthError as exc:
            return error(exc.status, exc.code)
        except (httpx.HTTPError, TimeoutError, ValueError):
            return error(503, "HIS_UNAVAILABLE")
        if not scope.is_admin:
            return error(403, "ADMIN_ROLE_REQUIRED")
        if not mcp.set_tool_enabled(tool_name, body.enabled):
            return error(404, "UNKNOWN_TOOL")
        store.set_tool_override(tool_name, body.enabled)
        record_admin_change(credentials, scope, "admin_tool_toggle", [tool_name], body.enabled)
        return JSONResponse({"toolName": tool_name, "enabled": body.enabled}, headers={"Cache-Control": "no-store"})

    @app.post("/internal/workspace/admin/writes-toggle")
    async def admin_toggle_writes(body: ToolToggleRequest, request: Request):
        credentials = bearer(request)
        if isinstance(credentials, JSONResponse):
            return credentials
        try:
            scope = await access.get(body.branchId, body.roleId, credentials, fresh=True)
        except HisAuthError as exc:
            return error(exc.status, exc.code)
        except (httpx.HTTPError, TimeoutError, ValueError):
            return error(503, "HIS_UNAVAILABLE")
        if not scope.is_admin:
            return error(403, "ADMIN_ROLE_REQUIRED")
        # The switch applies to the administrator's own branch only, survives restarts and is audited.
        store.set_branch_writes(scope.branch_id, body.enabled)
        mcp.set_branch_writes(scope.branch_id, body.enabled)
        record_admin_change(credentials, scope, "admin_writes_toggle", [], body.enabled)
        return JSONResponse({"writesEnabled": mcp.writes_allowed(scope.branch_id)}, headers={"Cache-Control": "no-store"})

    async def admin_scope(body_scope: WorkspaceScope, request: Request) -> tuple[str, ResolvedScope] | JSONResponse:
        credentials = bearer(request)
        if isinstance(credentials, JSONResponse):
            return credentials
        try:
            scope = await access.get(body_scope.branchId, body_scope.roleId, credentials, fresh=True)
        except HisAuthError as exc:
            return error(exc.status, exc.code)
        except (httpx.HTTPError, TimeoutError, ValueError):
            return error(503, "HIS_UNAVAILABLE")
        if not scope.is_admin:
            return error(403, "ADMIN_ROLE_REQUIRED")
        return credentials, scope

    @app.get("/internal/workspace/admin/ai-provider")
    async def admin_ai_provider(branchId: PositiveQueryId, roleId: PositiveQueryId, request: Request):
        checked = await admin_scope(WorkspaceScope(branchId=branchId, roleId=roleId), request)
        if isinstance(checked, JSONResponse):
            return checked
        check_local_model()
        return JSONResponse(providers.status(), headers={"Cache-Control": "no-store"})

    evaluation_lock = asyncio.Lock()
    evaluation_next: dict[str, float] = {}

    @app.post("/internal/workspace/admin/ai-provider/vendor-evaluation")
    async def admin_vendor_evaluation(body: VendorEvaluationRequest, request: Request):
        checked = await admin_scope(body, request)
        if isinstance(checked, JSONResponse):
            return checked
        credentials, scope = checked
        if evaluation_lock.locked() or time.monotonic() < evaluation_next.get(body.provider, 0):
            return error(429, "RATE_LIMITED")
        async with evaluation_lock:
            evaluation_next[body.provider] = time.monotonic() + 45
            try:
                result = await evaluate_vendor(providers, body.provider)
            except ProviderError as exc:
                record_admin_change(credentials, scope, "admin_vendor_probe_failed", [body.provider], False)
                return error(exc.status, exc.code)
            record_admin_change(credentials, scope, "admin_vendor_probe", [body.provider], True)
            return JSONResponse(result, headers={"Cache-Control": "no-store"})

    @app.post("/internal/workspace/admin/ai-provider/test")
    async def admin_test_ai_provider(body: ProviderTestRequest, request: Request):
        checked = await admin_scope(body, request)
        if isinstance(checked, JSONResponse):
            return checked
        try:
            result = await providers.test(body.provider, api_key=body.apiKey, model=body.model or None)
        except ProviderError as exc:
            return error(exc.status, exc.code)
        return JSONResponse(result, headers={"Cache-Control": "no-store"})

    @app.post("/internal/workspace/admin/ai-provider")
    async def admin_save_ai_provider(body: ProviderSaveRequest, request: Request):
        checked = await admin_scope(body, request)
        if isinstance(checked, JSONResponse):
            return checked
        credentials, scope = checked
        try:
            providers.save(body.provider, model=body.model, api_key=body.apiKey, clear_key=body.clearKey)
            if body.activate:
                providers.activate(body.provider)
                # A newly chosen local model starts with an empty prompt cache; fill it now, not on the first question.
                warm_prompt_cache(scope, "en")
        except ProviderError as exc:
            return error(exc.status, exc.code)
        # The audit records who changed what, never the key itself.
        changes = [f"provider:{body.provider}"] + (["model"] if body.model else []) + (
            ["api_key"] if body.apiKey else []) + (["clear_key"] if body.clearKey else [])
        record_admin_change(credentials, scope, "admin_ai_provider_activate" if body.activate else "admin_ai_provider_save",
                            changes, True)
        return JSONResponse(providers.status(), headers={"Cache-Control": "no-store"})

    return app


def local_model_url(environ: Mapping[str, str]) -> str | None:
    """The private model server from deployment configuration (never from the browser)."""
    port = environ.get("AI_MODEL_PORT")
    return environ.get("AI_MODEL_BASE_URL") or (f"http://127.0.0.1:{int(port)}/v1" if port else None)


def agent_model_from_environment(environ: Mapping[str, str]) -> OpenAIChatModel | None:
    """Select the chat agent's model.

    ``AI_NATIVE_ANSWER_PROVIDER=gemini`` opts in to Gemini (external: identifiers are masked, guided workflows stay
    local). Otherwise a private OpenAI-compatible server at ``AI_MODEL_BASE_URL`` (or loopback ``AI_MODEL_PORT``).
    """
    timeout = float(environ.get("AI_AGENT_MODEL_TIMEOUT", "60"))
    if environ.get("AI_NATIVE_ANSWER_PROVIDER") == "gemini":
        key = environ.get("GEMINI_API_KEY", "").strip()
        if not key:
            raise ValueError("Set GEMINI_API_KEY when AI_NATIVE_ANSWER_PROVIDER is gemini.")
        return OpenAIChatModel(GEMINI_OPENAI_BASE_URL, environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite"),
                               api_key=key, timeout=timeout, disable_thinking=False, external=True)
    base_url = local_model_url(environ)
    if not base_url:
        return None
    return OpenAIChatModel(base_url, environ.get("AI_MODEL_ID", "local-his"),
                           api_key=environ.get("AI_MODEL_API_KEY") or None, timeout=timeout)


def from_environment() -> FastAPI:
    catalog_path = os.environ.get("AI_NATIVE_WORKFLOW_CATALOG")
    db_path = os.environ.get("AI_WORKSPACE_DB_PATH") or str(Path(__file__).resolve().parents[1] / "state" / "his-workspace.sqlite3")
    agent_model = agent_model_from_environment(os.environ)
    return create_app(
        int(os.environ["AI_NATIVE_HIS_PORT"]),
        int(os.environ["AI_NATIVE_FRONTEND_PORT"]),
        os.environ.get("GEMINI_API_KEY"),
        os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite"),
        frontend_host=os.environ.get("AI_NATIVE_FRONTEND_HOST", "localhost"),
        workflow_catalog=WorkflowCatalog(Path(catalog_path)) if catalog_path else None,
        model_concurrency=int(os.environ.get("AI_NATIVE_MODEL_CONCURRENCY", "1")),
        model_queue_size=int(os.environ.get("AI_NATIVE_MODEL_QUEUE", "8")),
        model_queue_wait=float(os.environ.get("AI_NATIVE_MODEL_QUEUE_WAIT", "45")),
        answer_provider=os.environ.get("AI_NATIVE_ANSWER_PROVIDER", "private"),
        workspace_db_path=db_path,
        agent_model=agent_model,
        local_model_url=local_model_url(os.environ),
        local_model_id=os.environ.get("AI_MODEL_ID", "local-his"),
        model_timeout=float(os.environ.get("AI_AGENT_MODEL_TIMEOUT", "60")),
        speech=speech_from_environment(),
        speech_hi=hindi_from_environment(),
        translator=translation_from_environment(),
    )
