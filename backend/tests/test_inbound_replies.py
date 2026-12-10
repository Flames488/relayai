from __future__ import annotations

import base64
import hashlib
import hmac
import json
import sqlite3
import time
from pathlib import Path

from fastapi.testclient import TestClient

from app.api.v1.webhooks_resend import verify_svix_signature
from app.core.config import Settings
from app.integrations.repository import SqliteDevRepository
from app.main import create_app
from app.security.passwords import hash_password
from app.services.inbound_replies import (
    InboundEmailEvent,
    InboundReplyService,
    classify_intent,
)
from tests.conftest import TEST_EMAIL, TEST_PASSWORD

WEBHOOK_KEY = b"relay-webhook-test-key"
WEBHOOK_SECRET = "whsec_" + base64.b64encode(WEBHOOK_KEY).decode()


def _event(
    *,
    event_id: str = "evt_1",
    sender: str = "hello@lead.example",
    match_email: str | None = None,
    subject: str = "Re: your idea",
    body: str = "No thanks, not interested.",
    event_type: str = "email.received",
) -> InboundEmailEvent:
    return InboundEmailEvent(
        provider_event_id=event_id,
        sender=sender,
        match_email=match_email or sender,
        recipient="owner@relay.local",
        subject=subject,
        body=body,
        event_type=event_type,
        received_at="2026-12-10T20:00:00+00:00",
        raw_payload={"type": event_type},
    )


def _settings(tmp_path: Path) -> Settings:
    return Settings(
        environment="development",
        session_secret="test-session-secret-minimum-32-characters-long",
        csrf_secret="test-csrf-secret-minimum-32-characters-long",
        cors_origins="http://localhost:5174",
        owner_email=TEST_EMAIL,
        owner_password_hash=hash_password(TEST_PASSWORD),
        resend_webhook_secret=WEBHOOK_SECRET,
        dev_sqlite_path=str(tmp_path / "inbound.db"),
    )


def _sign(
    body: bytes, *, message_id: str = "msg_1", timestamp: str | None = None
) -> dict[str, str]:
    ts = timestamp or str(int(time.time()))
    signed = f"{message_id}.{ts}.".encode() + body
    signature = base64.b64encode(
        hmac.new(WEBHOOK_KEY, signed, hashlib.sha256).digest()
    ).decode("ascii")
    return {
        "svix-id": message_id,
        "svix-timestamp": ts,
        "svix-signature": f"v1,{signature}",
        "content-type": "application/json",
    }


def test_classify_intent_covers_core_replies() -> None:
    assert (
        classify_intent(event_type="email.received", subject="", body="unsubscribe")[0]
        == "opt_out"
    )
    assert (
        classify_intent(event_type="email.received", subject="", body="Not interested")[0]
        == "not_interested"
    )
    assert (
        classify_intent(event_type="email.received", subject="", body="Can we book a call?")[0]
        == "requesting_meeting"
    )
    assert (
        classify_intent(event_type="email.received", subject="", body="How much does it cost?")[0]
        == "asking_about_price"
    )
    assert classify_intent(event_type="email.bounced", subject="", body="")[0] == "bounce"
    assert classify_intent(event_type="email.received", subject="", body="Hello there")[0] == "unclear"


def test_svix_signature_accepts_valid_and_rejects_wrong_or_stale() -> None:
    body = b'{"type":"email.received"}'
    now = time.time()
    headers = _sign(body, timestamp=str(int(now)))
    assert verify_svix_signature(
        secret=WEBHOOK_SECRET,
        message_id=headers["svix-id"],
        timestamp=headers["svix-timestamp"],
        signature_header=headers["svix-signature"],
        body=body,
        now=now,
    )
    assert not verify_svix_signature(
        secret=WEBHOOK_SECRET,
        message_id=headers["svix-id"],
        timestamp=headers["svix-timestamp"],
        signature_header="v1,wrong",
        body=body,
        now=now,
    )
    assert not verify_svix_signature(
        secret=WEBHOOK_SECRET,
        message_id=headers["svix-id"],
        timestamp=str(int(now - 3600)),
        signature_header=headers["svix-signature"],
        body=body,
        now=now,
    )


