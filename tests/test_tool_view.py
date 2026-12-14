"""What the model reads from a tool result: compact, complete JSON, never text cut in the middle.

Raw HIS rows (every column, audit fields, nulls) used to be serialised and cut at 6,000 characters: about 18 s of
reading per tool call on the Arc iGPU, and the cut could drop rows or leave half a record (2026-12-10).
"""

from __future__ import annotations

import json

from his_ai.tool_view import (
    MAX_ROWS_FOR_MODEL,
    MAX_TEXT_FOR_MODEL,
    MODEL_VIEW_CHARS,
    model_view,
)


def _row(n: int) -> dict:
    return {"itemId": n, "itemName": f"Paracetamol 500 Tab {n}", "batchNo": f"B{n:04d}", "expiryDate": "2027-01-31T00:00:00",
            "mrp": 12.5, "stock": 40 + n, "createdBy": "admin", "createdOn": "2026-01-01T10:00:00",
            "modifiedBy": None, "lastModifiedOn": "2026-02-01T10:00:00", "isDeleted": 0, "remarks": "",
            "ipAddress": "10.0.0.1", "rowVersion": "AAAA", "extra": None, "tags": [], "info": {}}


def _read(result: dict) -> dict:
    text = model_view(result)
    assert len(text) <= MODEL_VIEW_CHARS
    return json.loads(text)  # always complete JSON


def test_long_lists_show_the_first_rows_with_a_count_note():
    view = _read({"ok": True, "tool": "get_pharmacy_stock_and_expiry",
                  "data": {"batchesCount": 25, "batches": [_row(n) for n in range(25)]}})
    batches = view["data"]["batches"]
    assert len(batches) == MAX_ROWS_FOR_MODEL
    assert view["data"]["batchesNote"] == f"first {MAX_ROWS_FOR_MODEL} of 25 shown"
    assert view["data"]["batchesCount"] == 25


def test_rows_keep_ids_business_fields_and_creator_but_not_technical_columns_or_empties():
    row = _read({"ok": True, "data": {"batches": [_row(1)]}})["data"]["batches"][0]
    assert row == {"itemId": 1, "itemName": "Paracetamol 500 Tab 1", "batchNo": "B0001", "expiryDate": "2027-01-31",
                   "mrp": 12.5, "stock": 41, "createdBy": "admin", "createdOn": "2026-01-01T10:00:00", "tags": []}


def test_zero_false_and_empty_lists_are_facts_not_empties():
    view = _read({"ok": True, "data": {"availableBedsCount": 0, "complete": False, "admittedPatients": [],
                                       "note": None, "remarks": "", "extra": {}}})
    assert view["data"] == {"availableBedsCount": 0, "complete": False, "admittedPatients": []}


def test_long_text_is_shortened():
    view = _read({"ok": True, "data": {"note": "x" * 2000}})
    assert len(view["data"]["note"]) <= MAX_TEXT_FOR_MODEL + 1


def test_errors_pass_through_unchanged():
    assert _read({"ok": False, "error": "HIS_TOOL_UNAVAILABLE"}) == {"ok": False, "error": "HIS_TOOL_UNAVAILABLE"}


def test_very_wide_rows_still_fit_as_complete_json():
    wide = [{f"field{k}": f"value {k} " * 8 for k in range(40)} | {"id": n} for n in range(25)]
    view = _read({"ok": True, "data": {"records": wide, "count": 25}})
    shown = view["data"]["records"]
    assert 1 <= len(shown) < 25 and shown[0]["id"] == 0
    assert view["data"]["recordsNote"] == f"first {len(shown)} of 25 shown"


def test_small_results_are_not_changed():
    result = {"ok": True, "tool": "get_vendors", "data": {"total": 1, "vendors": [{"vendorId": 7, "vendorName": "SRP Group"}]}}
    assert _read(result) == result
