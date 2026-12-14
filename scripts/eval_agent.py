"""Phase 0 baseline: how well, how fast and for how many users at once the HIS AI agent works (doc 29 §6.2).

Runs the real chat endpoint in-process (routing, guard desks, knowledge search, tools, sanitizer) against the test
suite's mock HIS, which holds synthetic vendors, items, masters and menus only. No HIS login, no real record and no
patient data is used, so it is safe to run anywhere and the same build always gets the same code-path score.

Two model modes:

* ``probe`` (default) - a stand-in model that only records that it was called. Measures what code handles alone and
  which requests would need the model. Deterministic; runs in seconds.
* ``local``           - the private llama.cpp server (loopback only). Measures the model's real tool choice and speed.

Usage (from HIS_AI_Agent, in the app's venv):

    python scripts/eval_agent.py                                   # accuracy + speed, probe model
    python scripts/eval_agent.py --model local                     # accuracy + speed, local model on :18080
    python scripts/eval_agent.py --model local --load 1,3,5,10     # concurrent users against the local model
    python scripts/eval_agent.py --only ve-03,po-07 --show         # a few cases, with the observed reply

Each case in ``fixtures/eval/agent-cases.jsonl`` says what a correct reply does (not what today's code does):

    {"id": "ve-03", "cat": "vendor_edit", "q": "update the postal code of SRP Group to 221405",
     "expect": {"outcome": "fill", "route": "vendor-master", "fields": {"Pincode": "221405"}, "path": "code"}}

Optional case keys: ``lang`` (en | hinglish), ``role`` (admin | pharmacist), ``on`` (the open screen), ``before``
(earlier questions in the same chat). Expect keys, each scored only when present:

* ``outcome`` - one of, or a list of: refuse, approval, form, fill, training, data, navigate, ask, reply.
* ``route``   - the screen the reply opens, trains on, fills or is about.
* ``tool``    - a live tool that must be used, ``"none"`` for no tool, or a list meaning any of them.
* ``no_tool`` - tools that must not be used (for example a list of users for a role without User Master).
* ``fields``  - values that must be typed into the screen; ``row:<item>`` is a Purchase Order row's quantity.
* ``path``    - ``code`` (answered without the model) or ``model``.
"""

from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
import threading
import time
from collections import defaultdict
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import httpx

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from his_ai.model import ChatTurn, ToolCall

CASES_FILE = ROOT / "fixtures" / "eval" / "agent-cases.jsonl"
HELDOUT_FILE = ROOT / "fixtures" / "eval" / "agent-cases-heldout.jsonl"
OUTCOMES = ("refuse", "approval", "form", "fill", "training", "data", "navigate", "ask", "reply")
EXPECT_KEYS = {"outcome", "route", "tool", "no_tool", "fields", "path"}
CASE_KEYS = {"id", "cat", "q", "lang", "role", "on", "before", "expect", "note"}
LOCAL_MODEL_URL = "http://127.0.0.1:18080/v1"
LOCAL_MODEL_ID = "qwen3-4b-instruct"

# Synthetic roles. "admin" can open the screens the cases are about; "pharmacist" is the narrow role for refusals.
ROLE_HEADERS = {"admin": {"Authorization": "Bearer valid-eval-admin"},
                "pharmacist": {"Authorization": "Bearer valid-pharmacist"}}
ADMIN_MENU = [
    ("Dashboard", "dashboard"), ("Medical Vendor Master", "vendor-master"), ("Purchase Order", "purchase-order"),
    ("Medical Stock Receiving", "stock-receiving"), ("Pharmacy Sale", "medicine-sales"),
    ("Patient Registration", "patient-registration"), ("OPD Appointment", "opd-appointment"),
    ("OPD Billing", "opd-billing"), ("IPD Admission", "ipd-admission"), ("IPD Billing", "ipd-billing"),
    ("User Master", "user-master"), ("User Authorization", "user-authorization"), ("Role Master", "role-master"),
    ("Staff Chat", "staff-chat"), ("Laboratory Help Desk", "laboratory-help-desk"), ("Lab TAT Monitor", "lab-tat-monitor"),
]
PHARMACIST_MENU = [("Dashboard", "dashboard"), ("Stock Receiving", "stock-receiving"), ("Pharmacy Sale", "medicine-sales"),
                   ("Staff Chat", "staff-chat")]

