"""Hindi golden set: the same agent decisions in Hindi as in English (owner decision 2026-12-10).

Every case in fixtures/native/hindi-golden.json is a synthetic Hindi question paired with an English golden case
(`twin`). The Hindi question goes through the real translation server (his_ai/translation.py, IndicTrans2 on
loopback) and the English result is scored with the twin's expectations by the normal golden harness. On top of the
English thresholds, every number, e-mail and Latin-script term in the Hindi question must reach the agent unchanged.

    .venv\\Scripts\\python.exe -m his_ai.knowledge.hindi_golden            (needs Start-TranslationModel.ps1 running)
"""

import argparse
import asyncio
import hashlib
import json
import os
import re
import sys
import time
from collections.abc import Awaitable, Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

from ..translation import TranslationUnavailable, Translator, normalize_digits
from .golden import (
    DEFAULT_CASES,
    DEFAULT_THRESHOLDS,
    CaseError,
    GoldenHarness,
    evaluate,
    load_cases,
)

HINDI_CASES = Path(__file__).resolve().parents[2] / "fixtures" / "native" / "hindi-golden.json"
DEFAULT_URL = "http://127.0.0.1:18084"
# Values that must survive translation untouched: numbers, e-mails and Latin-script words (GSTIN, UHID, Write Off).
_VALUE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+|\d+(?:[.,]\d+)?%?|[A-Za-z][A-Za-z0-9]*(?:\s+[A-Za-z][A-Za-z0-9]*)*")

Translate = Callable[[str], Awaitable[str]]


def load_hindi_cases(path: Path, twins: dict[str, Any]) -> list[dict[str, str]]:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise CaseError(f"cannot read {path}: {exc}") from exc
    if not isinstance(raw, list) or not raw:
        raise CaseError("the Hindi case file must be a non-empty JSON list")
    seen: set[str] = set()
    for item in raw:
        cid = item.get("id") if isinstance(item, dict) else None
        if not cid or cid in seen:
            raise CaseError(f"missing or duplicate case id: {cid!r}")
        if item.get("twin") not in twins:
            raise CaseError(f"{cid}: twin must name an English golden case")
        if not isinstance(item.get("question"), str) or not item["question"].strip():
            raise CaseError(f"{cid}: question is required")
        seen.add(cid)
    return raw


def preserved_values(hindi: str, english: str) -> list[str]:
    """Values from the Hindi question that are missing from its English translation."""
    return [v for v in _VALUE.findall(normalize_digits(hindi)) if v not in english]


async def translate_all(hindi_cases: list[dict[str, str]], translate: Translate) -> tuple[dict[str, str], list[float]]:
    translated, seconds = {}, []
    for item in hindi_cases:
        started = time.perf_counter()
        translated[item["id"]] = await translate(item["question"])
        seconds.append(time.perf_counter() - started)
    return translated, seconds


def run(hindi_cases: list[dict[str, str]], twins: dict[str, Any], translate: Translate,
        harness: GoldenHarness | None = None) -> dict[str, Any]:
    """Translates every case, then scores outside the event loop (the golden harness runs its own)."""
    translated, seconds = asyncio.run(translate_all(hindi_cases, translate))
    golden, lost = [], []
    for item in hindi_cases:
        english = translated[item["id"]]
        if missing := preserved_values(item["question"], english):
            lost.append({"id": item["id"], "missing": missing, "english": english})
        golden.append(replace(twins[item["twin"]], id=item["id"], question=english))
    report = evaluate(golden, DEFAULT_THRESHOLDS, harness)
    # evaluate() groups by the case language; every case here ran in English after translation.
    report["metrics"] = {"hi": report["metrics"].get("en", {})}
    report["failed_thresholds"] = [f.replace("en:", "hi:") for f in report["failed_thresholds"]
                                   if not f.startswith("hinglish:")]
    report["values"] = {"preserved": len(hindi_cases) - len(lost), "total": len(hindi_cases), "lost": lost}
    if lost:
        report["failed_thresholds"].append("hi:values")
    report["passed"] = not report["failed_thresholds"]
    report["suite"] = "golden-agent-decisions-hindi"
    report["translation_seconds"] = {"mean": round(sum(seconds) / len(seconds), 3), "max": round(max(seconds), 3)}
    for failure in report["failures"]:
        failure["english"] = translated.get(failure["id"])
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Score Hindi questions against their English golden twins.")
    parser.add_argument("--cases", type=Path, default=HINDI_CASES)
    parser.add_argument("--url", default=os.environ.get("AI_TRANSLATION_URL") or DEFAULT_URL)
    args = parser.parse_args(argv)
    try:
        twins = {c.id: c for c in load_cases(DEFAULT_CASES)}
        cases = load_hindi_cases(args.cases, twins)
    except CaseError as exc:
        print(f"hindi golden: {exc}", file=sys.stderr)
        return 2
    translator = Translator(args.url)
    try:
        report = run(cases, twins, translator.to_english)
    except TranslationUnavailable:
        print("hindi golden: the translation server is not running (scripts\\Start-TranslationModel.ps1)",
              file=sys.stderr)
        return 2
    report["suite_sha256"] = hashlib.sha256(args.cases.read_bytes()).hexdigest()
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
