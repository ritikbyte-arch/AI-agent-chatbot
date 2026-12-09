from pathlib import Path

import pytest

from his_ai.knowledge.catalog import Catalog

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "phase2"


@pytest.fixture
def catalog(tmp_path):
    return Catalog(tmp_path / "catalog")


@pytest.fixture
def published(catalog):
    digest = catalog.stage(FIXTURES / "guides.json")
    catalog.review(digest, "fixture-reviewer")
    catalog.publish(digest)
    return catalog
