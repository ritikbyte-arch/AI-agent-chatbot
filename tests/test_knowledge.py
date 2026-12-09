import json
from pathlib import Path

import pytest

from his_ai.knowledge.catalog import CatalogError
from his_ai.knowledge.retrieval import Knowledge, Page
from his_ai.security import Actor

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "phase2"
PAGE = Page("staff-chat.messaging", "staff-chat", "synthetic-v1")
LEARNER = Actor("synthetic-hospital-a", "operator-a", "session-a", "fixture-learner")
SUPERVISOR = Actor("synthetic-hospital-a", "operator-c", "session-c", "fixture-supervisor")


def test_review_is_required_and_release_files_are_immutable(catalog):
    source = FIXTURES / "guides.json"
    digest = catalog.stage(source)
    assert catalog.stage(source) == digest
    with pytest.raises(CatalogError):
        catalog.publish(digest)
    catalog.review(digest, "fixture-reviewer")
    with pytest.raises(CatalogError):
        catalog.review(digest, "fixture-second-reviewer")
    catalog.publish(digest)
    assert catalog.active()[0] == digest


def test_rollback_changes_new_queries_and_invalid_release_does_not_replace_active(published, tmp_path):
    initial, _ = published.active()
    source = json.loads((FIXTURES / "guides.json").read_text(encoding="utf-8"))
    source["version"] = "fixture-v2"
    source["guides"][0]["guide_version"] = "v2"
    source["guides"][0]["sections"][0]["text"] += " In the second fixture, select Practice Two."
    candidate = tmp_path / "candidate.json"
    candidate.write_text(json.dumps(source), encoding="utf-8")
    next_digest = published.stage(candidate)
    with pytest.raises(CatalogError):
        published.publish(next_digest)
    assert published.active()[0] == initial
    published.review(next_digest, "fixture-reviewer")
    published.publish(next_digest)
    rag = Knowledge(published)
    assert rag.answer(LEARNER, PAGE, "en", "Where is the staff directory?").citations[0].guide_version == "v2"
    published.publish(initial)
    assert rag.answer(LEARNER, PAGE, "en", "Where is the staff directory?").citations[0].guide_version == "v1"


def test_retrieval_filters_tenant_role_page_release_and_language(published):
    rag = Knowledge(published)
    learner = rag.answer(LEARNER, PAGE, "en", "Where is the staff directory?")
    assert learner.citations[0].section_id == "directory"
    assert "SUPERVISOR-CANARY" not in learner.text and "TENANT-B-CANARY" not in learner.text
    assert rag.answer(LEARNER, PAGE, "en", "Where is the supervisor practice queue?").outcome == "abstained"
    supervisor = rag.answer(SUPERVISOR, PAGE, "en", "Where is the supervisor practice queue?")
    assert "SUPERVISOR-CANARY" in supervisor.text
    other_tenant = Actor("synthetic-hospital-b", "operator-b", "session-b", "fixture-learner")
    assert "TENANT-B-CANARY" in rag.answer(other_tenant, PAGE, "en", "Where is the staff directory?").text
    assert "Practice Directory" in rag.answer(LEARNER, PAGE, "en", "staff directry").text
    for page in (None, Page(PAGE.feature_id, PAGE.route_id, "old"), Page(PAGE.feature_id, "other", PAGE.ui_version)):
        assert rag.answer(LEARNER, page, "en", "staff directory").outcome == "abstained"
    hinglish = rag.answer(LEARNER, PAGE, "hinglish", "staff directory kaise kholen?")
    assert "kholen" in hinglish.text and hinglish.citations[0].language == "hinglish"


def test_invalid_content_and_tampered_release_fail_closed(published, tmp_path):
    source = json.loads((FIXTURES / "guides.json").read_text(encoding="utf-8"))
    source["guides"][0]["source_uri"] = "file:///external/source.txt"
    invalid = tmp_path / "invalid.json"
    invalid.write_text(json.dumps(source), encoding="utf-8")
    with pytest.raises(CatalogError):
        published.stage(invalid)
    digest, _ = published.active()
    (published.root / "releases" / f"{digest}.json").write_text("{}", encoding="utf-8")
    with pytest.raises(CatalogError):
        published.active()
