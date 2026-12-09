from pathlib import Path

from his_ai.knowledge.native_guides import GuidePointer, retrieve
from his_ai.knowledge.workflow_catalog import WorkflowRelease


def pointer(answer):
    ref = answer["reference"]
    return GuidePointer(route=answer["route"], section=ref["section"], revision=ref["revision"])


def test_workflow_answer_recommends_its_verified_next_step():
    routes = {"opd-appointment"}
    answer = retrieve(routes, "How do I select an OPD appointment slot?", combine_sections=True)
    assert answer["nextAction"] == {
        "kind": "continue",
        "label": "Reviewing the booking",
        "question": "What should I do next?",
        "section": "review",
    }
    follow_up = retrieve(routes, answer["nextAction"]["question"], previous_guide=pointer(answer), combine_sections=True)
    assert follow_up["reference"]["section"] == "review"
    assert "nextAction" not in follow_up


def test_named_field_follow_up_retrieves_new_evidence_from_the_active_topic():
    routes = {"opd-appointment", "patient-registration"}
    answer = retrieve(routes, "How do I select an OPD appointment slot?", combine_sections=True)
    follow_up = retrieve(routes, "What about Source Type?", "dashboard", pointer(answer), combine_sections=True)
    assert follow_up["route"] == "opd-appointment"
    assert follow_up["reference"]["section"] == "field-source-type"
    assert "booking came in" in follow_up["text"]
    assert retrieve({"patient-registration"}, "What about Source Type?", "dashboard", pointer(answer),
                    combine_sections=True) == {"outcome": "abstained"}


def test_ambiguous_screen_help_offers_verified_choices_only():
    question = "What should I check on this form?"
    answer = retrieve({"opd-appointment"}, question, "opd-appointment", combine_sections=True)
    assert answer["outcome"] == "clarification"
    assert answer["route"] == "opd-appointment"
    assert "opd appointment" in answer["text"].lower()
    assert len(answer["followUps"]) == 2
    assert all("opd appointment" in choice.lower() for choice in answer["followUps"])
    for choice in answer["followUps"]:
        assert retrieve({"opd-appointment"}, choice, "opd-appointment", combine_sections=True)["outcome"] == "grounded"
    assert retrieve({"patient-registration"}, question, "opd-appointment",
                    combine_sections=True) == {"outcome": "abstained"}


def test_published_guide_recommends_a_reviewed_topic_and_resolves_named_follow_up():
    guide_path = Path(__file__).resolve().parents[1] / "fixtures" / "native" / "purchase-order.json"
    published = ("a" * 64, WorkflowRelease.model_validate_json(guide_path.read_bytes()))
    scope = {"purchase-order"}
    answer = retrieve(scope, "Explain this screen", "purchase-order", published=published, combine_sections=True)
    assert answer["reference"]["section"] == "order-details"
    action = answer["nextAction"]
    assert action["kind"] == "topic" and action["section"] == "dates"
    for follow_up in (action["question"], "What about date validation?"):
        result = retrieve(scope, follow_up, "dashboard", pointer(answer), published=published, combine_sections=True)
        assert result["reference"]["section"] == "dates"
        assert result["reference"]["releaseSha256"] == published[0]
        assert "nextAction" not in result
        assert retrieve(set(), follow_up, "dashboard", pointer(answer), published=published,
                        combine_sections=True) == {"outcome": "abstained"}


def test_pharmacy_and_corporate_candidate_guides_require_their_native_route():
    manifest = Path(__file__).resolve().parents[1] / "fixtures" / "native" / "pharmacy-corporate-workflows.json"
    published = ("b" * 64, WorkflowRelease.model_validate_json(manifest.read_bytes()))
    questions = {
        "medicine-sales": ("What should I review for batch and quantity in Medicine Sale / Issue?", "batch-review"),
        "corporate-master": ("How do I choose an insurance company in Corporate Master?", "company-setup"),
        "discharge-process-master": ("How do I map an insurance corporate in Discharge Process Master?", "corporate-mapping"),
    }
    for route, (question, section) in questions.items():
        matched = retrieve(set(questions), question, published=published, combine_sections=True)
        assert matched["route"] == route and matched["reference"]["section"] == section
        assert matched["reference"]["releaseSha256"] == published[0]
        assert retrieve(set(questions) - {route}, question, published=published,
                        combine_sections=True) == {"outcome": "abstained"}
