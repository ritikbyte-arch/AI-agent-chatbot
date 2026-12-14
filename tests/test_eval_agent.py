"""The Phase 0 evaluation runner (scripts/eval_agent.py): case files, scoring and a short end-to-end run."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from scripts.eval_agent import (
    CASES_FILE,
    HELDOUT_FILE,
    Case,
    ProbeModel,
    build_app,
    load_cases,
    observe,
    percentile,
    run_cases,
    score,
    summarize,
)


def _case(expect, **extra):
    return Case(id="x", cat="c", q="q", expect=expect, **extra)


def test_shipped_case_files_are_valid_unique_and_synthetic():
    dev, held = load_cases(CASES_FILE), load_cases(HELDOUT_FILE)
    assert len(dev) + len(held) >= 450
    assert not {c.id for c in dev} & {c.id for c in held}
    text = CASES_FILE.read_text(encoding="utf-8") + HELDOUT_FILE.read_text(encoding="utf-8")
    assert "rrb" not in text.casefold()  # no real vendor names; synthetic vendors only


def test_a_bad_case_line_is_rejected(tmp_path: Path):
    bad = tmp_path / "cases.jsonl"
    bad.write_text(json.dumps({"id": "a", "cat": "c", "q": "q", "expect": {"outcome": "explode"}}), encoding="utf-8")
    with pytest.raises(ValueError):
        load_cases(bad)
    bad.write_text(json.dumps({"id": "a", "cat": "c", "q": "q", "expect": {"outcom": "reply"}}), encoding="utf-8")
    with pytest.raises(ValueError):
        load_cases(bad)


def test_observe_reads_what_the_user_experiences():
    fill = observe({"uiActions": [{"type": "navigate", "route": "vendor-master"},
                                  {"type": "fill_fields", "fields": {"PinCode": "221405"}}],
                    "toolsUsed": ["get_vendors"], "approvalPreview": {"deferred": True}},
                   model_calls=0, latency_ms=5)
    assert (fill.outcome, fill.route, fill.fields) == ("fill", "vendor-master", {"PinCode": "221405"})
    row = observe({"uiActions": [{"type": "fill_row", "item": "Dolo 650", "values": {"QTY": "50"}}]},
                  model_calls=1, latency_ms=5)
    assert row.fields == {"row:dolo 650": "50"}
    assert observe({"approvalPreview": {"summary": "x"}}, model_calls=0, latency_ms=1).outcome == "approval"
    assert observe({"outcome": "denied", "answer": "x"}, model_calls=0, latency_ms=1).outcome == "refuse"
    assert observe({"answer": "Vendor Master is not in your menu."}, model_calls=0, latency_ms=1).outcome == "refuse"
    assert observe({"answer": "Which vendor do you mean?"}, model_calls=0, latency_ms=1).outcome == "ask"
    form = observe({"taskState": {"targetRoute": "patient-registration"}}, model_calls=1, latency_ms=1)
    assert (form.outcome, form.route) == ("form", "patient-registration")


def test_score_checks_only_what_the_case_states():
    seen = observe({"uiActions": [{"type": "navigate", "route": "vendor-master"},
                                  {"type": "fill_fields", "fields": {"PinCode": "221405"}}]},
                   model_calls=0, latency_ms=1)
    ok = score(_case({"outcome": "fill", "route": "vendor-master", "fields": {"Pincode": "221405"}, "path": "code",
                      "tool": "none", "no_tool": "get_vendors"}), seen)
    assert ok == {"outcome": True, "route": True, "fields": True, "path": True, "tool": True, "no_tool": True}
    bad = score(_case({"fields": {"Pincode": "221406"}, "path": "model", "outcome": ["data", "navigate"]}), seen)
    assert bad == {"fields": False, "path": False, "outcome": False}
    reply_ok = score(_case({"outcome": "reply"}), observe({"answer": "Shall I?"}, model_calls=0, latency_ms=1))
    assert reply_ok == {"outcome": True}
    assert score(_case({"outcome": "reply"}), observe({}, model_calls=0, latency_ms=1, status=503)) == {"status": False}


def test_percentile_and_summary():
    assert percentile([], 95) == 0.0
    assert percentile([1, 2, 3, 4, 100], 50) == 3
    assert percentile([1, 2, 3, 4, 100], 99) == 100


def test_a_short_probe_run_measures_code_paths_without_a_model_answer():
    model = ProbeModel()
    cases = [c for c in load_cases(CASES_FILE) if c.id in {"st-01", "nv-01", "vv-01", "ve-01", "po-01", "rf-03"}]
    with TestClient(build_app(model, concurrency=1, queue_size=8, queue_wait=45, timeout=60)) as client:
        results = run_cases(client, model, cases)
    failed = {r.case.id: (r.checks, r.seen.outcome, r.seen.answer[:80]) for r in results if not r.passed}
    assert not failed, failed
    summary = summarize(results)
    assert summary["passed_pct"] == 100.0 and summary["answered_by_code_pct"] == 100.0
    assert summary["errors_pct"] == 0.0
