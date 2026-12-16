"""Which model answers: the local private model, or Gemini, OpenAI or Claude with an API key.

Administrators choose the provider and model in the HIS AI admin panel. The choice is stored in the workspace
database and takes effect on the next question, without a restart.

Security:
* API keys are encrypted at rest with AES-GCM; the key is derived from ``AI_WORKSPACE_SECRET`` with HKDF and the
  provider name is bound in as associated data. Without that secret, keys cannot be saved.
* Keys never leave the server: status responses show only the last four characters.
* Cloud base URLs are fixed here, so a key cannot be sent to an arbitrary host. The local model URL comes from
  deployment configuration (``AI_MODEL_BASE_URL`` / ``AI_MODEL_PORT``), never from the browser.
* Cloud providers are external: identifiers are masked before sending, and guided patient workflows stay local.
"""

from __future__ import annotations

import asyncio
import logging
import os
import re
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Literal

import httpx
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from .anthropic_model import ANTHROPIC_BASE_URL, AnthropicChatModel
from .model import GEMINI_OPENAI_BASE_URL, OpenAIChatModel
from .workspace_store import WorkspaceStore

OPENAI_BASE_URL = "https://api.openai.com/v1"
# Groq's OpenAI-compatible API (owner request 2026-12-11).
GROQ_BASE_URL = "https://api.groq.com/openai/v1"
ACTIVE_SETTING = "active_provider"
API_KEY_RE = re.compile(r"[\x21-\x7e]{16,512}")
MODEL_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}")
MAX_LISTED_MODELS = 100
# Model families that cannot chat (embeddings, images, speech, moderation...).
# Groq also lists prompt-guard / safeguard classifiers and Orpheus voices.
_NOT_CHAT = re.compile(r"embed|tts|whisper|dall-e|imagen|image|audio|realtime|transcribe|moderation|aqa|search|veo|"
                       r"guard|orpheus|playai")
# A healthy local model writes one token in well under a second; the extra time covers the llama.cpp router loading a
# model on first use. How long a probe or real-chat result is trusted before the next probe may run.
DEFAULT_PROBE_TIMEOUT = 20.0
DEFAULT_PROBE_INTERVAL = 60.0

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class ProviderInfo:
    id: str
    label: str
    external: bool
    needs_key: bool
    default_model: str | None


PROVIDERS: dict[str, ProviderInfo] = {p.id: p for p in (
    ProviderInfo("local", "Local model (private, on this network)", external=False, needs_key=False, default_model=None),
    ProviderInfo("gemini", "Google Gemini", external=True, needs_key=True, default_model="gemini-3.5-flash-lite"),
    ProviderInfo("openai", "OpenAI (ChatGPT)", external=True, needs_key=True, default_model=None),
    ProviderInfo("anthropic", "Anthropic Claude", external=True, needs_key=True, default_model="claude-sonnet-5-5"),
    ProviderInfo("groq", "Groq (fast cloud: GPT-OSS, Llama, Qwen)", external=True, needs_key=True,
                 default_model="openai/gpt-oss-120b"),
)}


class ProviderError(Exception):
    def __init__(self, status: int, code: str):
        super().__init__(code)
        self.status = status
        self.code = code


@dataclass(frozen=True)
class ActiveModel:
    provider: str
    model_name: str
    client: Any
    external: bool


class GenerationHealth:
    """Whether the local model server can still generate, from probes and from real chats.

    A llama.cpp server can answer ``GET /health`` with ``ok`` while every completion hangs, so only generation counts.
    States: ``unknown`` (not checked yet), ``ok`` and ``degraded`` (with an error code). Logs on every change, so the
    service log names the cause when answers turn slow or fail.
    """

    def __init__(self, clock: Callable[[], float]):
        self._clock = clock
        self.reset()

    def reset(self) -> None:
        self.state = "unknown"
        self.code: str | None = None
        self.source: str | None = None
        self.checked_at: str | None = None
        self._checked: float | None = None

    def record(self, ok: bool, code: str | None, source: str) -> None:
        previous = self.state
        self.state, self.code, self.source = ("ok", None, source) if ok else ("degraded", code, source)
        self._checked = self._clock()
        self.checked_at = datetime.now(UTC).isoformat(timespec="seconds")
        if not ok and previous != "degraded":
            log.warning("The local model failed a generation check (%s, from %s): answers on the private model will "
                        "be slow or fail until the model server is restarted.", code, source)
        elif ok and previous == "degraded":
            log.info("The local model recovered: it generated again (from %s).", source)

    def fresh(self, interval: float) -> bool:
        return self._checked is not None and self._clock() - self._checked < interval

    def snapshot(self) -> dict[str, Any]:
        return {"state": self.state, "code": self.code, "source": self.source, "checkedAt": self.checked_at}


