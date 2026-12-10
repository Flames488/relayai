from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.integrations.repository import SqliteDevRepository
from app.main import create_app
from app.security.passwords import hash_password
from app.services.followups import FollowupError, FollowupService
from tests.conftest import TEST_EMAIL, TEST_PASSWORD


def _settings(tmp_path: Path, *, enabled: bool, gate: bool) -> Settings:
    return Settings(
        environment="development",
        session_secret="test-session-secret-minimum-32-characters-long",
        csrf_secret="test-csrf-secret-minimum-32-characters-long",
        cors_origins="http://localhost:5174",
        owner_email=TEST_EMAIL,
        owner_password_hash=hash_password(TEST_PASSWORD),
        followups_enabled=enabled,
        followup_gate_verified=gate,
        max_followups_per_lead=2,
        followup_interval_days=3,
        dev_sqlite_path=str(tmp_path / "followups.db"),
    )


def _lead_with_sent_outbound(repo: SqliteDevRepository) -> dict[str, Any]:
    lead = repo.create_lead(
        {"business_name": "Followup Test Hotel", "contact_email": "hello@followup.example"},
        actor_id=TEST_EMAIL,
    )
    draft = repo.create_draft(
        {
            "lead_id": lead["id"],
            "recipient": "hello@followup.example",
            "subject": "Initial idea",
            "body": "Hi Followup Test Hotel, I'm Emmanuel. A quick initial idea.",
        },
        actor_id=TEST_EMAIL,
    )
    approval = repo.create_approval(
        draft_id=draft["id"], expires_in_minutes=60, actor_id=TEST_EMAIL
    )
    repo.decide_approval(
        approval_id=approval["id"],
        decision="approve",
        approver_type="dashboard",
        approver_id=TEST_EMAIL,
    )
    repo.create_outbound_message(
        {
            "lead_id": lead["id"],
            "draft_id": draft["id"],
            "approval_id": approval["id"],
            "channel": "email",
            "recipient": "hello@followup.example",
            "subject": "Initial idea",
            "body": "Hi Followup Test Hotel, I'm Emmanuel. A quick initial idea.",
            "message_version": 1,
            "idempotency_key": f"send:{draft['id']}:v1",
            "provider": "resend",
            "provider_message_id": "re_followup_1",
            "delivery_status": "sent",
        },
        actor_id=TEST_EMAIL,
    )
    return lead


def test_followups_are_disabled_by_default(tmp_path) -> None:
    repo = SqliteDevRepository(str(tmp_path / "disabled.db"))
    lead = _lead_with_sent_outbound(repo)
    service = FollowupService(repo, _settings(tmp_path, enabled=False, gate=False))
    with pytest.raises(FollowupError, match="disabled"):
        service.schedule(lead_id=lead["id"], actor_id=TEST_EMAIL)


def test_followup_requires_gate_and_sent_email(tmp_path) -> None:
    repo = SqliteDevRepository(str(tmp_path / "gate.db"))
    lead = repo.create_lead(
        {"business_name": "No Send Lodge", "contact_email": "hello@nosend.example"},
        actor_id=TEST_EMAIL,
    )
    service = FollowupService(repo, _settings(tmp_path, enabled=True, gate=True))
    with pytest.raises(FollowupError, match="initial email"):
        service.schedule(lead_id=lead["id"], actor_id=TEST_EMAIL)

    gated = FollowupService(repo, _settings(tmp_path, enabled=True, gate=False))
    with pytest.raises(FollowupError, match="disabled"):
        gated.schedule(lead_id=lead["id"], actor_id=TEST_EMAIL)


def test_followup_steps_limit_reply_and_cancel(tmp_path) -> None:
    repo = SqliteDevRepository(str(tmp_path / "steps.db"))
    lead = _lead_with_sent_outbound(repo)
    service = FollowupService(repo, _settings(tmp_path, enabled=True, gate=True))

    first = service.schedule(lead_id=lead["id"], actor_id=TEST_EMAIL)
    second = service.schedule(lead_id=lead["id"], actor_id=TEST_EMAIL)
    assert first["step_number"] == 1
    assert second["step_number"] == 2
    assert first["status"] == "approval_pending"

    with pytest.raises(FollowupError, match="maximum"):
        service.schedule(lead_id=lead["id"], actor_id=TEST_EMAIL)

    cancelled = service.cancel(
        schedule_id=first["id"], reason="manual", actor_id=TEST_EMAIL
    )
    assert cancelled["status"] == "cancelled"

    repo.record_inbound_message(
        {
            "lead_id": lead["id"],
            "conversation_id": None,
            "sender": "hello@followup.example",
            "recipient": "owner@relay.local",
            "subject": "Re: idea",
            "body": "Interested.",
            "provider_event_id": "followup-reply-1",
            "intent": "interested",
            "classification_confidence": 0.9,
            "raw_payload": {},
            "received_at": "2026-12-10T22:00:00+00:00",
        },
        actor_id="resend_webhook",
    )
    with pytest.raises(FollowupError, match="replied"):
        service.schedule(lead_id=lead["id"], actor_id=TEST_EMAIL)


def test_followup_api_reports_disabled_and_allows_cancellation(tmp_path) -> None:
    app = create_app(settings_override=_settings(tmp_path, enabled=False, gate=False))
    client = TestClient(app)
    csrf = client.get("/api/v1/auth/csrf").json()["csrf_token"]
    headers = {"X-CSRF-Token": csrf, "Origin": "http://localhost:5174"}
    assert client.post(
        "/api/v1/auth/login",
        json={"email": TEST_EMAIL, "password": TEST_PASSWORD},
        headers=headers,
    ).status_code == 200

    lead = _lead_with_sent_outbound(app.state.repository)
    status_response = client.get(f"/api/v1/leads/{lead['id']}/followups")
    assert status_response.status_code == 200
    assert status_response.json()["enabled"] is False

    blocked = client.post(f"/api/v1/leads/{lead['id']}/followups", headers=headers)
    assert blocked.status_code == 409
    assert "disabled" in blocked.json()["detail"].lower()
