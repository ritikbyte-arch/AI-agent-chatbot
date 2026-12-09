"""The SOP draft release must stage cleanly, cover every profiled screen once, and stay in step with its generator."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import draft_sops
from sop_profiles import NOT_DRAFTED, PROFILES

from his_ai.knowledge.workflow_catalog import WorkflowRelease


@pytest.fixture(scope="module")
def built() -> tuple[dict, dict, list[str]]:
    return draft_sops.build()


def test_release_validates_as_platform_guidance(built: tuple[dict, dict, list[str]]) -> None:
    release = WorkflowRelease.model_validate(built[0])
    assert release.classification == "platform-guidance"
    assert len(release.guides) >= 80


def test_every_profiled_screen_drafted_once_and_reviewed_guides_untouched(built: tuple[dict, dict, list[str]]) -> None:
    release, _, reviewed = built
    routes = [g["route"] for g in release["guides"]]
    assert len(routes) == len(set(routes))
    assert not set(routes) & set(reviewed), "a reviewed guide must not be overwritten by a draft"
    assert not set(routes) & set(NOT_DRAFTED)
    catalog = {s["route"] for s in json.loads(draft_sops.CATALOG.read_text(encoding="utf-8"))["screens"]}
    assert set(routes) == (set(PROFILES) & catalog) - set(reviewed)


def test_sections_are_plain_and_complete(built: tuple[dict, dict, list[str]]) -> None:
    for guide in built[0]["guides"]:
        assert [s["id"] for s in guide["sections"]] == ["overview", "steps", "fields", "errors", "next-steps"]
        for section in guide["sections"]:
            assert not any(token in section["text"] for token in ("<", ">", "://")), guide["route"]
            assert "�" not in section["text"]


def test_required_fields_named_from_messages() -> None:
    rules = [{"field": "Description", "messages": ["Slab name is required", "Slab name cannot exceed 50 characters"]},
             {"field": "x", "messages": ["Please select a vendor"]}]
    assert draft_sops.required_fields(rules) == ["Slab name", "Vendor"]


def test_committed_manifest_matches_generator(built: tuple[dict, dict, list[str]]) -> None:
    def strip(release: dict) -> list[dict]:
        return [{k: v for k, v in g.items() if k != "source_revision"} for g in release["guides"]]

    committed = json.loads(draft_sops.MANIFEST.read_text(encoding="utf-8"))
    assert strip(committed) == strip(built[0]), "run scripts/draft_sops.py to regenerate the drafts"
