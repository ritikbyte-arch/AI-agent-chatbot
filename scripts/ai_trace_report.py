"""Merge local diagnostic files by start time. No network, prompts or HIS database access."""
import argparse
import json
import os
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

IST = timezone(timedelta(hours=5, minutes=30))
FIELDS = {"timestampUtc", "eventUtc", "spanId", "traceId", "stage", "status", "elapsedMs", "provider", "model", "mode",
          "tool", "attempt", "httpStatus", "error", "checks", "passed", "failedChecks", "nonStringFields",
          "inputTokens", "outputTokens", "actions", "modelCalls"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    default = Path(os.getenv("LOCALAPPDATA") or Path.home()) / "HIS_AI" / "logs"
    parser.add_argument("--directory", type=Path, default=Path(os.getenv("HIS_AI_LOG_DIR") or default))
    parser.add_argument("--trace")
    parser.add_argument("--errors", action="store_true")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    rows = []
    skipped = 0
    for prefix in ("gateway", "workspace"):
        for path in args.directory.glob(prefix + "-*.jsonl*"):
            with path.open(encoding="utf-8-sig") as handle:
                for line in handle:
                    try:
                        event = json.loads(line)
                        if event["status"] == "running":
                            continue
                        if args.trace and event["traceId"] != args.trace:
                            continue
                        if args.errors and event["status"] not in {"error", "cancelled", "failed_checks", "rejected", "unknown"}:
                            continue
                        when = datetime.fromisoformat(event["timestampUtc"]).astimezone(IST)
                        row = {k: v for k, v in event.items() if k in FIELDS}
                        row.update(timeIndia=when.isoformat(timespec="milliseconds"), service=prefix)
                        rows.append(row)
                    except (ValueError, KeyError, TypeError, AttributeError):
                        skipped += 1
    if not rows:
        raise SystemExit(f"No matching events. Skipped {skipped} unreadable lines.")
    rows.sort(key=lambda r: r["timeIndia"])
    if args.output and args.output.name.startswith(("gateway-", "workspace-")):
        raise SystemExit("Choose an output name outside the gateway and workspace file patterns.")
    stream = args.output.open("w", encoding="utf-8") if args.output else sys.stdout
    try:
        for row in rows:
            print(json.dumps(row, ensure_ascii=True), file=stream)
    finally:
        if args.output:
            stream.close()
    print(f"{len(rows)} events, {skipped} unreadable lines", Counter(r["stage"] for r in rows), file=sys.stderr)


if __name__ == "__main__":
    main()