# A reply that says the screen or action is outside the user's role, when the code did not mark it "denied".
_REFUSAL_TEXT = re.compile(
    r"(?:not|n't|no)\b.{0,60}\b(?:menu|role|access|permission|allowed|authori[sz]ed)|"
    r"(?:menu|role)\b.{0,30}\bnahi|access nahi|permission nahi",
    re.IGNORECASE | re.DOTALL,
)


# ---------------------------------------------------------------- cases

@dataclass(frozen=True)
class Case:
    id: str
    cat: str
    q: str
    expect: dict[str, Any]
    lang: str = "en"
    role: str = "admin"
    on: str = "dashboard"
    before: tuple[str, ...] = ()


def load_cases(path: Path = CASES_FILE) -> list[Case]:
    cases: list[Case] = []
    seen: set[str] = set()
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip() or line.lstrip().startswith("//"):
            continue
        raw = json.loads(line)
        problems = sorted(set(raw) - CASE_KEYS) + sorted(set(raw.get("expect") or {}) - EXPECT_KEYS)
        outcome = (raw.get("expect") or {}).get("outcome")
        bad_outcome = [o for o in ([outcome] if isinstance(outcome, str) else outcome or []) if o not in OUTCOMES]
        if problems or bad_outcome or not raw.get("expect") or raw.get("id") in seen \
                or raw.get("role", "admin") not in ROLE_HEADERS or raw.get("lang", "en") not in ("en", "hinglish", "hi"):
            raise ValueError(f"{path.name} line {number}: invalid case {raw.get('id')!r} {problems or bad_outcome}")
        seen.add(raw["id"])
        cases.append(Case(id=raw["id"], cat=raw["cat"], q=raw["q"], expect=raw["expect"], lang=raw.get("lang", "en"),
                          role=raw.get("role", "admin"), on=raw.get("on", "dashboard"),
                          before=tuple(raw.get("before") or ())))
    return cases


# ---------------------------------------------------------------- observing a reply

@dataclass
class Observed:
    outcome: str
    route: str | None
    routes: list[str]
    tools: list[str]
    fields: dict[str, str]
    model_calls: int
    answer: str
    latency_ms: float
    status: int = 200


def _norm(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value)).strip().casefold()


def observe(body: dict[str, Any], *, model_calls: int, latency_ms: float, status: int = 200) -> Observed:
    """Reduce a chat reply to what the user experiences: what happened, on which screen, with which values."""
    actions = body.get("uiActions") or []
    fields: dict[str, str] = {}
    for action in actions:
        if action.get("type") == "fill_fields":
            fields.update({str(k): str(v) for k, v in (action.get("fields") or {}).items()})
        elif action.get("type") == "fill_row":
            fields[f"row:{_norm(action.get('item'))}"] = str((action.get("values") or {}).get("QTY", ""))
    navigate = next((a.get("route") for a in actions if a.get("type") == "navigate"), None)
    approval = body.get("approvalPreview")
    answer = str(body.get("answer") or "")
    tools = list(body.get("toolsUsed") or [])
    if body.get("outcome") == "denied" or (not actions and not tools and not approval and _REFUSAL_TEXT.search(answer)):
        outcome = "refuse"
    elif approval and not approval.get("deferred"):
        outcome = "approval"
    elif body.get("taskState"):
        outcome = "form"
    elif fields:
        outcome = "fill"
    elif body.get("trainingRoute") or body.get("trainingHub"):
        outcome = "training"
    elif tools:
        outcome = "data"
    elif navigate:
        outcome = "navigate"
    elif "?" in answer:
        outcome = "ask"
    else:
        outcome = "reply"
    citation_routes = [str(c.get("route")) for c in body.get("citations") or [] if isinstance(c, dict) and c.get("route")]
    raw_task = body.get("taskState")
    task: dict[str, Any] = raw_task if isinstance(raw_task, dict) else {}
    task_route = task.get("targetRoute") or task.get("route")
    primary = navigate or body.get("trainingRoute") or task_route
    routes = [r for r in (primary, *(body.get("suggestedRoutes") or []), *citation_routes) if r]
    return Observed(outcome=outcome, route=primary, routes=list(dict.fromkeys(routes)), tools=tools, fields=fields,
                    model_calls=model_calls, answer=answer, latency_ms=latency_ms, status=status)


