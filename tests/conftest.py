"""Shared fixtures: fresh in-memory app per test, seeded org + 6 agents."""

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

import pytest
from fastapi.testclient import TestClient

from apps.api.main import create_app

SEED_ORG_ID = "ea66e488-abf7-5321-85f5-8592bb0464a0"
SEED_AGENT_CODES = ["AGT-001", "AGT-002", "AGT-003", "AGT-004", "AGT-005", "AGT-006"]


@pytest.fixture()
def client():
    return TestClient(create_app())


@pytest.fixture()
def headers():
    return {"X-Organization-Id": SEED_ORG_ID}


@pytest.fixture()
def other_org(client):
    """A second organization, created via the API (tenant isolation tests)."""
    resp = client.post("/api/v1/organizations",
                       json={"name": "Other Org", "slug": "other-org"},
                       headers={"X-Organization-Id": SEED_ORG_ID})
    assert resp.status_code == 201
    return resp.json()
