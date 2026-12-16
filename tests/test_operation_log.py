import asyncio
import json
from pathlib import Path

import pytest

from his_ai import operation_log as ops
from his_ai.providers import ProviderError


@pytest.fixture
def logs(tmp_path, monkeypatch):
    monkeypatch.setenv("HIS_AI_LOG_DIR", str(tmp_path))
    monkeypatch.setattr(ops, "_sink", None)
    yield tmp_path
    if ops._sink:
        ops._sink.close()


def records(directory: Path, live=False):
    rows = [json.loads(s) for path in directory.glob("*.jsonl") for s in path.read_text().splitlines()]
    return rows if live else [row for row in rows if row["status"] != "running"]


def test_running_is_visible_before_completion(logs):
    with ops.operation("workspace.turn"):
        ops.select_provider("gemini", "fixture")
        with ops.operation("model.chat"):
            start = records(logs, live=True)[-1]
            assert (start["status"], start["mode"]) == ("running", "cloud")
        end = records(logs)[0]
        assert end["spanId"] == start["spanId"]
        assert end["eventUtc"] >= start["eventUtc"]
        assert end["status"] == "ok"
    assert len(records(logs, live=True)) == 4


def test_concurrent_turns_keep_separate_models_and_ids(logs):
    async def turn(provider):
        with ops.operation("workspace.turn"):
            ops.select_provider(provider, "fixture")
            await asyncio.sleep(0)
            with ops.operation("model.queued_generation"):
                await asyncio.sleep(0)

    async def run():
        await asyncio.gather(turn("gemini"), turn("local"))

    asyncio.run(run())
    rows = records(logs)
    assert len(rows) == 4
    assert len({r["traceId"] for r in rows}) == 2
    for provider, mode in [("gemini", "cloud"), ("local", "local")]:
        pair = [r for r in rows if r["provider"] == provider]
        assert pair[0]["traceId"] == pair[1]["traceId"]
        assert pair[1]["modelCalls"] == 1
        assert all(r["mode"] == mode and r["elapsedMs"] >= 0 and r["timestampUtc"].endswith("+00:00") for r in pair)


def test_configured_cloud_provider_is_not_reported_as_a_model_call_on_code_path(logs):
    with ops.operation("workspace.turn"):
        ops.select_provider("gemini", "fixture")
        with ops.operation("computation.calculate"):
            pass
    assert all(r["mode"] == "code" and not r.get("modelCalls") for r in records(logs))


def test_errors_do_not_record_messages_or_secrets(logs):
    with pytest.raises(ValueError):
        with ops.operation("tool.read"):
            ops.select_provider("gemini", "AIzaPRIVATE")
            raise ValueError("private@example.test Bearer TOKEN")
    with pytest.raises(ProviderError):
        with ops.operation("vendor.evaluation"):
            raise ProviderError(429, "RATE_LIMITED")
    rows = records(logs)
    assert [r["error"] for r in rows] == ["ValueError", "RATE_LIMITED"]
    assert all(r["status"] == "error" for r in rows)
    assert all(s not in str(rows) for s in ["PRIVATE", "private@example.test", "TOKEN"])


def test_local_evaluator_timeout_never_reports_a_cloud_call(logs, monkeypatch):
    from his_ai import vendor_evaluation as probe
    import subprocess

    def timeout(*args, **kwargs):
        raise subprocess.TimeoutExpired("dotnet", 15)

    monkeypatch.setattr(probe, "_DLL", Path(__file__))
    monkeypatch.setattr(probe.subprocess, "run", timeout)
    with pytest.raises(ProviderError):
        with ops.operation("vendor.evaluation"):
            ops.select_provider("gemini", "fixture")
            probe._probe()
    assert records(logs)[0]["error"] == "VENDOR_PROBE_TIMEOUT"
    assert records(logs)[0]["mode"] == "code"


def test_log_failure_does_not_replace_business_result(logs, monkeypatch):
    file = logs / "blocking-file"
    file.touch()
    monkeypatch.setenv("HIS_AI_LOG_DIR", str(file))
    with ops.operation("tool.read") as row:
        row["httpStatus"] = 200
    assert row["status"] == "ok"


def test_rotating_log_keeps_readable_events(logs):
    with ops.operation("first"):
        pass
    ops._sink.maxBytes = 1
    with ops.operation("second"):
        pass
    assert json.loads(next(logs.glob("*.jsonl.1")).read_text())["status"] == "running"
    assert json.loads(next(logs.glob("*.jsonl.2")).read_text().splitlines()[-1])["stage"] == "first"
    assert records(logs)[0]["stage"] == "second"
