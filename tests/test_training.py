"""Training engine: courses for any screen, process pipelines, RBAC filtering (owner request 2026-12-08)."""

from __future__ import annotations

from fastapi.testclient import TestClient

from his_ai import training
from his_ai.training import HUB_PROCESSES, HUB_SCREENS, PIPELINES, match_training_hub
from tests.test_agent_loop import ADMIN, PHARMACIST, FakeChatModel, app_with, chat

GUIDES = {
    "stock-receiving": {"title": "Stock Receiving", "module": "Pharmacy & Procurement", "summary": "Receive goods.",
                        "fields": ["Vendor", "Invoice No"], "actions": ["Save Draft", {"label": "Post"}],
                        "validations": ["Invoice No is required"], "calculations": [{"name": "Net amount"}]},
    "medicine-sales": {"title": "Pharmacy Sale", "module": "Pharmacy & Procurement", "fields": ["Item"]},
}
PHARMACY_MENU = {"dashboard": {"title": "Dashboard"}, "stock-receiving": {"title": "Stock Receiving"},
                 "medicine-sales": {"title": "Pharmacy Sale"}}


def test_every_pipeline_stage_is_a_real_screen_in_the_platform_catalog():
    from his_ai.mcp_tools import _load_screen_guides

    known = set(_load_screen_guides())
    missing = {(p.id, s.route) for p in PIPELINES for s in p.stages if s.route not in known}
    assert not missing


def test_catalog_lists_every_screen_in_the_users_menu_and_only_reachable_pipelines():
    catalog = training.catalog_for(PHARMACY_MENU, GUIDES)
    assert [s["route"] for s in catalog["screens"]] == ["dashboard", "medicine-sales", "stock-receiving"]
    ids = {p["id"] for p in catalog["pipelines"]}
    assert "procurement-to-stock" in ids and "credit-note" not in ids  # no reachable stage, so not offered
    proc = next(p for p in catalog["pipelines"] if p["id"] == "procurement-to-stock")
    locked = next(s for s in proc["stages"] if s["title"] == "Purchase Order Approval")
    assert locked == {**locked, "available": False, "route": None}  # visible as a step, never linked


def test_course_for_a_screen_has_its_content_and_where_it_sits_in_the_process():
    course = training.course_for("stock-receiving", PHARMACY_MENU, GUIDES)
    assert course is not None
    assert course["fields"] == ["Vendor", "Invoice No"] and course["actions"] == ["Save Draft", "Post"]
    assert course["calculations"] == ["Net amount"]
    proc = next(p for p in course["processes"] if p["pipelineId"] == "procurement-to-stock")
    assert proc["position"] == 7 and proc["previous"]["available"] is False
    assert proc["next"] == {**proc["next"], "route": "medicine-sales", "title": "Pharmacy Sale", "available": True}
    assert training.course_for("user-master", PHARMACY_MENU, GUIDES) is None


def test_chat_requests_that_open_process_or_catalog_training():
    assert match_training_hub("Train me on the procurement process") == "procurement-to-stock"
    assert match_training_hub("teach me the OPD patient journey") == "opd-patient-journey"
    assert match_training_hub("Train me on the IPD admission to billing process") == "ipd-stay"
    assert match_training_hub("refund process sikhao") == "opd-refund"
    assert match_training_hub("give me all system process training") == HUB_PROCESSES
    assert match_training_hub("What trainings can I take?") == HUB_SCREENS
    assert match_training_hub("Give me Stock Receiving training") is None  # a screen course, not a process
    assert match_training_hub("show the procurement report") is None  # not a training request
    # Every chip the hub offers leads back to its pipeline.
    for p in PIPELINES:
        assert match_training_hub(f"Train me on the {p.title} process") == p.id, p.id


def test_training_endpoints_follow_the_users_his_menu():
    with TestClient(app_with(None)) as client:
        params = {"branchId": 1, "roleId": 5101}
        catalog = client.get("/internal/workspace/training/catalog", params=params, headers=PHARMACIST).json()
        assert "stock-receiving" in {s["route"] for s in catalog["screens"]}
        assert "user-master" not in {s["route"] for s in catalog["screens"]}
        ok = client.get("/internal/workspace/training/course", params=params | {"route": "stock-receiving"},
                        headers=PHARMACIST)
        assert ok.status_code == 200 and ok.json()["title"] == "Stock Receiving"
        denied = client.get("/internal/workspace/training/course", params=params | {"route": "user-master"},
                            headers=PHARMACIST)
        assert denied.status_code == 403
        assert client.get("/internal/workspace/training/catalog", params=params).status_code == 401


def test_chat_explains_a_process_and_offers_the_first_screen_the_user_can_train_on():
    model = FakeChatModel(["unused"])
    with TestClient(app_with(model)) as client:
        reply = chat(client, "Train me on the procurement process", headers=PHARMACIST)
        admin = chat(client, "Train me on the new staff user access process", headers=ADMIN)
    assert reply["trainingHub"] == "procurement-to-stock" and reply["trainingRoute"] is None
    assert "Purchase Order Approval** _(handled by another role)_" in reply["answer"]
    assert reply["followUps"] == ["Give me Stock Receiving training"]
    assert admin["trainingHub"] == "user-onboarding" and admin["followUps"] == ["Give me User Master training"]
    assert not model.calls  # fixed content, no model call


def test_master_set_up_screens_lead_into_the_process_they_feed():
    """Vendor and item masters are the first steps of procurement, so finishing them suggests what comes next."""
    menu = {"vendor-master": {"title": "Vendor Master"}, "store-item-master": {"title": "Store Item Master"}}
    course = training.course_for("vendor-master", menu, {})
    assert course is not None
    proc = next(p for p in course["processes"] if p["pipelineId"] == "procurement-to-stock")
    assert proc["position"] == 1 and proc["previous"] is None
    assert proc["next"] == {**proc["next"], "route": "store-item-master", "available": True}
