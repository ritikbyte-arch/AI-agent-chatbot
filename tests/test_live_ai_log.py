import json
from scripts.live_ai_log import Watcher


def test_follow_new_writer_partial_lines_rotation_and_truncation(tmp_path):
    path = tmp_path / "gateway-1.jsonl"
    def event(status):
        return json.dumps(dict(traceId="a", stage="tool.read", elapsedMs=0, status=status,
                               timestampUtc="2026-12-15T10:00:00+00:00", secret="private"))
    path.write_text(event("old") + "\n")
    watcher = Watcher([tmp_path])
    assert not watcher.scan()
    with path.open("a") as f:
        f.write(event("running"))
    assert not watcher.scan()
    with path.open("a") as f:
        f.write("\n")
    rows = watcher.scan()
    assert [r["status"] for r in rows] == ["running"]
    assert "secret" not in rows[0]
    assert "15:30:00" in rows[0]["timeIndia"]
    path.rename(tmp_path / "gateway-1.jsonl.1")
    path.write_text(event("ok") + "\n")
    assert [r["status"] for r in watcher.scan()] == ["ok"]
    path.write_text("")
    watcher.scan()
    path.write_text(event("error") + "\n")
    assert [r["status"] for r in watcher.scan()] == ["error"]
    assert not watcher.scan()
