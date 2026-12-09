import json

import httpx
import pytest
from fastapi.testclient import TestClient

from his_ai.knowledge.catalog import CatalogError
from his_ai.knowledge.workflow_catalog import WorkflowCatalog
from his_ai.model import ChatTurn, ToolCall
from his_ai.native_workspace import create_app


def manifest(tmp_path, version, text, *, route="purchase-order"):
    path = tmp_path / f"{version}.json"
    path.write_text(json.dumps({"version": version, "classification": "platform-guidance", "guides": [
        {"route": route, "language": "en", "owner": "procurement", "overview": "dates",
         "source_file": "HIS_Frontend/src/screens/purchaseOrder/index.tsx", "source_line": 309,
         "source_revision": "2675cfbb8c77a1f635b6430540648bc6cdb22aac", "sections": [
             {"id": "dates", "title": "Purchase Order dates", "keywords": ["purchase order dates"], "text": text},
         ]},
    ]}), encoding="utf-8")
    return path


def review(tmp_path, digest):
    path = tmp_path / f"review-{digest}.json"
    path.write_text(json.dumps({"release_sha256": digest, "reviewer": "fixture-procurement-owner",
                               "review_reference": "fixture-workflow-acceptance"}), encoding="utf-8-sig")
    return path


def test_workflow_catalog_requires_review_and_checks_content_integrity(tmp_path):
    catalog = WorkflowCatalog(tmp_path / "catalog")
    digest = catalog.stage(manifest(tmp_path, "first", "Enter a PO Date."))
    with pytest.raises(CatalogError):
        catalog.active()
    with pytest.raises(CatalogError):
        catalog.publish(digest, review(tmp_path, "1" * 64))
    with pytest.raises(CatalogError):
        catalog.rollback(digest)
    catalog.publish(digest, review(tmp_path, digest))
    assert catalog.active()[0] == digest
    release = tmp_path / "catalog" / "releases" / f"{digest}.json"
    release.write_bytes(release.read_bytes() + b" ")
    with pytest.raises(CatalogError):
        catalog.active()


def test_workflow_pack_can_stage_multiple_modules_for_one_review(tmp_path):
    catalog = WorkflowCatalog(tmp_path / "catalog")
    orders = manifest(tmp_path, "orders", "Enter a PO Date.")
    requests = manifest(tmp_path, "requests", "Enter a request date.", route="purchase-request")
    first = catalog.stage(orders)
    catalog.publish(first, review(tmp_path, first))

    combined = catalog.stage(orders, requests, version="procurement")
    assert combined == catalog.stage(requests, orders, version="procurement")
    assert catalog.active()[0] == first
    with pytest.raises(CatalogError):
        catalog.publish(combined, review(tmp_path, first))
    with pytest.raises(CatalogError):
        catalog.stage(orders, orders, version="duplicate")
    assert catalog.active()[0] == first
    catalog.publish(combined, review(tmp_path, combined))
    assert {guide.route for guide in catalog.active()[1].guides} == {"purchase-order", "purchase-request"}
    catalog.rollback(first)
    assert catalog.active()[0] == first


def test_chat_uses_the_published_release_and_withholds_answers_when_it_changes(tmp_path):
    catalog = WorkflowCatalog(tmp_path / "catalog")
    first = catalog.stage(manifest(tmp_path, "first", "Enter a PO Date."))
    catalog.publish(first, review(tmp_path, first))
    second = catalog.stage(manifest(tmp_path, "second", "The Delivery Date cannot precede the PO Date."))
    catalog.publish(second, review(tmp_path, second))
    menu = [{"url": "purchase-order", "subMenuName": "Purchase Order"}]
    prompts: list[str] = []
    rollback = False

    class Model:
        async def chat(self, messages, tools):
            prompts.append(json.dumps(messages))
            if rollback:
                catalog.rollback(first)  # a reviewer rolls the release back while the model is answering
            return ChatTurn(content="", tool_calls=(ToolCall(id="f", name="final_answer", arguments={
                "answer": "Check the Delivery Date."}),))

    def his(request):
        assert request.method == "GET" and not request.content
        if request.url.path.endswith("/getUserRoles"):
            data = [{"roleId": 41}]
        elif request.url.path.endswith("/getChatCapabilities"):
            data = {"canUseChat": False}
        else:
            assert request.url.path.endswith("/getUserTabAndSubMenuMapping")
            data = {"subMenus": menu}
        return httpx.Response(200, json={"result": True, "data": data})

    app = create_app(5257, 5173, None, "gemini-3.5-flash-lite", httpx.MockTransport(his), workflow_catalog=catalog,
                     agent_model=Model())
    client = TestClient(app, headers={"Authorization": "Bearer fixture"})
    url = "/internal/workspace/chat"
    question = {"branchId": 103, "roleId": 41, "query": "What should I check for Purchase Order dates?"}
    answer = client.post(url, json=question)
    assert answer.status_code == 200 and answer.json()["answer"] == "Check the Delivery Date."
    assert "Delivery Date cannot precede" in prompts[-1]  # the active (second) release reached the agent
    rollback = True
    changed = client.post(url, json=question)
    assert changed.status_code == 503 and changed.json() == {"code": "WORKFLOW_RELEASE_CHANGED"}
    rollback = False
    client.post(url, json=question)
    assert "Enter a PO Date." in prompts[-1] and "Delivery Date cannot precede" not in prompts[-1]
