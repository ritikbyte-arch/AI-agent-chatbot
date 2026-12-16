"""Closed Vendor Master probe. Only fixed .NET fixtures can leave this process."""

import asyncio
import json
import os
import subprocess
import time
from pathlib import Path
from typing import Any

import httpx

from .providers import ProviderError, ProviderManager, error_code
from .operation_log import operation, select_provider

_ROOT = Path(__file__).resolve().parents[2] / "HIS.AI" / "tests" / "HIS.AI.Evaluation"
_DLL = _ROOT / "bin" / "Debug" / "net10.0" / "HIS.AI.Evaluation.dll"


def _probe(data: str = "") -> list[str]:
    if not _DLL.is_file():
        raise ProviderError(503, "VENDOR_PROBE_UNAVAILABLE")
    env = {k: v for k, v in os.environ.items() if k.upper() in
           {"PATH", "SYSTEMROOT", "TEMP", "TMP", "DOTNET_ROOT", "USERPROFILE", "HOME"}}
    try:
        result = subprocess.run(["dotnet", str(_DLL), "--vendor-probe"], input=data, encoding="utf-8",
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=15, env=env,
                                cwd=_ROOT, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), check=True)
    except subprocess.TimeoutExpired:
        raise ProviderError(503, "VENDOR_PROBE_TIMEOUT") from None
    except (OSError, subprocess.SubprocessError):
        raise ProviderError(503, "VENDOR_PROBE_UNAVAILABLE") from None
    return result.stdout.splitlines()


async def evaluate_vendor(manager: ProviderManager, provider: str) -> dict[str, Any]:
    with operation("vendor.evaluation") as row:
        select_provider(provider, "")
        result = await _evaluate(manager, provider)
        row["checks"] = len(result["checks"])
        row["passed"] = sum(c["passed"] is True for c in result["checks"])
        if row["passed"] != row["checks"]:
            row["status"] = "failed_checks"
            row["failedChecks"] = [c["name"] for c in result["checks"] if not c["passed"]]
        return result


async def _evaluate(manager: ProviderManager, provider: str) -> dict[str, Any]:
    candidate = manager.evaluation_client(provider)
    select_provider(provider, candidate.model_name)
    start = time.monotonic()
    try:
        async with asyncio.timeout(40):
            with operation("fixture.build"):
                prompt, = await asyncio.to_thread(_probe)
            fixture = json.loads(prompt)
            if set(fixture) != {"system", "user"} or len(prompt.encode()) > 12000:
                raise ProviderError(503, "VENDOR_PROBE_UNAVAILABLE")
            with operation("model.chat"):
                turn = await candidate.client.chat(
                    [{"role": role, "content": fixture[role]} for role in ("system", "user")], [])
            if turn.tool_calls or not turn.content or len(turn.content) > 16000:
                raise ProviderError(502, "PROVIDER_INVALID_RESPONSE")
            raw = turn.content.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()
            items = json.loads(raw)
            if not isinstance(items, list):
                raise ProviderError(502, "PROVIDER_INVALID_RESPONSE")
            # Preserve duplicate keys for the .NET validator. No raw answer is returned to the browser.
            with operation("computation.validate") as validation:
                validation["nonStringFields"] = sum(
                    not isinstance(value, str) for item in items if isinstance(item, dict)
                    and isinstance(item.get("fields"), dict) for value in item["fields"].values())
                echo, score = await asyncio.to_thread(_probe, raw.replace("\r", " ").replace("\n", " "))
            if echo != prompt:
                raise ProviderError(503, "VENDOR_PROBE_UNAVAILABLE")
            checks = json.loads(score)
    except (httpx.HTTPError, TimeoutError, ValueError, KeyError, TypeError) as exc:
        raise ProviderError(502, error_code(exc)) from None
    return {"provider": provider, "model": candidate.model_name, "checks": checks,
            "elapsedMs": round((time.monotonic() - start) * 1000)}
