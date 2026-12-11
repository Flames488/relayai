from __future__ import annotations

from typing import Any

import pytest

from app.integrations.groq_client import AIResponseError
from app.integrations.repository import SqliteDevRepository
from app.services.outreach import OutreachGenerationError, OutreachService
from tests.conftest import TEST_EMAIL


class FakeAI:
    model = "fake-groq"

    def __init__(self, payload: dict[str, Any]) -> None:
        self.payload = payload

    def complete_json(self, *, system_prompt: str, user_prompt: str) -> dict[str, Any]:
        assert "short" in system_prompt.lower() or "40-90" in system_prompt
        return self.payload


def _lead(
    repo: SqliteDevRepository, *, email: str | None, name: str = "Lagos Grill"
) -> dict[str, Any]:
    return repo.create_lead(
        {
            "business_name": name,
            "category": "Restaurant",
            "location": "Lagos",
            "contact_email": email,
            "source_url": f"https://www.openstreetmap.org/node/{abs(hash(name)) % 100000}",
        },
        actor_id=TEST_EMAIL,
    )


def _research(repo: SqliteDevRepository, lead_id: str) -> None:
    repo.create_research_run(
        {
            "lead_id": lead_id,
            "model": "fake-groq",
            "verified_facts": [
                {
                    "claim": "Listed as a restaurant in Lagos.",
                    "source_url": "https://www.openstreetmap.org/node/101",
                    "confidence": "high",
                }
            ],
            "hypotheses": [],
            "opportunity_summary": "A digital menu could help customers browse.",
            "recommended_service": "Digital menu",
            "confidence": 0.7,
            "rubric_breakdown": {"service_fit": 20},
            "score": 72.0,
        },
        actor_id=TEST_EMAIL,
    )


def _payload(body: str) -> dict[str, Any]:
    return {
        "subject": "A simpler menu for Lagos Grill",
        "body": body,
        "personalisation_basis": "OpenStreetMap listing shows a restaurant with no website.",
    }


def test_generation_requires_contact_email_and_research(tmp_path) -> None:
    repo = SqliteDevRepository(str(tmp_path / "outreach_guards.db"))
    service = OutreachService(repo, FakeAI(_payload("x " * 30)))

    no_email = _lead(repo, email=None)
    with pytest.raises(OutreachGenerationError, match="contact email"):
        service.generate(lead_id=no_email["id"], actor_id=TEST_EMAIL)

    with_email = _lead(repo, email="hello@lagosgrill.example", name="Lagos Grill Email")
    with pytest.raises(OutreachGenerationError, match="research"):
        service.generate(lead_id=with_email["id"], actor_id=TEST_EMAIL)


def test_generation_creates_version_one_draft(tmp_path) -> None:
    repo = SqliteDevRepository(str(tmp_path / "outreach_ok.db"))
    lead = _lead(repo, email="hello@lagosgrill.example")
    _research(repo, lead["id"])

    body = (
        "Hi Lagos Grill, I'm Emmanuel. I noticed your restaurant is listed in Lagos without "
        "a website. A simple digital menu could make it easier for customers to browse and "
        "decide what to order. Would you be open to seeing a short example?"
    )
    service = OutreachService(repo, FakeAI(_payload(body)))
    draft = service.generate(lead_id=lead["id"], actor_id=TEST_EMAIL)

    assert draft["version"] == 1
    assert draft["status"] == "needs_review"
    assert draft["recipient"] == "hello@lagosgrill.example"
    assert draft["body"] == body


def test_generation_rejects_short_or_placeholder_messages(tmp_path) -> None:
    repo = SqliteDevRepository(str(tmp_path / "outreach_bad.db"))
    lead = _lead(repo, email="hello@lagosgrill.example")
    _research(repo, lead["id"])

    with pytest.raises(AIResponseError, match="20-120 words"):
        OutreachService(repo, FakeAI(_payload("Too short."))).generate(
            lead_id=lead["id"], actor_id=TEST_EMAIL
        )

    placeholder = "Hi [Business Name], I'm Emmanuel. " + "This is a useful message. " * 5
    with pytest.raises(AIResponseError, match="placeholders"):
        OutreachService(repo, FakeAI(_payload(placeholder))).generate(
            lead_id=lead["id"], actor_id=TEST_EMAIL
        )