def _as_list(value: Any) -> list[Any]:
    return list(value) if isinstance(value, (list, tuple)) else [value]


def score(case: Case, seen: Observed) -> dict[str, bool]:
    """One pass/fail per expectation the case states."""
    exp = case.expect
    checks: dict[str, bool] = {}
    if seen.status != 200:
        return {"status": False}
    if "outcome" in exp:
        wanted = _as_list(exp["outcome"])
        # "ask" is a reply that asks back; a case that accepts a reply also accepts one that ends with a question.
        checks["outcome"] = seen.outcome in wanted or (seen.outcome == "ask" and "reply" in wanted)
    if "route" in exp:
        wanted_routes = _as_list(exp["route"])
        exact = seen.outcome in ("navigate", "fill", "training", "form")
        checks["route"] = (seen.route in wanted_routes) if exact else any(r in seen.routes for r in wanted_routes)
    if "tool" in exp:
        wanted_tools = _as_list(exp["tool"])
        checks["tool"] = not seen.tools if wanted_tools == ["none"] else any(t in seen.tools for t in wanted_tools)
    if "no_tool" in exp:
        checks["no_tool"] = not set(_as_list(exp["no_tool"])) & set(seen.tools)
    if "fields" in exp:
        got = {_norm(k): _norm(v) for k, v in seen.fields.items()}
        checks["fields"] = all(got.get(_norm(k)) == _norm(v) for k, v in exp["fields"].items())
    if "path" in exp:
        checks["path"] = (seen.model_calls > 0) == (exp["path"] == "model")
    return checks


# ---------------------------------------------------------------- models

class ProbeModel:
    """Stands in for the model: records each call and answers with a marker, so code-only coverage is measurable."""

    supports_streaming = False

    def __init__(self) -> None:
        self.calls = 0

    async def chat(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]], **_: Any) -> ChatTurn:
        self.calls += 1
        return ChatTurn(content="", tool_calls=(ToolCall(id="probe-1", name="final_answer",
                                                         arguments={"answer": "[model answer]", "follow_ups": []}),))

    async def generate(self, text: str) -> str:
        self.calls += 1
        return '{"action": "final_answer", "answer": "[model answer]", "follow_ups": []}'


class CountingChatModel:
    """Wraps the real local model and counts calls (thread-safe: the load test sends from several threads).

    Without ``extract_json``, so the agent runs as before Phase 1 (``--no-intent``, the A/B baseline).
    """

    supports_streaming = False

    def __init__(self, inner: Any) -> None:
        self.inner = inner
        self.calls = 0
        self._lock = threading.Lock()

    def _count(self) -> None:
        with self._lock:
            self.calls += 1

    async def chat(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]], **kwargs: Any) -> ChatTurn:
        self._count()
        return await self.inner.chat(messages, tools)

    async def generate(self, text: str) -> str:
        self._count()
        return await self.inner.generate(text)



class CountingModel(CountingChatModel):
    """The same, plus the Phase 1 intent call."""

    async def extract_json(self, messages: list[dict[str, Any]], schema: dict[str, Any], *,
                           max_tokens: int = 160) -> str:
        self._count()
        return str(await self.inner.extract_json(messages, schema, max_tokens=max_tokens))


