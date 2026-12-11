from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.integrations.deps import get_ai_client
from app.integrations.groq_client import AIResponseError, GroqClient
from app.integrations.repository import SqliteDevRepository
from app.services.research import ResearchService
from tests.conftest import TEST_EMAIL, TEST_PASSWORD


class FakeAI:
    model = "fake-groq"

    def __init__(self, payload: dict[str, Any]) -> None:
        self.payload = payload
        self.calls = 0

    def complete_json(self, *, system_prompt: str, user_prompt: str) -> dict[str, Any]:
        self.calls += 1
        assert "untrusted" in system_prompt.lower()
        return self.payload


def _valid_payload() -> dict[str, Any]:
    return {
        "opportunity_summary": "The public listing has no website but a verified phone contact.",
        "recommended_service": "Digital menu",
        "verified_facts": [
            {
                "claim": "The business is listed as a restaurant in Lagos.",
                "source_url": "https://www.openstreetmap.org/node/101",
                "confidence": "high",
            },
            {
                "claim": "The business has no website.",
                "source_url": "https://invented.example/not-real",
                "confidence": "high",
            },
        ],
        "hypotheses": [
            {
                "claim": "A digital menu may improve repeat visits.",
                "source_url": None,
                "confidence": "low",
            }
        ],
        "confidence": 0.7,
        "score": 72.5,
        "rubric_breakdown": {"service_fit": 20, "evidence": 15},
        "outreach_angle": "Offer a simple digital menu.",
    }


def _auth_headers(client: TestClient) -> dict[str, str]:
    csrf = client.get("/api/v1/auth/csrf").json()["csrf_token"]
    headers = {"X-CSRF-Token": csrf, "Origin": "http://localhost:5173"}
    response = client.post(
        "/api/v1/auth/login",
        json={"email": TEST_EMAIL, "password": TEST_PASSWORD},
        headers=headers,
    )
    assert response.status_code == 200
    return headers


def test_research_persists_evidence_and_strips_invented_urls(tmp_path) -> None:
    repo = SqliteDevRepository(str(tmp_path / "research.db"))
    lead = repo.create_lead(
        {
            "business_name": "Lagos Grill",
            "category": "Restaurant",
            "location": "Lagos",
            "source_name": "openstreetmap_overpass",
            "source_url": "https://www.openstreetmap.org/node/101",
            "evidence": [
                {
                    "source": "OpenStreetMap (Overpass API)",
                    "source_url": "https://www.openstreetmap.org/node/101",
                }
            ],
        },
        actor_id=TEST_EMAIL,
    )

    service = ResearchService(repo, FakeAI(_valid_payload()))
    run = service.run(lead_id=lead["id"], actor_id=TEST_EMAIL)

    assert run["verified_facts"][0]["source_url"] == "https://www.openstreetmap.org/node/101"
    assert run["verified_facts"][1]["source_url"] is None
    assert run["verified_facts"][1]["confidence"] == "low"
    assert run["score"] == 72.5

    refreshed = repo.get_lead(lead["id"])
    assert refreshed["stage"] == "researched"
    assert refreshed["score"] == 72.5
    assert repo.list_research_runs(lead_id=lead["id"])[0]["id"] == run["id"]


def test_research_rejects_unusable_ai_output(tmp_path) -> None:
    repo = SqliteDevRepository(str(tmp_path / "research_bad.db"))
    lead = repo.create_lead({"business_name": "Bad Output Cafe"}, actor_id=TEST_EMAIL)
    service = ResearchService(repo, FakeAI({"unexpected": "shape"}))

    with pytest.raises(AIResponseError):
        service.run(lead_id=lead["id"], actor_id=TEST_EMAIL)
    assert repo.list_research_runs(lead_id=lead["id"]) == []


def test_research_api_requires_auth_and_returns_503_when_unconfigured(client: TestClient) -> None:
    assert client.post("/api/v1/leads/not-a-lead/research").status_code == 401

    headers = _auth_headers(client)
    lead = client.post(
        "/api/v1/leads",
        headers=headers,
        json={"business_name": "No Key Bistro", "source_url": "https://example.org/bistro"},
    ).json()

    assert (
        client.post(f"/api/v1/leads/{lead['id']}/research", headers=headers).status_code
        == 503
    )


def test_research_api_with_mocked_provider_persists_run(client: TestClient) -> None:
    client.app.dependency_overrides[get_ai_client] = lambda: GroqClient(
        api_key="",
        client=None,
    )
    headers = _auth_headers(client)
    lead = client.post(
        "/api/v1/leads",
        headers=headers,
        json={
            "business_name": "API Research Kitchen",
            "source_url": "https://example.org/api-research",
        },
    ).json()

    client.app.dependency_overrides[get_ai_client] = lambda: FakeAI(_valid_payload())
    researched = client.post(f"/api/v1/leads/{lead['id']}/research", headers=headers)
    assert researched.status_code == 200
    assert researched.json()["recommended_service"] == "Digital menu"

    history = client.get(f"/api/v1/leads/{lead['id']}/research")
    assert history.status_code == 200
    assert len(history.json()["items"]) == 1
