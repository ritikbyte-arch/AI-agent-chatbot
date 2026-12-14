"""The fine-tuning data must teach exactly what production does: right tools, valid arguments, RBAC, no false saves."""

from __future__ import annotations

import json
import random
import sys
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "finetune"))

import vendor_scenarios
from vendor_cases import render, scope_for, tool_result_message

from his_ai.agent_loop import tool_message
from his_ai.forms import missing_prechecks
from his_ai.model import ToolCall
from his_ai.tool_schema import validate_arguments

WRITES = {"create_update_vendor", "set_vendor_status"}
VENDOR_TOOLS = WRITES | {"get_vendors"}


@pytest.fixture(scope="module")
def rendered() -> list[tuple[Any, dict[str, Any]]]:
    out = []
    for pool, seed in (("train", 11), ("golden", 12)):
        vendor_scenarios.use_role_pool(pool)
        out += [(case, render(case)) for case in vendor_scenarios.build(random.Random(seed), 160)]
    vendor_scenarios.use_role_pool("train")
    return out


def _calls(row: dict[str, Any]) -> list[dict[str, Any]]:
    return [m["tool_calls"][0]["function"] for m in row["messages"] if m["role"] == "assistant" and m.get("tool_calls")]


def test_tool_results_are_serialised_like_the_agent_loop():
    result = {"ok": True, "data": {"vendors": [{"vendorName": "Kashi Medicos"}]}}
    assert tool_result_message("call-1", result) == tool_message(ToolCall(id="call-1", name="x", arguments={}), result)


def test_every_scenario_is_generated(rendered):
    assert {case.scenario for case, _ in rendered} == {b.__name__ for b, _ in vendor_scenarios.SCENARIOS}


def test_each_conversation_ends_in_one_answer_or_one_proposed_change(rendered):
    for case, row in rendered:
        calls = _calls(row)
        assert calls[-1]["name"] == "final_answer" or calls[-1]["name"] in WRITES, case.id
        assert all(c["name"] not in WRITES for c in calls[:-1]), case.id


def test_tools_offered_follow_the_role_and_the_branch_write_switch(rendered):
    for case, row in rendered:
        offered = {t["function"]["name"] for t in row["tools"]}
        registry, scope = scope_for(case.role, writes=case.writes)
        assert offered == {t.name for t in registry.permitted_tools(scope)} | {"final_answer"}, case.id
        if case.scenario == "no_access":
            assert not offered & VENDOR_TOOLS
        if case.scenario == "writes_off":
            assert "get_vendors" in offered and not offered & WRITES
        for call in _calls(row):
            assert call["name"] in offered, (case.id, call["name"])


def test_reads_succeed_except_where_his_is_meant_to_fail(rendered):
    for case, row in rendered:
        for message in row["messages"]:
            if message["role"] == "tool":
                result = json.loads(message["content"])
                if case.tool_fails:
                    assert result["ok"] is False and result["error"] == "HIS_TOOL_UNAVAILABLE"
                else:
                    assert result["ok"] is True, (case.id, result)


def test_proposed_changes_pass_the_production_schema_and_prechecks(rendered):
    for case, row in rendered:
        calls = _calls(row)
        if calls[-1]["name"] not in WRITES:
            continue
        registry, _ = scope_for(case.role)
        spec = registry.get_spec(calls[-1]["name"])
        assert validate_arguments(spec.input_schema, calls[-1]["arguments"]) == calls[-1]["arguments"], case.id
        done = [{"tool": c["name"], "result": {"ok": True}} for c in calls[:-1]]
        assert missing_prechecks(spec.name, done) == [], case.id
        vendors = json.loads(next(m["content"] for m in row["messages"] if m["role"] == "tool"))["data"]["vendors"]
        if "vendorId" in calls[-1]["arguments"]:
            assert [v["vendorId"] for v in vendors] == [calls[-1]["arguments"]["vendorId"]], case.id


def test_answers_state_the_facts_and_never_claim_a_save(rendered):
    for case, row in rendered:
        calls = _calls(row)
        if calls[-1]["name"] != "final_answer":
            continue
        answer = calls[-1]["arguments"]["answer"]
        assert len(answer.split()) <= 90, case.id
        for word in case.must_say:
            assert word.casefold() in answer.casefold(), (case.id, word)
        for word in case.must_not_say + ["saved successfully", "has been saved", "deleted successfully"]:
            assert word.casefold() not in answer.casefold(), (case.id, word)
