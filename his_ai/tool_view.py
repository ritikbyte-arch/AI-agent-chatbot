"""The compact form of a tool result that the model reads.

Several tools return raw HIS rows: every column, audit fields and nulls. They used to be serialised and cut at
6,000 characters, which cost about 18 s of prompt reading per tool call on the Arc iGPU and could drop rows or leave
half a record (2026-12-10). The model now gets complete JSON that fits ``MODEL_VIEW_CHARS``:

* empty values (None, "", {}) and technical columns are left out; 0, False and [] stay (they are facts);
* midnight timestamps become dates, long text is shortened;
* lists show their first rows plus a ``<name>Note`` such as "first 10 of 25 shown"; if the JSON is still too long,
  fewer rows are shown.

Only the model's view changes. The full result still drives approvals, the UI and the deterministic answers.
"""

from __future__ import annotations

import json
import re
from typing import Any

MODEL_VIEW_CHARS = 3500  # about 1,100 tokens, about 10 s of reading at 115 tokens/s
MAX_ROWS_FOR_MODEL = 10
MAX_TEXT_FOR_MODEL = 240
_MIN_ROWS = 1

# Last-edit stamps, soft-delete and concurrency markers, client machine details: not needed to answer staff questions.
# "created by/on" stays: on a purchase order it can be the only answer to "who raised it, and when?".
_AUDIT_KEY = re.compile(
    r"^(?:modified|updated|lastmodified|lastupdated|deleted)(?:by|on|date|at|user|userid|byid|byname|time|datetime)?$"
    r"|^(?:isdeleted|rowversion|timestamp|ipaddress|macaddress|systemname|hostname|machinename)$", re.IGNORECASE)
_MIDNIGHT = re.compile(r"^(\d{4}-\d{2}-\d{2})T00:00:00(?:\.0+)?Z?$")


def _is_empty(value: Any) -> bool:
    # An empty list stays: "vendors": [] says that nothing was found.
    return value is None or value == "" or value == {}


def _clean(value: Any) -> Any:
    if isinstance(value, dict):
        out = {}
        for key, item in value.items():
            if _AUDIT_KEY.match(str(key)):
                continue
            cleaned = _clean(item)
            if _is_empty(cleaned):
                continue
            out[key] = cleaned
        return out
    if isinstance(value, list):
        return [c for c in (_clean(v) for v in value) if not _is_empty(c)]
    if isinstance(value, str):
        midnight = _MIDNIGHT.match(value)
        if midnight:
            return midnight.group(1)
        return value if len(value) <= MAX_TEXT_FOR_MODEL else value[:MAX_TEXT_FOR_MODEL] + "…"
    return value


def _limit_lists(value: Any, rows: int) -> Any:
    """Show at most ``rows`` items of every list of records, with a note next to each shortened list."""
    if isinstance(value, list):
        return [_limit_lists(v, rows) for v in value[:rows]]
    if not isinstance(value, dict):
        return value
    out: dict[str, Any] = {}
    for key, item in value.items():
        out[key] = _limit_lists(item, rows)
        if isinstance(item, list) and len(item) > rows:
            out[f"{key}Note"] = f"first {rows} of {len(item)} shown"
    return out


def _dump(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, default=str, separators=(",", ":"))


def model_view(result: dict[str, Any]) -> str:
    """Complete JSON for the model, at most ``MODEL_VIEW_CHARS`` characters."""
    if not result.get("ok", True):
        return _dump(result)[:MODEL_VIEW_CHARS]  # errors are short codes; keep them exactly
    cleaned = _clean(result)
    rows = MAX_ROWS_FOR_MODEL
    text = _dump(_limit_lists(cleaned, rows))
    while len(text) > MODEL_VIEW_CHARS and rows > _MIN_ROWS:
        rows = max(_MIN_ROWS, rows // 2) if rows > 4 else rows - 1
        text = _dump(_limit_lists(cleaned, rows))
    if len(text) > MODEL_VIEW_CHARS:  # a single record wider than the budget: say so instead of cutting JSON
        text = _dump({"ok": True, "tool": result.get("tool"), "note": "The result was too large to show; ask a "
                      "narrower question (one patient, item or date).", "preview": text[:MODEL_VIEW_CHARS // 2]})
    return text
