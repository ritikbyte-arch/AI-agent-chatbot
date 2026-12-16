"""Operational timings only. Never serialize requests, provider bodies, exceptions or tool arguments."""
import asyncio
import json
import logging
import os
import re
import threading
import time
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import UTC, datetime
from functools import wraps
from logging.handlers import RotatingFileHandler
from pathlib import Path
from uuid import uuid4

import httpx

_trace = ContextVar("his_operation_trace", default=None)
_provider = ContextVar("his_operation_provider", default=("none", "none"))
_turn = ContextVar("his_operation_turn", default=None)
_lock = threading.Lock()
_sink = None
_warned = False


def select_provider(provider, model):
    name = provider if provider in {"gemini", "groq", "anthropic", "local", "openai"} else "none"
    label = model if re.fullmatch(r"[\w./:-]{1,128}", model or "") and not model.startswith(("AIza", "sk-", "gsk_")) else "unknown"
    _provider.set((name, label))


def _write(row):
    global _sink, _warned
    try:
        root = Path(os.environ.get("HIS_AI_LOG_DIR") or Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "HIS_AI" / "logs")
        path = root.resolve() / f"workspace-{os.getpid()}.jsonl"
        with _lock:
            if _sink is None or Path(_sink.baseFilename) != path:
                if _sink:
                    _sink.close()
                path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                _sink = RotatingFileHandler(path, maxBytes=5_000_000, backupCount=4, encoding="utf-8")
            _sink.emit(logging.LogRecord("his.operations", logging.INFO, "", 0, json.dumps(row), (), None))
    except (ValueError, OSError, RuntimeError):
        if not _warned:
            logging.getLogger(__name__).warning("HIS operations log unavailable")
            _warned = True


@contextmanager
def operation(stage, *, tool=None):
    root = _trace.get() is None
    if root:
        token = _trace.set(uuid4().hex)
        source = _provider.set(("none", "none"))
    start = time.perf_counter()
    row = {"timestampUtc": datetime.now(UTC).isoformat(timespec="milliseconds"),
           "traceId": _trace.get(), "spanId": uuid4().hex, "stage": stage, "status": "ok"}
    if root:
        turn_token = _turn.set(row)
    if stage.startswith("model.") and _turn.get() is not None:
        summary = _turn.get()
        summary["modelCalls"] = summary.get("modelCalls", 0) + 1
    if tool:
        row["tool"] = tool
    provider, model = _provider.get()
    mode = "local" if provider == "local" else "cloud" if provider != "none" else "code"
    _write(dict(row, status="running", elapsedMs=0, eventUtc=row["timestampUtc"], provider=provider,
                model=model, mode=mode if stage.startswith("model.") else "code"))
    try:
        yield row
    except BaseException as exc:
        row["status"] = "cancelled" if isinstance(exc, asyncio.CancelledError) else "error"
        row["error"] = type(exc).__name__
        if isinstance(exc, httpx.HTTPStatusError):
            row["httpStatus"] = exc.response.status_code
        code = getattr(exc, "code", None)
        if code in ("API_KEY_REQUIRED", "INVALID_API_KEY", "PROVIDER_TIMEOUT", "RATE_LIMITED",
                    "PROVIDER_INVALID_RESPONSE", "VENDOR_PROBE_UNAVAILABLE", "VENDOR_PROBE_TIMEOUT", "PROVIDER_UNREACHABLE",
                    "PROVIDER_UNAVAILABLE", "MODEL_NOT_FOUND", "PROVIDER_REJECTED_REQUEST"):
            row["error"] = code
        raise
    finally:
        provider, model = _provider.get()
        mode = "local" if provider == "local" else "code" if provider == "none" else "cloud"
        if stage.startswith(("tool.", "computation.", "approval.", "fixture.")) or (
                stage in ("workspace.turn", "vendor.evaluation", "calculator.evaluation") and not row.get("modelCalls")):
            mode = "code"
        row.update(elapsedMs=round((time.perf_counter()-start)*1000, 2), provider=provider, model=model, mode=mode,
                   eventUtc=datetime.now(UTC).isoformat(timespec="milliseconds"))
        if root:
            _turn.reset(turn_token)
            _trace.reset(token)
            _provider.reset(source)
        _write(row)


def timed(stage):
    def decorate(fn):
        @wraps(fn)
        async def run(*args, **kwargs):
            with operation(stage) as row:
                result = await fn(*args, **kwargs)
                status = result[0] if isinstance(result, tuple) and result else getattr(result, "status_code", None)
                if isinstance(status, int):
                    row["httpStatus"] = status
                    if status >= 400 or status == 202:
                        row["status"] = "unknown" if status == 202 else "error"
                return result
        return run
    return decorate
