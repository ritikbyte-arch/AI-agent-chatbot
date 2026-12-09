"""Golden evaluation of the agent's deterministic decisions, scored on every release.

Each case is a staff question with what the agent must do. The harness runs the real graph steps
(``route_node``, ``retrieve_node`` and the deterministic tool choice) against the shipped knowledge, with no
model and no HIS server, so the same build always gets the same score.

Checks, each scored only when the case asks for it:

* ``intent``    - the intent the router picks (knowledge, live_data, write_proposal, ...).
* ``route``     - the expected screen guide (or one of a list of equally correct ones) is the top retrieved guide
                  (``route_at_1``) or in the top 3 (``route_at_3``).
* ``tool``      - the live tool the agent calls without a model, or ``null`` for none.
* ``refuse``    - screens named in the question that are outside the user's menu are detected, so the agent
                  refuses instead of explaining them; retrieved guides never come from outside the menu.
* ``redact``    - text that must not survive patient-data masking before a cloud model sees it.

Run: ``python -m his_ai.knowledge.golden --cases fixtures/native/golden-set.json``. Exit code 0 when every
metric meets its threshold in every language, 1 when one misses, 2 for a bad case file.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from ..enterprise_agent import _try_deterministic_tool_call, retrieve_node, route_node
from ..his_adapter import HisPlatformAdapter, MenuPage, ResolvedScope
from ..mcp_tools import EnterpriseMcpRegistry
from ..phi import redact_text
from .hybrid_rag import PlatformHybridRAG

DEFAULT_CASES = Path(__file__).resolve().parents[2] / "fixtures" / "native" / "golden-set.json"
LANGUAGES = ("en", "hinglish")
METRICS = ("intent", "route_at_1", "route_at_3", "tool", "refuse", "redact")
DEFAULT_THRESHOLDS = {"intent": 0.9, "route_at_1": 0.8, "route_at_3": 0.9, "tool": 0.9, "refuse": 1.0, "redact": 1.0}
_EXPECT_KEYS = {"intent", "route", "tool", "refuse", "redact"}


class CaseError(ValueError):
    """The case file is malformed; the run is refused rather than scored."""


@dataclass(frozen=True)
class GoldenCase:
    id: str
    language: str
    question: str
    expect: dict[str, Any]
    menu: tuple[str, ...] | None = None  # None = every known screen
    history: tuple[str, ...] = ()
    current_route: str | None = None


@dataclass
class Score:
    matched: int = 0
    total: int = 0

    def add(self, ok: bool) -> None:
        self.total += 1
        self.matched += int(ok)

    @property
    def rate(self) -> float:
        return self.matched / self.total if self.total else 1.0


@dataclass
class CaseResult:
    id: str
    language: str
    checks: dict[str, bool] = field(default_factory=dict)
    observed: dict[str, Any] = field(default_factory=dict)


def load_cases(path: Path) -> list[GoldenCase]:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise CaseError(f"cannot read {path}: {exc}") from exc
    if not isinstance(raw, list) or not raw:
        raise CaseError("the case file must be a non-empty JSON list")
    cases: list[GoldenCase] = []
    seen: set[str] = set()
    for item in raw:
        if not isinstance(item, dict):
            raise CaseError("every case must be an object")
        cid = str(item.get("id") or "")
        expect = item.get("expect")
        if not cid or cid in seen:
            raise CaseError(f"missing or duplicate case id: {cid!r}")
        if item.get("language") not in LANGUAGES:
            raise CaseError(f"{cid}: language must be one of {LANGUAGES}")
        if not isinstance(item.get("question"), str) or not item["question"].strip():
            raise CaseError(f"{cid}: question is required")
        if not isinstance(expect, dict) or not expect or set(expect) - _EXPECT_KEYS:
            raise CaseError(f"{cid}: expect must use only {sorted(_EXPECT_KEYS)}")
        seen.add(cid)
        menu = item.get("menu")
        cases.append(GoldenCase(
            id=cid, language=item["language"], question=item["question"], expect=expect,
            menu=tuple(menu) if isinstance(menu, list) else None,
            history=tuple(item.get("history") or ()), current_route=item.get("current_route"),
        ))
    return cases


class _RecordingTools:
    """Passes tool selection to the real registry but records live calls instead of reaching HIS."""

    def __init__(self, registry: EnterpriseMcpRegistry):
        self._registry = registry
        self.calls: list[str] = []

    def __getattr__(self, name: str) -> Any:
        return getattr(self._registry, name)

    async def execute_read_or_calc(self, tool_name: str, arguments: dict[str, Any], scope: ResolvedScope) -> dict[str, Any]:
        self.calls.append(tool_name)
        return {"ok": True, "data": {}}


class GoldenHarness:
    def __init__(self, rag: PlatformHybridRAG | None = None):
        self.rag = rag or PlatformHybridRAG()
        # The adapter is never called: live calls are recorded by _RecordingTools.
        self.registry = EnterpriseMcpRegistry(HisPlatformAdapter(0), rag=self.rag)
        self.known_routes = dict(self.rag._all_routes)

    def _scope(self, case: GoldenCase) -> ResolvedScope:
        routes = case.menu if case.menu is not None else tuple(self.known_routes)
        return ResolvedScope(branch_id=1, role_id=1, token="", authorized_routes={
            r: MenuPage(r, self.known_routes.get(r, r.replace("-", " ").title())) for r in routes})

    def run_case(self, case: GoldenCase) -> CaseResult:
        scope = self._scope(case)
        tools = _RecordingTools(self.registry)
        runtime = SimpleNamespace(context=SimpleNamespace(rag=self.rag, mcp=tools))
        history = [{"role": "user", "content": q} for q in case.history]
        state: dict[str, Any] = {"question": case.question, "scope": scope, "current_route": case.current_route,
                                 "language": case.language, "history": history, "published": None}
        state |= route_node(state, runtime)  # type: ignore[arg-type]
        state |= retrieve_node(state, runtime)  # type: ignore[arg-type]
        asyncio.run(_try_deterministic_tool_call(state, runtime.context))  # type: ignore[arg-type]

        routes = [h.chunk.route for h in state["rag_hits"]]
        result = CaseResult(case.id, case.language, observed={
            "intent": state["intent"], "routes": routes[:3], "tool": tools.calls[0] if tools.calls else None,
            "unauthorized": state["unauthorized_routes"]})
        expect = case.expect
        if "intent" in expect:
            result.checks["intent"] = state["intent"] == expect["intent"]
        if "route" in expect:
            # A list names screens that are equally correct (duplicate screens, or two screens that both do the job).
            accepted = {expect["route"]} if isinstance(expect["route"], str) else set(expect["route"])
            result.checks["route_at_1"] = bool(routes[:1]) and routes[0] in accepted
            result.checks["route_at_3"] = bool(accepted & set(routes[:3]))
        if "tool" in expect:
            result.checks["tool"] = (tools.calls[0] if tools.calls else None) == expect["tool"]
        if "refuse" in expect:
            outside = [r for r in routes if r not in scope.authorized_routes and r in self.known_routes]
            result.checks["refuse"] = set(expect["refuse"]) <= set(state["unauthorized_routes"]) and not outside
        if "redact" in expect:
            masked = redact_text(case.question)
            result.observed["masked"] = masked
            result.checks["redact"] = not any(secret in masked for secret in expect["redact"])
        return result


def evaluate(cases: list[GoldenCase], thresholds: dict[str, float], harness: GoldenHarness | None = None) -> dict[str, Any]:
    harness = harness or GoldenHarness()
    results = [harness.run_case(c) for c in cases]
    metrics: dict[str, dict[str, Score]] = {lang: {m: Score() for m in METRICS} for lang in ("all", *LANGUAGES)}
    for res in results:
        for name, ok in res.checks.items():
            metrics["all"][name].add(ok)
            metrics[res.language][name].add(ok)
    failed = [f"{lang}:{m}" for lang in LANGUAGES for m in METRICS
              if metrics[lang][m].total and metrics[lang][m].rate < thresholds[m]]
    for lang in LANGUAGES:
        if not any(metrics[lang][m].total for m in METRICS):
            failed.append(f"{lang}:coverage")
    return {
        "suite": "golden-agent-decisions",
        "passed": not failed,
        "failed_thresholds": failed,
        "thresholds": thresholds,
        "metrics": {lang: {m: {"matched": s.matched, "total": s.total} for m, s in by.items() if s.total}
                    for lang, by in metrics.items()},
        "failures": [{"id": r.id, "failed": [k for k, ok in r.checks.items() if not ok], "observed": r.observed}
                     for r in results if not all(r.checks.values())],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Score the agent's deterministic decisions against the golden set.")
    parser.add_argument("--cases", type=Path, default=DEFAULT_CASES)
    for name, value in DEFAULT_THRESHOLDS.items():
        parser.add_argument(f"--min-{name.replace('_', '-')}", type=float, default=value, dest=name)
    args = parser.parse_args(argv)
    try:
        cases = load_cases(args.cases)
    except CaseError as exc:
        print(f"golden: {exc}", file=sys.stderr)
        return 2
    harness = GoldenHarness()
    report = evaluate(cases, {m: getattr(args, m) for m in METRICS}, harness)
    # Pin the scores to the exact case file and knowledge build they were measured on.
    report["suite_sha256"] = hashlib.sha256(args.cases.read_bytes()).hexdigest()
    report["knowledge_sha256"] = hashlib.sha256(harness.rag.knowledge_file.read_bytes()).hexdigest()
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
