import json

import pytest

from his_ai.enterprise_agent import classify_intent
from his_ai.knowledge.concepts import expand
from his_ai.knowledge.golden import (
    DEFAULT_CASES,
    DEFAULT_THRESHOLDS,
    GoldenHarness,
    evaluate,
    load_cases,
    main,
)


@pytest.fixture(scope="module")
def harness() -> GoldenHarness:
    return GoldenHarness()


def test_shipped_golden_set_meets_every_threshold_in_both_languages(harness):
    report = evaluate(load_cases(DEFAULT_CASES), DEFAULT_THRESHOLDS, harness)
    assert report["failed_thresholds"] == [], report["failures"]
    assert {"en", "hinglish"} <= set(report["metrics"])
    assert report["metrics"]["all"]["refuse"]["matched"] == report["metrics"]["all"]["refuse"]["total"]


def _write(tmp_path, cases):
    path = tmp_path / "cases.json"
    path.write_text(json.dumps(cases), encoding="utf-8")
    return path


def test_a_wrong_decision_fails_the_run_and_names_the_case(tmp_path, capsys):
    cases = [
        {"id": "en-ok", "language": "en", "question": "How do I create a purchase order?", "expect": {"route": "purchase-order"}},
        {"id": "en-wrong-tool", "language": "en", "question": "How many admissions do we have today?",
         "expect": {"tool": "get_lab_tat_summary"}},
        {"id": "hi-ok", "language": "hinglish", "question": "Purchase order kaise banate hain?", "expect": {"route": "purchase-order"}},
    ]
    assert main(["--cases", str(_write(tmp_path, cases))]) == 1
    report = json.loads(capsys.readouterr().out)
    assert report["failed_thresholds"] == ["en:tool"]
    assert [f["id"] for f in report["failures"]] == ["en-wrong-tool"]
    assert report["failures"][0]["observed"]["tool"] == "get_dashboard_summary"
    assert len(report["suite_sha256"]) == len(report["knowledge_sha256"]) == 64


@pytest.mark.parametrize("bad", [
    [{"id": "x", "language": "en", "question": "q", "expect": {"route": "a"}},
     {"id": "x", "language": "en", "question": "q", "expect": {"route": "a"}}],
    [{"id": "x", "language": "fr", "question": "q", "expect": {"route": "a"}}],
    [{"id": "x", "language": "en", "question": "q", "expect": {"answer": "a"}}],
    [],
])
def test_a_malformed_case_file_is_refused_not_scored(tmp_path, capsys, bad):
    assert main(["--cases", str(_write(tmp_path, bad))]) == 2
    assert capsys.readouterr().out == ""


def test_each_language_must_have_cases(tmp_path, capsys):
    cases = [{"id": "en-ok", "language": "en", "question": "How do I create a purchase order?", "expect": {"route": "purchase-order"}}]
    assert main(["--cases", str(_write(tmp_path, cases))]) == 1
    assert json.loads(capsys.readouterr().out)["failed_thresholds"] == ["hinglish:coverage"]


# Defects the first golden run found (2026-12-08).
@pytest.mark.parametrize(("question", "intent"), [
    ("How do I approve a pending purchase request?", "knowledge"),
    ("How do I collect an advance deposit from an admitted patient?", "knowledge"),
    ("How many pending approvals are there?", "live_data"),
    ("How many patients are admitted today?", "live_data"),
    ("Which medicines are expiring, and how do I return them?", "live_data"),
])
def test_how_to_questions_are_not_live_data_lookups(question, intent):
    assert classify_intent(question) == intent


@pytest.mark.parametrize(("question", "present", "absent"), [
    ("How do I collect an advance from an admitted patient?", "advance", "admission"),
    ("Admit patient se advance kaise lein?", "advance", "admission"),
    ("How do I admit a patient?", "admission", None),
    ("Patient ko admit kaise karein?", "admission", None),
    ("How do I receive goods against a purchase order?", "goods-receipt", "purchase-order"),
    ("How do I create a purchase order?", "purchase-order", None),
    ("How do I register a new vendor?", "vendor", "registration"),
    ("How do I register a new user?", "user-account", "registration"),
    ("How do I register a new patient?", "registration", None),
    ("Patient registration kaise karein?", "registration", None),
])
def test_words_that_only_describe_the_context_do_not_pick_the_screen(question, present, absent):
    concepts = expand(question).concepts
    assert present in concepts
    assert absent is None or absent not in concepts


def test_approving_ranks_the_approval_screen_above_the_entry_screen():
    approve = expand("How do I approve a credit note?").routes
    create = expand("How do I create a credit note?").routes
    assert approve["credit-note-approval"] > approve["credit-note"]
    assert create["credit-note"] > create["credit-note-approval"]


def test_gst_on_a_plain_amount_is_parsed_only_when_the_question_gives_both_numbers():
    """Live test 2026-12-09: "Calculate 12% GST on 1500" was answered by the model alone, with no calculator."""
    from his_ai.enterprise_agent import _gst_on_amount

    assert _gst_on_amount("Calculate 12% GST on 1500") == (12.0, 1500.0)
    assert _gst_on_amount("gst 18% of Rs 250") == (18.0, 250.0)
    assert _gst_on_amount("1500 par 18% GST kitna hoga?") == (18.0, 1500.0)
    assert _gst_on_amount("what is 5% gst on 99.5") == (5.0, 99.5)
    assert _gst_on_amount("How is GST calculated on a GRN?") is None
    assert _gst_on_amount("12% GST") is None
    assert _gst_on_amount("GST 50% on 100") is None  # no GST slab above 28%
