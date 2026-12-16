"""Watch HIS AI writers on this computer. Start at the end and follow new files and rotations."""
import argparse
import json
import logging
import os
import sys
import time
from datetime import datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path

if __package__:
    from .ai_trace_report import FIELDS, IST
else:
    from ai_trace_report import FIELDS, IST


class Watcher:
    def __init__(self, directories):
        self.directories = set(directories)
        self.positions = {}
        self.scan(initial=True)

    def scan(self, initial=False):
        rows = []
        for root in self.directories:
            if not root.is_dir():
                continue
            for prefix in ("gateway", "workspace"):
                for path in root.glob(prefix + "-*.jsonl*"):
                    try:
                        stat = path.stat()
                        key = (root, stat.st_dev, stat.st_ino)
                        if initial:
                            self.positions[key] = stat.st_size
                            continue
                        offset = self.positions.get(key, 0)
                        if stat.st_size < offset:
                            self.positions[key] = offset = 0
                        if offset == stat.st_size:
                            continue
                        with path.open("rb") as f:
                            if os.fstat(f.fileno()).st_ino != stat.st_ino:
                                continue
                            f.seek(offset)
                            while line := f.readline():
                                if not line.endswith(b"\n"):
                                    break
                                self.positions[key] = f.tell()
                                try:
                                    event = json.loads(line)
                                    when = datetime.fromisoformat(event.get("eventUtc") or event["timestampUtc"])
                                    row = {k: v for k, v in event.items() if k in FIELDS}
                                    row.update(timeIndia=when.astimezone(IST).isoformat(timespec="milliseconds"),
                                               service=prefix)
                                    if all(k in row for k in ("traceId", "stage", "status", "elapsedMs")):
                                        rows.append(row)
                                except (ValueError, KeyError, TypeError, AttributeError):
                                    print("Skipped an invalid event", file=sys.stderr)
                    except OSError:
                        continue  # Retry after a writer releases or rotates this file.
        return sorted(rows, key=lambda r: r["timeIndia"])


def display(row):
    elapsed = "..." if row["status"] == "running" else f'{row["elapsedMs"]} ms'
    detail = " ".join(str(row[k]) for k in ("tool", "model", "httpStatus", "error", "failedChecks")
                      if row.get(k) and row[k] not in ("none", "unknown"))
    line = (f'{row["timeIndia"][11:23]}  {row["traceId"][:8]}  {row["status"]:<14} '
            f'{elapsed:>12}  {row.get("mode", "code"):<7} {row["stage"]}  {detail}')
    print("".join(c for c in line if c.isprintable()), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, action="append")
    parser.add_argument("--errors", action="store_true")
    args = parser.parse_args()
    folder = Path(__file__).resolve().parents[1] / ".verification" / "phase3"
    folder.mkdir(exist_ok=True, parents=True)
    default = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "HIS_AI" / "logs"
    roots = args.directory or [Path(os.environ.get("HIS_AI_LOG_DIR") or default), folder / "manual", folder / "logs"]
    watcher = Watcher(roots)
    output = folder / "his-ai-live.jsonl"
    print("HIS AI   |   LIVE   |   India time   |   Ctrl+C to stop", flush=True)
    print("Watching", *roots, sep="\n  ")
    print("Writing", output, flush=True)
    print("Time          Request   Status              Duration  Mode    Operation", flush=True)
    sink = RotatingFileHandler(output, maxBytes=5_000_000, backupCount=4, encoding="utf-8")
    try:
        while True:
            for row in watcher.scan():
                sink.emit(logging.LogRecord("live", logging.INFO, "", 0, json.dumps(row), (), None))
                if not args.errors or row["status"] in {"error", "failed_checks", "cancelled", "unknown", "rejected"}:
                    display(row)
            time.sleep(0.25)
    except KeyboardInterrupt:
        pass
    finally:
        sink.close()


if __name__ == "__main__":
    main()