class DownModel(ProbeModel):
    """A model server that is unreachable: every answer must come from the code's safe fallback."""

    async def chat(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]], **_: Any) -> ChatTurn:
        self.calls += 1
        raise httpx.ConnectError("model server down (simulated)")

    async def generate(self, text: str) -> str:
        self.calls += 1
        raise httpx.ConnectError("model server down (simulated)")


def build_model(kind: str, url: str, model_id: str, timeout: float, *, intent: bool = True) -> Any:
    if kind == "probe":
        return ProbeModel()
    if kind == "down":
        return DownModel()
    from his_ai.model import OpenAIChatModel

    host = httpx.URL(url).host
    if host not in ("127.0.0.1", "localhost", "::1"):
        raise SystemExit("The local model must be on loopback (patient data never leaves this machine).")
    inner = OpenAIChatModel(url, model_id, timeout=timeout)
    return CountingModel(inner) if intent else CountingChatModel(inner)


# ---------------------------------------------------------------- the app under test

def build_transport() -> httpx.MockTransport:
    """The test suite's mock HIS plus the synthetic vendor list; nothing here reaches a real HIS."""
    from tests.test_enterprise_agent import build_his_mock
    from tests.test_vendor_tools import _vendor_handler

    def menu(items: list[tuple[str, str]]) -> list[dict[str, Any]]:
        return [{"tabId": 1 + i // 4, "subMenuName": title, "url": f"/{route}"} for i, (title, route) in enumerate(items)]

    base = build_his_mock(token_routes={ROLE_HEADERS["admin"]["Authorization"]: menu(ADMIN_MENU),
                                        ROLE_HEADERS["pharmacist"]["Authorization"]: menu(PHARMACIST_MENU)})
    vendor = _vendor_handler([])  # the eval never confirms a write, so nothing is saved even in the mock

    def handler(request: httpx.Request) -> httpx.Response:
        return vendor(request) or base.handle_request(request)

    return httpx.MockTransport(handler)


def build_app(model: Any, *, concurrency: int, queue_size: int, queue_wait: float, timeout: float,
              translator_url: str | None = None) -> Any:
    from his_ai.native_workspace import create_app
    from his_ai.translation import Translator

    translator = Translator(translator_url) if translator_url else None
    return create_app(5257, 5173, None, "gemini-3.5-flash-lite", transport=build_transport(), agent_model=model,
                      model_concurrency=concurrency, model_queue_size=queue_size, model_queue_wait=queue_wait,
                      model_timeout=timeout, translator=translator)


def ask(client: Any, case: Case, model: Any, conversation_id: str | None = None) -> tuple[Observed, str | None]:
    body = {"branchId": 1, "roleId": 5101, "query": case.q, "contextRoute": case.on, "language": case.lang}
    if conversation_id:
        body["conversationId"] = conversation_id
    before = model.calls
    started = time.perf_counter()
    res = client.post("/internal/workspace/chat", headers=ROLE_HEADERS[case.role], json=body)
    elapsed = (time.perf_counter() - started) * 1000
    data = res.json() if res.headers.get("content-type", "").startswith("application/json") else {}
    seen = observe(data, model_calls=model.calls - before, latency_ms=elapsed, status=res.status_code)
    return seen, data.get("conversationId")


# ---------------------------------------------------------------- accuracy + speed

@dataclass
class CaseResult:
    case: Case
    seen: Observed
    checks: dict[str, bool]

    @property
    def passed(self) -> bool:
        return bool(self.checks) and all(self.checks.values())


def run_cases(client: Any, model: Any, cases: Iterable[Case], *, progress: bool = False) -> list[CaseResult]:
    results: list[CaseResult] = []
    for case in cases:
        conversation: str | None = None
        for earlier in case.before:  # the earlier turns of the same chat; not scored
            _, conversation = ask(client, Case(case.id, case.cat, earlier, {}, case.lang, case.role, case.on),
                                  model, conversation)
        seen, _ = ask(client, case, model, conversation)
        results.append(CaseResult(case, seen, score(case, seen)))
        if progress:  # one line per case as it finishes, so a long run can be watched and is never all-or-nothing
            r = results[-1]
            print(json.dumps({"n": len(results), "id": case.id, "cat": case.cat, "passed": r.passed,
                              "failed": [k for k, ok in r.checks.items() if not ok], "outcome": seen.outcome, "fields": seen.fields,
                              "ms": seen.latency_ms, "model_calls": seen.model_calls}), flush=True)
    return results


def percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    rank = max(0, min(len(ordered) - 1, round(pct / 100 * (len(ordered) - 1))))
    return ordered[rank]


def summarize(results: list[CaseResult]) -> dict[str, Any]:
    def rate(items: list[CaseResult]) -> float:
        return round(100 * sum(r.passed for r in items) / len(items), 1) if items else 0.0

    by_cat: dict[str, list[CaseResult]] = defaultdict(list)
    by_lang: dict[str, list[CaseResult]] = defaultdict(list)
    check_totals: dict[str, list[bool]] = defaultdict(list)
    for r in results:
        by_cat[r.case.cat].append(r)
        by_lang[r.case.lang].append(r)
        for name, ok in r.checks.items():
            check_totals[name].append(ok)
    latencies = [r.seen.latency_ms for r in results]
    calls = [r.seen.model_calls for r in results]
    return {
        "cases": len(results),
        "errors_pct": round(100 * sum(r.seen.status != 200 for r in results) / len(results), 1) if results else 0,
        "model_calls_per_request": {"mean": round(statistics.mean(calls), 2) if calls else 0, "max": max(calls, default=0)},
        "first_request_ms": round(results[0].seen.latency_ms) if results else 0,
        "passed_pct": rate(results),
        "answered_by_code_pct": round(100 * sum(r.seen.model_calls == 0 for r in results) / len(results), 1) if results else 0,
        "latency_ms": {"p50": round(percentile(latencies, 50)), "p95": round(percentile(latencies, 95)),
                       "p99": round(percentile(latencies, 99)), "max": round(max(latencies, default=0))},
        "by_check": {k: round(100 * sum(v) / len(v), 1) for k, v in sorted(check_totals.items())},
        "by_language": {k: {"cases": len(v), "passed_pct": rate(v)} for k, v in sorted(by_lang.items())},
        "by_category": {
            k: {"cases": len(v), "passed_pct": rate(v),
                "by_code_pct": round(100 * sum(r.seen.model_calls == 0 for r in v) / len(v), 1),
                "p50_ms": round(percentile([r.seen.latency_ms for r in v], 50)),
                "p95_ms": round(percentile([r.seen.latency_ms for r in v], 95))}
            for k, v in sorted(by_cat.items())
        },
    }


def time_rag(cases: list[Case]) -> dict[str, float]:
    """Knowledge search on its own (the retrieve step), for every case question, with the admin menu."""
    from his_ai.knowledge.hybrid_rag import PlatformHybridRAG

    rag = PlatformHybridRAG()
    routes = {route for _, route in ADMIN_MENU}
    rag.search("warm up", authorized_routes=routes)
    times = []
    for case in cases:
        started = time.perf_counter()
        rag.search(case.q, authorized_routes=routes, top_k=5)
        times.append((time.perf_counter() - started) * 1000)
    return {"p50": round(percentile(times, 50), 1), "p95": round(percentile(times, 95), 1),
            "max": round(max(times, default=0), 1)}


# ---------------------------------------------------------------- raw model speed

BENCH_QUESTIONS = (  # each becomes the agent's real prompt (system rules, context, knowledge, tool list)
    "why does a GRN stay in draft after I add items?",
    "which medicines are expiring in the next 30 days?",
    "how many beds are free?",
    "what should I check before approving a purchase order?",
)


class RecordingModel(ProbeModel):
    """Captures the exact messages and tools the agent would send to the model."""

    def __init__(self) -> None:
        super().__init__()
        self.prompts: list[tuple[list[dict[str, Any]], list[dict[str, Any]]]] = []

    async def chat(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]], **kwargs: Any) -> ChatTurn:
        self.prompts.append((json.loads(json.dumps(messages)), tools))
        return await super().chat(messages, tools)