class SecretBox:
    """AES-GCM encryption for stored API keys, bound to the provider name."""

    def __init__(self, secret: str):
        if len(secret) < 32:
            raise ValueError("AI_WORKSPACE_SECRET must be at least 32 characters.")
        key = HKDF(algorithm=hashes.SHA256(), length=32, salt=b"his-ai-workspace",
                   info=b"provider-api-keys-v1").derive(secret.encode())
        self._aead = AESGCM(key)

    def seal(self, provider: str, plaintext: str) -> bytes:
        nonce = os.urandom(12)
        return nonce + self._aead.encrypt(nonce, plaintext.encode(), provider.encode())

    def open(self, provider: str, blob: bytes) -> str:
        try:
            return self._aead.decrypt(blob[:12], blob[12:], provider.encode()).decode()
        except (InvalidTag, ValueError) as exc:
            raise ProviderError(409, "STORED_KEY_UNREADABLE") from exc


def error_code(exc: Exception) -> str:
    """Map a provider failure to a code. Provider error bodies are never relayed (they can echo request data)."""
    if isinstance(exc, httpx.HTTPStatusError):
        status = exc.response.status_code
        if status in (401, 403):
            return "INVALID_API_KEY"
        if status == 404:
            return "MODEL_NOT_FOUND"
        if status == 429:
            return "RATE_LIMITED"
        if status in (400, 422):
            return "PROVIDER_REJECTED_REQUEST"
        return "PROVIDER_UNAVAILABLE"
    if isinstance(exc, (httpx.TimeoutException, TimeoutError)):
        return "PROVIDER_TIMEOUT"
    if isinstance(exc, httpx.HTTPError):
        return "PROVIDER_UNREACHABLE"
    return "PROVIDER_INVALID_RESPONSE"


def generation_failure(exc: Exception) -> str | None:
    """The error code when a failed chat shows the model server cannot generate (timeout, connection, 5xx).

    A 4xx means the request itself was refused (for example a prompt too long), which says nothing about the server.
    """
    if isinstance(exc, httpx.HTTPStatusError):
        return error_code(exc) if exc.response.status_code >= 500 else None
    if isinstance(exc, (httpx.TransportError, TimeoutError)):
        return error_code(exc)
    return None