def test_reply_suppresses_lead_and_cancels_followups(tmp_path) -> None:
    db_path = tmp_path / "service.db"
    repo = SqliteDevRepository(str(db_path))
    lead = repo.create_lead(
        {
            "business_name": "Reply Test Kitchen",
            "contact_email": "hello@lead.example",
        },
        actor_id=TEST_EMAIL,
    )
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO follow_up_schedules (
              id, lead_id, conversation_id, step_number, due_at, status,
              idempotency_key, created_at, updated_at
            ) VALUES ('f1', ?, NULL, 1, '2026-12-11T00:00:00+00:00', 'scheduled',
                      'follow:1', '2026-12-10T00:00:00+00:00', '2026-12-10T00:00:00+00:00')
            """,
            (lead["id"],),
        )
        conn.commit()

    settings = _settings(tmp_path)
    service = InboundReplyService(repo=repo, telegram=None, settings=settings)
    result = service.process(_event())

    assert result["matched"] is True
    assert result["intent"] == "not_interested"
    assert result["suppressed"] is True
    assert result["followups_cancelled"] == 1
    assert repo.get_lead(lead["id"])["stage"] == "suppressed"
    assert repo.is_suppressed(channel="email", identifier="hello@lead.example") is True
    conversation = repo.get_conversation(lead["id"])
    assert conversation is not None and conversation["status"] == "not_interested"
    assert len(repo.list_inbound_messages(lead_id=lead["id"])) == 1


def test_duplicate_event_is_idempotent(tmp_path) -> None:
    repo = SqliteDevRepository(str(tmp_path / "duplicate.db"))
    repo.create_lead(
        {"business_name": "Duplicate Reply Cafe", "contact_email": "hello@lead.example"},
        actor_id=TEST_EMAIL,
    )
    settings = _settings(tmp_path)
    service = InboundReplyService(repo=repo, telegram=None, settings=settings)

    first = service.process(_event(event_id="same-event"))
    second = service.process(_event(event_id="same-event"))

    assert first["duplicate"] is False
    assert second["duplicate"] is True
    lead = repo.find_lead_by_email("hello@lead.example")
    assert len(repo.list_inbound_messages(lead_id=lead["id"])) == 1


def test_unclear_reply_cancels_followups_without_suppression(tmp_path) -> None:
    repo = SqliteDevRepository(str(tmp_path / "unclear.db"))
    lead = repo.create_lead(
        {"business_name": "Unclear Reply Hotel", "contact_email": "hello@lead.example"},
        actor_id=TEST_EMAIL,
    )
    settings = _settings(tmp_path)
    service = InboundReplyService(repo=repo, telegram=None, settings=settings)
    result = service.process(_event(body="Thanks for the note."))

    assert result["intent"] == "unclear"
    assert result["suppressed"] is False
    assert repo.get_lead(lead["id"])["stage"] == "replied"


def test_bounce_matches_recipient_and_suppresses(tmp_path) -> None:
    repo = SqliteDevRepository(str(tmp_path / "bounce.db"))
    repo.create_lead(
        {"business_name": "Bounce Test Hotel", "contact_email": "hello@lead.example"},
        actor_id=TEST_EMAIL,
    )
    settings = _settings(tmp_path)
    service = InboundReplyService(repo=repo, telegram=None, settings=settings)
    result = service.process(
        _event(
            event_id="bounce-1",
            sender="mailer-daemon@example.com",
            match_email="hello@lead.example",
            body="",
            event_type="email.bounced",
        )
    )
    assert result["intent"] == "bounce"
    assert result["suppressed"] is True
    assert repo.is_suppressed(channel="email", identifier="hello@lead.example") is True


def test_resend_webhook_verifies_signature_and_processes_once(tmp_path) -> None:
    app = create_app(settings_override=_settings(tmp_path))
    client = TestClient(app)
    headers = {
        "X-CSRF-Token": client.get("/api/v1/auth/csrf").json()["csrf_token"],
        "Origin": "http://localhost:5174",
    }
    login = client.post(
        "/api/v1/auth/login",
        json={"email": TEST_EMAIL, "password": TEST_PASSWORD},
        headers=headers,
    )
    assert login.status_code == 200
    lead = client.post(
        "/api/v1/leads",
        headers=headers,
        json={"business_name": "Webhook Reply Cafe", "contact_email": "hello@lead.example"},
    ).json()

    payload = {
        "type": "email.received",
        "created_at": "2026-12-10T20:00:00+00:00",
        "data": {
            "email_id": "em_1",
            "from": "hello@lead.example",
            "to": ["owner@relay.local"],
            "subject": "Re: idea",
            "text": "Please unsubscribe me.",
        },
    }
    body = json.dumps(payload).encode("utf-8")
    signed = _sign(body)

    invalid = client.post(
        "/api/v1/webhooks/resend",
        content=body,
        headers={**signed, "svix-signature": "v1,wrong"},
    )
    assert invalid.status_code == 401

    first = client.post("/api/v1/webhooks/resend", content=body, headers=signed)
    assert first.status_code == 200
    assert first.json()["result"]["intent"] == "opt_out"
    assert first.json()["result"]["matched"] is True

    replay = client.post("/api/v1/webhooks/resend", content=body, headers=signed)
    assert replay.status_code == 200
    assert replay.json()["result"]["duplicate"] is True

    detail = client.get(f"/api/v1/leads/{lead['id']}")
    assert detail.json()["lead"]["stage"] == "suppressed"

    conversations = client.get("/api/v1/conversations")
    assert conversations.status_code == 200
    thread = conversations.json()["items"][0]
    assert thread["lead_id"] == lead["id"]
    assert thread["inbound_count"] == 1
    assert thread["last_intent"] == "opt_out"

    metrics = client.get("/api/v1/system/metrics")
    assert metrics.status_code == 200
    assert metrics.json()["replies_received"] == 1
    assert metrics.json()["suppression_total"] == 1