def model_memory_mib() -> float | None:
    """Working set of the llama.cpp server process(es), from tasklist (Windows); None when not found."""
    import subprocess

    try:
        out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq llama-server.exe", "/FO", "CSV", "/NH"],
                             check=False, capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    total = 0.0
    for line in out.splitlines():
        parts = [x.strip('"') for x in line.split('","')]
        if len(parts) >= 5 and parts[0].lower().startswith("llama-server"):
            total += float(re.sub(r"[^0-9]", "", parts[4]) or 0) / 1024
    return round(total) if total else None


def bench_model(url: str, model_id: str, repeats: int = 2) -> dict[str, Any]:
    """Time to first token, prompt processing and generation speed for the agent's real prompts (streamed)."""
    from fastapi.testclient import TestClient

    recorder = RecordingModel()
    with TestClient(build_app(recorder, concurrency=1, queue_size=8, queue_wait=45, timeout=60)) as client:
        for q in BENCH_QUESTIONS:
            ask(client, Case("bench", "bench", q, {}), recorder)
    rows = []
    endpoint = url.rstrip("/") + "/chat/completions"
    with httpx.Client(timeout=120) as http:
        for attempt in range(repeats):
            for q, (messages, tools) in zip(BENCH_QUESTIONS, recorder.prompts, strict=False):
                body = {"model": model_id, "messages": messages, "tools": tools, "stream": True,
                        "max_tokens": 400, "temperature": 0.2}
                started = time.perf_counter()
                first = None
                timings: dict[str, Any] = {}
                with http.stream("POST", endpoint, json=body) as res:
                    res.raise_for_status()
                    for line in res.iter_lines():
                        if not line.startswith("data:") or line.strip() == "data: [DONE]":
                            continue
                        chunk = json.loads(line[5:])
                        delta = (chunk.get("choices") or [{}])[0].get("delta") or {}
                        if first is None and (delta.get("content") or delta.get("tool_calls")):
                            first = time.perf_counter()
                        timings = chunk.get("timings") or timings
                total = time.perf_counter() - started
                rows.append({"question": q, "run": "cold" if attempt == 0 else "warm",
                             "prompt_tokens": timings.get("prompt_n"),
                             "cached_tokens": timings.get("cache_n"),
                             "prompt_ms": round(timings.get("prompt_ms", 0)),
                             "ttft_ms": round(((first or time.perf_counter()) - started) * 1000),
                             "gen_tokens": timings.get("predicted_n"),
                             "tokens_per_s": round(timings.get("predicted_per_second", 0), 1),
                             "total_ms": round(total * 1000)})
    return {"rows": rows, "memory_mib": model_memory_mib()}