class ProviderManager:
    def __init__(self, store: WorkspaceStore, *, secret: str | None, local_base_url: str | None,
                 local_model: str, local_api_key: str | None = None, timeout: float = 60.0,
                 default_client: Any = None, env: Mapping[str, str] | None = None,
                 transport: httpx.AsyncBaseTransport | None = None,
                 probe_timeout: float = DEFAULT_PROBE_TIMEOUT, probe_interval: float = DEFAULT_PROBE_INTERVAL,
                 clock: Callable[[], float] = time.monotonic):
        if not 0 < probe_timeout <= 120 or not 0 < probe_interval <= 3600:
            raise ValueError("Invalid local model probe timeout or interval.")
        self.store = store
        self.box = SecretBox(secret) if secret else None
        self.local_base_url = local_base_url
        self.local_model = local_model
        self.local_api_key = local_api_key
        self.timeout = timeout
        self.default_client = default_client
        self.env = env or {}
        self.transport = transport
        self._cached: tuple[tuple[str, str, str], ActiveModel] | None = None
        self.probe_timeout = probe_timeout
        self.probe_interval = probe_interval
        self.local_health = GenerationHealth(clock)
        self._probe_lock = asyncio.Lock()
        self._probe_prompt: tuple[list[dict[str, Any]], list[dict[str, Any]]] | None = None

    # ---------------- local model health ----------------

    def local_probe_due(self) -> bool:
        """True when a probe should run: a local server is configured, no check is fresh and none is running."""
        return (bool(self.local_base_url) and not self._probe_lock.locked()
                and not self.local_health.fresh(self.probe_interval))

    def record_local_outcome(self, ok: bool, code: str | None = None) -> None:
        """Record how a real chat on the local model ended; a success makes a probe unnecessary for a while."""
        self.local_health.record(ok, code, "chat")

    async def probe_local(self) -> dict[str, Any]:
        """Ask the local server for a one-token reply under a hard time limit; cached for ``probe_interval``.

        Callers run it in the background, never on a user's request. Concurrent callers share one probe.
        """
        if not self.local_base_url:
            return self.local_health.snapshot()
        async with self._probe_lock:
            if not self.local_health.fresh(self.probe_interval):
                try:
                    # wait_for bounds the whole exchange; httpx timeouts alone restart on every byte received.
                    # The cached-prefix probe may have to re-read the prefix if the server restarted: allow for it.
                    limit = self.probe_timeout * (3 if self._probe_prompt else 1)
                    await asyncio.wait_for(self._generate_one_token(self.local_base_url), limit)
                except (httpx.HTTPError, TimeoutError, ValueError, KeyError, TypeError) as exc:
                    self.local_health.record(False, error_code(exc), "probe")
                else:
                    self.local_health.record(True, None, "probe")
        return self.local_health.snapshot()

    def set_probe_prompt(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> None:
        """The agent prompt prefix last read into the model's cache. The probe resends it, so checking the model keeps
        that cache instead of replacing it: llama.cpp has one slot here, and a different short prompt evicted the
        agent's ~5,000 cached tokens, costing 20-50 s on the next question (live log 2026-12-10)."""
        self._probe_prompt = (messages, tools)

    async def _generate_one_token(self, base_url: str) -> None:
        model = self._model_name("local", self.store.load_ai_providers().get("local")) or self.local_model
        request: dict[str, Any] = {"model": model, "messages": [{"role": "user", "content": "Reply with OK."}],
                                   "max_tokens": 1, "temperature": 0, "stream": False,
                                   "chat_template_kwargs": {"enable_thinking": False}}
        cached = self._probe_prompt
        if cached:
            request["messages"] = cached[0]
            if cached[1]:
                request.update(tools=cached[1], tool_choice="auto")
        headers = {"Authorization": f"Bearer {self.local_api_key}"} if self.local_api_key else {}
        async with httpx.AsyncClient(transport=self.transport, trust_env=False, follow_redirects=False,
                                     timeout=self.probe_timeout) as client:
            response = await client.post(base_url.rstrip("/") + "/chat/completions", json=request, headers=headers)
            response.raise_for_status()
            choices = response.json().get("choices")
        if not isinstance(choices, list) or not choices:
            raise ValueError("The local model returned no completion.")

    # ---------------- keys and models ----------------

    def _api_key(self, provider: str, saved: Mapping[str, Any] | None) -> tuple[str | None, str | None]:
        """(key, source). A saved key wins; Gemini may also come from GEMINI_API_KEY."""
        if saved and saved.get("key_cipher"):
            if self.box is None:
                raise ProviderError(409, "WORKSPACE_SECRET_REQUIRED")
            return self.box.open(provider, saved["key_cipher"]), "saved"
        if provider == "gemini" and self.env.get("GEMINI_API_KEY", "").strip():
            return self.env["GEMINI_API_KEY"].strip(), "environment"
        return None, None

    def _model_name(self, provider: str, saved: Mapping[str, Any] | None) -> str | None:
        if saved and saved.get("model"):
            return str(saved["model"])
        if provider == "local":
            return self.local_model
        if provider == "gemini" and self.env.get("GEMINI_MODEL"):
            return self.env["GEMINI_MODEL"]
        return PROVIDERS[provider].default_model

    def build(self, provider: str, model: str, api_key: str | None) -> Any:
        if provider == "local":
            if self.local_base_url:
                return OpenAIChatModel(self.local_base_url, model, api_key=self.local_api_key, timeout=self.timeout,
                                       temperature=0.1, transport=self.transport)
            if self.default_client is not None and not getattr(self.default_client, "external", False):
                return self.default_client
            raise ProviderError(409, "LOCAL_MODEL_NOT_CONFIGURED")
        if not api_key:
            raise ProviderError(409, "API_KEY_REQUIRED")
        if provider == "gemini":
            return OpenAIChatModel(GEMINI_OPENAI_BASE_URL, model, api_key=api_key, timeout=self.timeout,
                                   disable_thinking=False, external=True, transport=self.transport)
        if provider == "openai":
            return OpenAIChatModel(OPENAI_BASE_URL, model, api_key=api_key, timeout=self.timeout,
                                   disable_thinking=False, external=True, token_param="max_completion_tokens",
                                   send_temperature=False, transport=self.transport)
        if provider == "anthropic":
            return AnthropicChatModel(api_key, model, timeout=self.timeout, transport=self.transport)
        if provider == "groq":
            # No llama.cpp chat_template_kwargs: Groq rejects unknown request fields.
            # gpt-oss used its whole answer budget thinking (live 2026-12-12); Groq's reasoning_effort shortens it.
            effort: Literal["low"] | None = "low" if "gpt-oss" in model.lower() else None
            return OpenAIChatModel(GROQ_BASE_URL, model, api_key=api_key, timeout=self.timeout,
                                   disable_thinking=False, external=True, transport=self.transport,
                                   reasoning_effort=effort)
        raise ProviderError(400, "UNKNOWN_PROVIDER")

    # ---------------- the model that answers ----------------

    def current(self) -> ActiveModel | None:
        provider = self.store.get_ai_setting(ACTIVE_SETTING)
        if provider in PROVIDERS:
            saved = self.store.load_ai_providers().get(provider)
            try:
                key, _ = self._api_key(provider, saved)
                model = self._model_name(provider, saved)
                if model:
                    signature = (provider, model, str(saved.get("updated_at")) if saved else "")
                    if self._cached and self._cached[0] == signature:
                        return self._cached[1]
                    active = ActiveModel(provider, model, self.build(provider, model, key), PROVIDERS[provider].external)
                    self._cached = (signature, active)
                    return active
            except ProviderError:
                pass  # an unusable saved choice falls back to the deployment default below
        if self.default_client is None:
            return None
        external = bool(getattr(self.default_client, "external", False))
        return ActiveModel("gemini" if external else "local", str(getattr(self.default_client, "model", "")),
                           self.default_client, external)

    # ---------------- admin operations ----------------

    def status(self) -> dict[str, Any]:
        saved_all = self.store.load_ai_providers()
        active = self.current()
        providers = []
        for info in PROVIDERS.values():
            saved = saved_all.get(info.id)
            key_source = "saved" if saved and saved.get("key_cipher") else (
                "environment" if info.id == "gemini" and self.env.get("GEMINI_API_KEY", "").strip() else None)
            providers.append({
                "id": info.id, "label": info.label, "external": info.external, "needsKey": info.needs_key,
                "model": self._model_name(info.id, saved), "defaultModel": info.default_model,
                "keyConfigured": key_source is not None, "keySource": key_source,
                "keyHint": f"••••{saved['key_hint']}" if key_source == "saved" and saved and saved.get("key_hint") else None,
                "available": info.id != "local" or bool(self.local_base_url) or (
                    self.default_client is not None and not getattr(self.default_client, "external", False)),
                # Configured is not the same as working: whether the local server still generates.
                "health": self.local_health.snapshot() if info.id == "local" else None,
            })
        return {
            "active": {"provider": active.provider, "model": active.model_name, "external": active.external} if active else None,
            "providers": providers,
            "secretConfigured": self.box is not None,
        }

    def save(self, provider: str, *, model: str | None, api_key: str | None, clear_key: bool) -> None:
        info = self._info(provider)
        if model is not None and model and not MODEL_RE.fullmatch(model):
            raise ProviderError(400, "INVALID_MODEL_NAME")
        saved = self.store.load_ai_providers().get(provider)
        model_name = model or (saved or {}).get("model") or ""
        if provider == "local" and model_name != ((saved or {}).get("model") or ""):
            self.local_health.reset()  # another local model: the old one's health says nothing about it
        if api_key is not None:
            if not info.needs_key:
                raise ProviderError(400, "API_KEY_NOT_USED")
            if not API_KEY_RE.fullmatch(api_key):
                raise ProviderError(400, "INVALID_API_KEY_FORMAT")
            if self.box is None:
                raise ProviderError(409, "WORKSPACE_SECRET_REQUIRED")
            self.store.save_ai_provider(provider, model_name, self.box.seal(provider, api_key), api_key[-4:],
                                        keep_key=False)
        elif clear_key:
            self.store.save_ai_provider(provider, model_name, None, "", keep_key=False)
        else:
            self.store.save_ai_provider(provider, model_name, None, "", keep_key=True)
        self._cached = None

    def activate(self, provider: str) -> ActiveModel:
        info = self._info(provider)
        saved = self.store.load_ai_providers().get(provider)
        key, _ = self._api_key(provider, saved)
        if info.needs_key and not key:
            raise ProviderError(409, "API_KEY_REQUIRED")
        model = self._model_name(provider, saved)
        if not model:
            raise ProviderError(409, "MODEL_REQUIRED")
        client = self.build(provider, model, key)  # raises when the key or local model is missing
        self.store.set_ai_setting(ACTIVE_SETTING, provider)
        self._cached = None
        return ActiveModel(provider, model, client, PROVIDERS[provider].external)

    def evaluation_client(self, provider: str) -> ActiveModel:
        """Build an isolated candidate. Never mutate the active selection or use fallback."""
        if provider not in ("gemini", "groq", "anthropic"):
            raise ProviderError(400, "UNKNOWN_PROVIDER")
        saved = self.store.load_ai_providers().get(provider)
        key, _ = self._api_key(provider, saved)
        if not key:
            raise ProviderError(409, "API_KEY_REQUIRED")
        model = self._model_name(provider, saved)
        if not model or not MODEL_RE.fullmatch(model):
            raise ProviderError(409, "MODEL_REQUIRED")
        client = self.build(provider, model, key)
        client.max_tokens = 1600
        return ActiveModel(provider, model, client, True)

    async def test(self, provider: str, *, api_key: str | None, model: str | None) -> dict[str, Any]:
        """Check the key by listing models, and the model (if given) with a one-word reply."""
        self._info(provider)
        if api_key is not None and not API_KEY_RE.fullmatch(api_key):
            raise ProviderError(400, "INVALID_API_KEY_FORMAT")
        if model and not MODEL_RE.fullmatch(model):
            raise ProviderError(400, "INVALID_MODEL_NAME")
        saved = self.store.load_ai_providers().get(provider)
        key = api_key if api_key is not None else self._api_key(provider, saved)[0]
        try:
            models = await self.list_models(provider, key)
            model_ok = None
            if model:
                client = self.build(provider, model, key)
                turn = await client.chat([{"role": "user", "content": "Reply with the single word OK."}], [])
                model_ok = bool(turn.content or turn.tool_calls)
        except ProviderError:
            raise
        except (httpx.HTTPError, TimeoutError, ValueError, KeyError, TypeError) as exc:
            return {"ok": False, "code": error_code(exc)}
        return {"ok": True, "models": models, "modelOk": model_ok}

    async def list_models(self, provider: str, api_key: str | None) -> list[str]:
        if provider == "anthropic":
            if not api_key:
                raise ProviderError(409, "API_KEY_REQUIRED")
            names = await AnthropicChatModel(api_key, "list", timeout=self.timeout, base_url=ANTHROPIC_BASE_URL,
                                             transport=self.transport).list_models()
        else:
            if provider == "local":
                if not self.local_base_url:
                    return [self.local_model]
                base, key = self.local_base_url, self.local_api_key
            else:
                if not api_key:
                    raise ProviderError(409, "API_KEY_REQUIRED")
                base = {"gemini": GEMINI_OPENAI_BASE_URL, "groq": GROQ_BASE_URL}.get(provider, OPENAI_BASE_URL)
                key = api_key
            headers = {"Authorization": f"Bearer {key}"} if key else {}
            async with httpx.AsyncClient(transport=self.transport, trust_env=False, follow_redirects=False,
                                         timeout=min(self.timeout, 20)) as client:
                response = await client.get(base.rstrip("/") + "/models", headers=headers)
                response.raise_for_status()
                data = response.json().get("data")
            names = [str(item["id"]).removeprefix("models/") for item in data
                     if isinstance(item, dict) and item.get("id")] if isinstance(data, list) else []
        if provider != "local":
            names = [n for n in names if not _NOT_CHAT.search(n.lower())]
        return sorted({n for n in names if MODEL_RE.fullmatch(n)})[:MAX_LISTED_MODELS]

    @staticmethod
    def _info(provider: str) -> ProviderInfo:
        info = PROVIDERS.get(provider)
        if info is None:
            raise ProviderError(400, "UNKNOWN_PROVIDER")
        return info
