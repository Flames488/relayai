from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.integrations.deps import get_ai_client
from app.integrations.groq_client import AIResponseError
from app.integrations.repository import SqliteDevRepository
from app.main import create_app
from app.security.passwords import hash_password
from app.services.conversation_intelligence import ConversationIntelligenceService
from app.services.outbox import DurableOutboxService
from tests.conftest import TEST_EMAIL, TEST_PASSWORD


class FakeAI:
    model = "fake-groq"

    def __init__(self, payload: dict[str, Any]) -> None:
        self.payload = payload

    def complete_json(self, *, system_prompt: str, user_prompt: str) -> dict[str, Any]:
        assert "never sent automatically" in system_prompt.lower()
        return self.payload


def _seed_conversation(repo: SqliteDevRepository) -> dict[str, Any]:
    lead = repo.create_lead(
        {"business_name": "Thread Test Hotel", "contact_email": "hello@thread.example"},
        actor_id=TEST_EMAIL,
    )
    conversation = repo.get_or_create_conversation(lead_id=lead["id"])
    repo.record_inbound_message(
        {
            "lead_id": lead["id"],
            "conversation_id": conversation["id"],
            "sender": "hello@thread.example",
            "recipient": "owner@relay.local",
            "subject": "Re: booking idea",
            "body": "Can you share pricing and a meeting time?",
            "provider_event_id": "thread-evt-1",
            "intent": "asking_about_price",
            "classification_confidence": 0.9,
            "raw_payload": {},
            "received_at": "2026-12-10T20:00:00+00:00",
        },
        actor_id="resend_webhook",
    )
    return lead


def _payload() -> dict[str, Any]:
    return {
        "summary": "The hotel asked for pricing and a meeting time.",
        "suggested_reply": (
            "Thanks for the reply. I can share a short overview and suggest two times for a "
            "call; pricing depends on scope and stays with Emmanuel."
        ),
    }


def _settings(tmp_path: Path) -> Settings:
    return Settings(
        environment="development",
        session_secret="test-session-secret-minimum-32-characters-long",
        csrf_secret="test-csrf-secret-minimum-32-characters-long",
        cors_origins="http://localhost:5174",
        owner_email=TEST_EMAIL,
        owner_password_hash=hash_password(TEST_PASSWORD),
        dev_sqlite_path=str(tmp_path / "intelligence.db"),
    )


def _auth_headers(client: TestClient) -> dict[str, str]:
    csrf = client.get("/api/v1/auth/csrf").json()["csrf_token"]
    headers = {"X-CSRF-Token": csrf, "Origin": "http://localhost:5174"}
    response = client.post(
        "/api/v1/auth/login",
        json={"email": TEST_EMAIL, "password": TEST_PASSWORD},
        headers=headers,
    )
    assert response.status_code == 200
    return headers


def test_analysis_persists_summary_and_suggested_reply(tmp_path) -> None:
    repo = SqliteDevRepository(str(tmp_path / "analysis.db"))
    lead = _seed_conversation(repo)
    service = ConversationIntelligenceService(repo, FakeAI(_payload()))

    result = service.analyze(lead_id=lead["id"], actor_id=TEST_EMAIL)

    assert result["summary"].startswith("The hotel")
    conversation = repo.get_conversation(lead["id"])
    assert conversation is not None
    assert conversation["ai_summary"] == result["summary"]
    assert conversation["suggested_reply"] == result["suggested_reply"]


def test_invalid_analysis_output_is_rejected(tmp_path) -> None:
    repo = SqliteDevRepository(str(tmp_path / "analysis_bad.db"))
    lead = _seed_conversation(repo)
    service = ConversationIntelligenceService(repo, FakeAI({"unexpected": "shape"}))

    with pytest.raises(AIResponseError):
        service.analyze(lead_id=lead["id"], actor_id=TEST_EMAIL)
    conversation = repo.get_conversation(lead["id"])
    assert conversation is not None and conversation["ai_summary"] == ""


def test_analysis_and_agent_status_apis(tmp_path) -> None:
    app = create_app(settings_override=_settings(tmp_path))
    client = TestClient(app)
    headers = _auth_headers(client)
    repo = app.state.repository
    lead = _seed_conversation(repo)

    unconfigured = client.post(
        f"/api/v1/conversations/{lead['id']}/analyze", headers=headers
    )
    assert unconfigured.status_code == 503

    app.dependency_overrides[get_ai_client] = lambda: FakeAI(_payload())
    analysed = client.post(f"/api/v1/conversations/{lead['id']}/analyze", headers=headers)
    assert analysed.status_code == 200
    assert analysed.json()["suggested_reply"].startswith("Thanks")

    DurableOutboxService(repo).enqueue(
        task_type="send_followup",
        idempotency_key="followup:test:1",
        payload={"lead_id": lead["id"]},
    )
    status_response = client.get("/api/v1/agents/status")
    assert status_response.status_code == 200
    body = status_response.json()
    assert body["worker_enabled"] is False
    assert body["summary"]["queued"] == 1
    assert body["tasks"][0]["task_type"] == "send_followup"