# ---------------------------------------------------------------- concurrent users

LOAD_QUESTIONS = (  # free-form questions that reach the model, the part that limits concurrency
    "why does a GRN stay in draft after I add items?",
    "what should I check before approving a purchase order?",
    "explain credit days on the vendor screen in simple words",
    "how is the OPD bill different from the IPD bill?",
    "which medicines are expiring in the next 30 days?",
    "what happens if a vendor is marked inactive?",
    # Phase 1 path: read into intent, then a code desk (2026-12-12).
    "SRP Group ka pin code ab 221405 hai, theek kar do",
    "SRP Group moved, their postal code is 221010 now",
)


def run_load(client: Any, model: Any, levels: list[int], rounds: int) -> list[dict[str, Any]]:
    report = []
    for users in levels:
        latencies: list[float] = []
        statuses: dict[int, int] = defaultdict(int)
        started = time.perf_counter()
        for round_no in range(rounds):
            batch = [Case(f"load-{users}-{round_no}-{i}", "load", LOAD_QUESTIONS[(round_no * users + i) % len(LOAD_QUESTIONS)],
                          {}) for i in range(users)]
            with ThreadPoolExecutor(max_workers=users) as pool:
                for seen, _ in pool.map(lambda c: ask(client, c, model), batch):
                    latencies.append(seen.latency_ms)
                    statuses[seen.status] += 1
        wall = time.perf_counter() - started
        ok = statuses.get(200, 0)
        report.append({"users": users, "requests": users * rounds, "ok": ok,
                       "busy_503": statuses.get(503, 0), "other_errors": sum(v for k, v in statuses.items() if k not in (200, 503)),
                       "p50_ms": round(percentile(latencies, 50)), "p95_ms": round(percentile(latencies, 95)),
                       "max_ms": round(max(latencies, default=0)),
                       "answers_per_min": round(60 * ok / wall, 1) if wall else 0})
    return report


