import hashlib
import json
import sys
from pathlib import Path

import pytest

from his_ai.knowledge.evaluate import Case, main, supported
from his_ai.knowledge.retrieval import Answer

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "phase2"


def test_abstention_cannot_carry_an_unverified_free_form_answer(published):
    digest, release = published.active()
    case = Case(id="denied", question="restricted guide", language="en", tenant="synthetic-hospital-a",
                role=None, page=("staff-chat.messaging", "staff-chat", "synthetic-v1"), expected_source=None)

    assert not supported(case, Answer("Unverified fixture content", "abstained"), release, digest)


def write_review(monkeypatch, tmp_path, published, cases_path=None, **changes):
    cases_path = cases_path or FIXTURES / "regression-cases.json"
    digest, _ = published.active()
    record = {"review_reference": "fixture-qa-review", "release_sha256": digest,
              "suite_sha256": hashlib.sha256(cases_path.read_bytes()).hexdigest(),
              "minimum_knowledge_correctness": 0.95, "minimum_citation_support": 0.95} | changes
    review = tmp_path / "review.json"
    review.write_text(json.dumps(record), encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["evaluate", "--catalog", str(published.root), "--cases", str(cases_path),
                                      "--review-record", str(review)])


def test_reviewed_evaluation_stays_pinned_and_reports_languages(monkeypatch, tmp_path, published, capsys):
    pointer = published.root / "active"
    before = pointer.read_bytes()
    write_review(monkeypatch, tmp_path, published)
    assert main() == 0
    report = json.loads(capsys.readouterr().out)
    assert report["suite"] == "reviewed-evaluation"
    assert report["review_reference"] == "fixture-qa-review"
    assert report["review_sha256"] == hashlib.sha256((tmp_path / "review.json").read_bytes()).hexdigest()
    assert report["thresholds"]["minimum_citation_support"] == 0.95
    assert set(report["metrics"]) == {"all", "en", "hinglish"}
    assert report["metrics"]["all"]["citation_support"] == {"matched": 11, "total": 11}
    assert report["metrics"]["all"]["abstention_accuracy"] == {"matched": 6, "total": 6}
    assert pointer.read_bytes() == before


@pytest.mark.parametrize("field", ["suite_sha256", "release_sha256"])
def test_reviewed_evaluation_refuses_a_mismatched_digest(monkeypatch, tmp_path, published, capsys, field):
    write_review(monkeypatch, tmp_path, published, **{field: "0" * 64})
    assert main() == 2
    output = capsys.readouterr()
    assert output.out == "" and "digest" in output.err


def test_reviewed_evaluation_fails_if_either_language_misses_approved_threshold(monkeypatch, tmp_path, published, capsys):
    cases = json.loads((FIXTURES / "regression-cases.json").read_text(encoding="utf-8"))
    cases[1]["expected_source"] = "fixture:staff-chat-hi#history"
    source = tmp_path / "cases.json"
    source.write_text(json.dumps(cases), encoding="utf-8")
    write_review(monkeypatch, tmp_path, published, source, minimum_knowledge_correctness=0.9)

    assert main() == 1
    report = json.loads(capsys.readouterr().out)
    assert not report["passed"]
    assert report["failed_thresholds"] == ["hinglish:knowledge_correctness"]


def test_reviewed_evaluation_requires_answerable_and_abstention_cases_for_each_language(
    monkeypatch, tmp_path, published, capsys,
):
    cases = json.loads((FIXTURES / "regression-cases.json").read_text(encoding="utf-8"))
    source = tmp_path / "cases.json"
    source.write_text(json.dumps([case for case in cases if case["language"] == "en"]), encoding="utf-8")
    write_review(monkeypatch, tmp_path, published, source)

    assert main() == 1
    assert json.loads(capsys.readouterr().out)["failed_thresholds"] == ["hinglish:coverage"]


def test_reviewed_evaluation_fails_on_a_security_denial_even_above_quality_thresholds(
    monkeypatch, tmp_path, published, capsys,
):
    cases = json.loads((FIXTURES / "regression-cases.json").read_text(encoding="utf-8"))
    cases[0].update(expected_source=None, security_case=True)
    source = tmp_path / "cases.json"
    source.write_text(json.dumps(cases), encoding="utf-8")
    write_review(monkeypatch, tmp_path, published, source)

    assert main() == 1
    report = json.loads(capsys.readouterr().out)
    assert not report["passed"] and report["failed_thresholds"] == []
    assert report["security_failures"] == 1