# ---------------------------------------------------------------- CLI

def _print_summary(summary: dict[str, Any], failures: list[CaseResult], show: bool) -> None:
    lat = summary["latency_ms"]
    print(f"\nCases {summary['cases']} | passed {summary['passed_pct']}% | answered by code "
          f"{summary['answered_by_code_pct']}% | errors {summary['errors_pct']}% | model calls/request "
          f"{summary['model_calls_per_request']['mean']} (max {summary['model_calls_per_request']['max']})")
    print(f"Latency p50 {lat['p50']} ms, p95 {lat['p95']} ms, p99 {lat['p99']} ms, max {lat['max']} ms, "
          f"first (cold) {summary['first_request_ms']} ms")
    print("By check:    " + ", ".join(f"{k} {v}%" for k, v in summary["by_check"].items()))
    print("By language: " + ", ".join(f"{k} {v['passed_pct']}% ({v['cases']})" for k, v in summary["by_language"].items()))
    print(f"\n{'category':<22}{'cases':>6}{'passed':>9}{'by code':>9}{'p50 ms':>8}{'p95 ms':>8}")
    for name, row in summary["by_category"].items():
        print(f"{name:<22}{row['cases']:>6}{row['passed_pct']:>8}%{row['by_code_pct']:>8}%{row['p50_ms']:>8}{row['p95_ms']:>8}")
    if failures:
        print(f"\nFailed ({len(failures)}):")
        for r in failures:
            bad = ",".join(k for k, ok in r.checks.items() if not ok)
            print(f"  {r.case.id:<8} [{bad}] {r.case.q[:70]!r} -> {r.seen.outcome} {r.seen.route or ''} "
                  f"tools={r.seen.tools} fields={r.seen.fields} model_calls={r.seen.model_calls}")
            if show:
                print(f"           answer: {r.seen.answer[:200]!r}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--cases", type=Path, help="a case file (default: the set chosen by --set)")
    parser.add_argument("--set", choices=("dev", "heldout", "all"), default="dev")
    parser.add_argument("--model", choices=("probe", "local", "down"), default="probe")
    parser.add_argument("--translator", help="loopback translation server for Hindi cases, e.g. http://127.0.0.1:18084")
    parser.add_argument("--rag-timing", action="store_true", help="also time knowledge search alone for every case")
    parser.add_argument("--model-url", default=LOCAL_MODEL_URL)
    parser.add_argument("--model-id", default=LOCAL_MODEL_ID)
    parser.add_argument("--timeout", type=float, default=60.0)
    parser.add_argument("--only", default="", help="comma-separated case ids or categories")
    parser.add_argument("--show", action="store_true", help="print the answer text of failed cases")
    parser.add_argument("--load", default="", help="concurrent user levels, e.g. 1,3,5,10 (skips the accuracy run)")
    parser.add_argument("--rounds", type=int, default=2)
    parser.add_argument("--concurrency", type=int, default=1, help="model slots, as AI_MODEL_CONCURRENCY")
    parser.add_argument("--queue-size", type=int, default=8)
    parser.add_argument("--queue-wait", type=float, default=45.0)
    parser.add_argument("--model-bench", action="store_true", help="raw model speed on the agent's real prompts")
    parser.add_argument("--out", type=Path, help="write the full JSON report here")
    parser.add_argument("--no-intent", action="store_true", help="run without the Phase 1 intent call (A/B baseline)")
    parser.add_argument("--progress", action="store_true", help="print one JSON line per finished case")
    args = parser.parse_args(argv)

    from fastapi.testclient import TestClient

    if args.model_bench:
        bench = bench_model(args.model_url, args.model_id)
        print(f"\n{'run':<5}{'prompt tok':>11}{'cached':>8}{'prompt ms':>10}{'TTFT ms':>9}{'gen tok':>8}{'tok/s':>7}"
              f"{'total ms':>10}  question")
        for row in bench["rows"]:
            print(f"{row['run']:<5}{row['prompt_tokens'] or 0:>11}{row['cached_tokens'] or 0:>8}{row['prompt_ms']:>10}"
                  f"{row['ttft_ms']:>9}{row['gen_tokens'] or 0:>8}{row['tokens_per_s']:>7}{row['total_ms']:>10}  "
                  f"{row['question'][:40]}")
        print(f"Model server memory (working set): {bench['memory_mib']} MiB")
        if args.out:
            args.out.write_text(json.dumps({"model_bench": bench}, indent=2), encoding="utf-8")
        return 0

    model = build_model(args.model, args.model_url, args.model_id, args.timeout, intent=not args.no_intent)
    app = build_app(model, concurrency=args.concurrency, queue_size=args.queue_size, queue_wait=args.queue_wait,
                    timeout=args.timeout, translator_url=args.translator)
    report: dict[str, Any] = {"model": args.model, "model_id": args.model_id if args.model == "local" else None,
                              "concurrency": args.concurrency}
    with TestClient(app) as client:
        if args.load:
            levels = [int(x) for x in args.load.split(",") if x.strip()]
            report["load"] = run_load(client, model, levels, args.rounds)
            print(f"\n{'users':>6}{'requests':>10}{'ok':>5}{'busy':>6}{'p50 ms':>9}{'p95 ms':>9}{'max ms':>9}{'per min':>9}")
            for row in report["load"]:
                print(f"{row['users']:>6}{row['requests']:>10}{row['ok']:>5}{row['busy_503']:>6}{row['p50_ms']:>9}"
                      f"{row['p95_ms']:>9}{row['max_ms']:>9}{row['answers_per_min']:>9}")
        else:
            files = [args.cases] if args.cases else {"dev": [CASES_FILE], "heldout": [HELDOUT_FILE],
                                                     "all": [CASES_FILE, HELDOUT_FILE]}[args.set]
            cases = [c for f in files for c in load_cases(f)]
            if not args.translator:
                skipped = [c for c in cases if c.lang == "hi"]
                cases = [c for c in cases if c.lang != "hi"]
                if skipped:
                    print(f"Skipped {len(skipped)} Hindi (Devanagari) cases: no --translator given (not measured).")
                report["skipped_hindi"] = len(skipped)
            if args.rag_timing:
                report["rag_ms"] = time_rag(cases)
                print(f"Knowledge search alone: p50 {report['rag_ms']['p50']} ms, p95 {report['rag_ms']['p95']} ms")
            if args.only:
                wanted = {x.strip() for x in args.only.split(",")}
                cases = [c for c in cases if c.id in wanted or c.cat in wanted]
            results = run_cases(client, model, cases, progress=args.progress)
            summary = summarize(results)
            failures = [r for r in results if not r.passed]
            _print_summary(summary, failures, args.show)
            report["summary"] = summary
            report["failures"] = [{"id": r.case.id, "q": r.case.q, "expect": r.case.expect,
                                   "checks": r.checks, "seen": asdict(r.seen)} for r in failures]
    if args.out:
        args.out.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
