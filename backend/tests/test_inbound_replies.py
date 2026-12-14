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
from app.integrations.deps import get_resend_client, get_telegram_client
from app.integrations.repository import SqliteDevRepository
from app.integrations.resend_client import EmailDeliveryError, EmailUnavailableError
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


class FakeReceivingClient:
    def __init__(
        self,
        *,
        payload: dict | None = None,
        error: Exception | None = None,
    ) -> None:
        self.payload = payload if payload is not None else {}
        self.error = error
        self.requested_ids: list[str] = []

    def get_received_email(self, email_id: str) -> dict:
        self.requested_ids.append(email_id)
        if self.error is not None:
            raise self.error
        return self.payload


class FakeTelegram:
    def __init__(self) -> None:
        self.messages: list[str] = []

    @property
    def configured(self) -> bool:
        return True

    def send_message(self, *, chat_id: int | str, text: str, reply_markup=None) -> None:
        self.messages.append(text)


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


def _settings(tmp_path: Path, **overrides) -> Settings:
    return Settings(
        environment="development",
        session_secret="test-session-secret-minimum-32-characters-long",
        csrf_secret="test-csrf-secret-minimum-32-characters-long",
        cors_origins="http://localhost:5174",
        owner_email=TEST_EMAIL,
        owner_password_hash=hash_password(TEST_PASSWORD),
        resend_webhook_secret=WEBHOOK_SECRET,
        dev_sqlite_path=str(tmp_path / "inbound.db"),
        **overrides,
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


def _webhook_client(
    tmp_path,
    receiving: FakeReceivingClient,
    *,
    telegram: FakeTelegram | None = None,
    **settings_overrides,
):
    app = create_app(settings_override=_settings(tmp_path, **settings_overrides))
    app.dependency_overrides[get_resend_client] = lambda: receiving
    if telegram is not None:
        app.dependency_overrides[get_telegram_client] = lambda: telegram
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
    return app, client, headers, lead


def _received_payload(*, email_id: str = "em_1", subject: str = "Re: idea") -> dict:
    return {
        "type": "email.received",
        "created_at": "2026-12-10T20:00:00+00:00",
        "data": {
            "email_id": email_id,
            "from": "hello@lead.example",
            "to": ["owner@relay.local"],
            "subject": subject,
        },
    }


def _post_signed(client: TestClient, payload: dict) -> object:
    body = json.dumps(payload).encode("utf-8")
    return client.post("/api/v1/webhooks/resend", content=body, headers=_sign(body))


def test_webhook_retrieves_body_and_processes_once(tmp_path) -> None:
    receiving = FakeReceivingClient(payload={"text": "Please unsubscribe me."})
    app, client, _, lead = _webhook_client(tmp_path, receiving)

    payload = _received_payload()
    body = json.dumps(payload).encode("utf-8")
    signed = _sign(body)

    invalid = client.post(
        "/api/v1/webhooks/resend",
        content=body,
        headers={**signed, "svix-signature": "v1,wrong"},
    )
    assert invalid.status_code == 401
    # Signature verification happens before any Resend API call.
    assert receiving.requested_ids == []

    first = client.post("/api/v1/webhooks/resend", content=body, headers=signed)
    assert first.status_code == 200
    assert receiving.requested_ids == ["em_1"]
    assert first.json()["result"]["intent"] == "opt_out"
    assert first.json()["result"]["matched"] is True

    replay = client.post("/api/v1/webhooks/resend", content=body, headers=signed)
    assert replay.status_code == 200
    assert replay.json()["result"]["duplicate"] is True

    repo = app.state.repository
    assert len(repo.list_inbound_messages(lead_id=lead["id"])) == 1
    assert repo.get_lead(lead["id"])["stage"] == "suppressed"
    assert repo.is_suppressed(channel="email", identifier="hello@lead.example") is True


def test_webhook_html_fallback_is_used_when_text_missing(tmp_path) -> None:
    receiving = FakeReceivingClient(
        payload={"text": None, "html": "<p>Please <b>unsubscribe</b> me.</p>"}
    )
    app, client, _, lead = _webhook_client(tmp_path, receiving)

    response = _post_signed(client, _received_payload())
    assert response.status_code == 200
    assert response.json()["result"]["intent"] == "opt_out"

    messages = app.state.repository.list_inbound_messages(lead_id=lead["id"])
    assert messages[0]["body"] == "Please unsubscribe me."


def test_webhook_retrieval_failure_is_retryable_and_does_not_process(tmp_path) -> None:
    receiving = FakeReceivingClient(error=EmailDeliveryError("Resend timed out."))
    app, client, _, lead = _webhook_client(tmp_path, receiving)

    failed = _post_signed(client, _received_payload())
    assert failed.status_code == 502
    assert receiving.requested_ids == ["em_1"]
    assert app.state.repository.list_inbound_messages(lead_id=lead["id"]) == []
    assert app.state.repository.get_lead(lead["id"])["stage"] == "discovered"

    # Resend retries the same event; the transient failure must not block processing.
    receiving.error = None
    receiving.payload = {"text": "Thanks for the note."}
    retried = _post_signed(client, _received_payload())
    assert retried.status_code == 200
    assert retried.json()["result"]["duplicate"] is False
    assert retried.json()["result"]["matched"] is True


def test_webhook_unavailable_receiving_api_returns_503(tmp_path) -> None:
    receiving = FakeReceivingClient(error=EmailUnavailableError("not configured"))
    _, client, _, _ = _webhook_client(tmp_path, receiving)
    assert _post_signed(client, _received_payload()).status_code == 503


def test_webhook_missing_email_id_is_rejected(tmp_path) -> None:
    receiving = FakeReceivingClient(payload={"text": "unused"})
    _, client, _, _ = _webhook_client(tmp_path, receiving)
    payload = _received_payload()
    payload["data"].pop("email_id")
    assert _post_signed(client, payload).status_code == 422
    assert receiving.requested_ids == []


def test_webhook_empty_body_is_ignored(tmp_path) -> None:
    receiving = FakeReceivingClient(payload={"text": "", "html": None})
    app, client, _, lead = _webhook_client(tmp_path, receiving)

    response = _post_signed(client, _received_payload())
    assert response.status_code == 200
    assert response.json() == {"ok": True, "ignored": True, "reason": "empty_body"}
    assert app.state.repository.list_inbound_messages(lead_id=lead["id"]) == []
    assert app.state.repository.get_lead(lead["id"])["stage"] == "discovered"


def test_telegram_notification_includes_reply_details(tmp_path) -> None:
    receiving = FakeReceivingClient(payload={"text": "Thanks, can we book a call?"})
    telegram = FakeTelegram()
    _, client, _, _ = _webhook_client(
        tmp_path,
        receiving,
        telegram=telegram,
        telegram_bot_token="test-bot-token",
        telegram_allowed_user_ids="12345",
    )

    response = _post_signed(client, _received_payload())
    assert response.status_code == 200
    assert response.json()["result"]["intent"] == "requesting_meeting"
    assert len(telegram.messages) == 1
    message = telegram.messages[0]
    assert "Webhook Reply Cafe" in message
    assert "hello@lead.example" in message
    assert "requesting_meeting" in message
    assert "Thanks, can we book a call?" in message


def test_webhook_reply_cancels_pending_followups(tmp_path) -> None:
    receiving = FakeReceivingClient(payload={"text": "Thanks for the note."})
    app, client, _, lead = _webhook_client(tmp_path, receiving)
    repo = app.state.repository
    created = repo.create_followup_schedule(
        {
            "lead_id": lead["id"],
            "conversation_id": None,
            "step_number": 1,
            "due_at": "2026-12-15T09:00:00+00:00",
            "idempotency_key": "followup:webhook:1",
        },
        actor_id=TEST_EMAIL,
    )

    response = _post_signed(client, _received_payload())
    assert response.status_code == 200
    assert response.json()["result"]["followups_cancelled"] == 1
    schedules = repo.list_followup_schedules(lead_id=lead["id"])
    assert schedules[0]["id"] == created["id"]
    assert schedules[0]["status"] == "cancelled"


def test_resend_client_fetches_received_email() -> None:
    import httpx

    from app.integrations.resend_client import ResendClient

    captured: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["auth"] = request.headers.get("Authorization", "")
        return httpx.Response(
            200,
            json={"id": "em_1", "text": "Hello there", "html": "<p>Hello there</p>"},
        )

    source = ResendClient(
        api_key="re_test_key",
        from_email="owner@relay.example",
        client=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    result = source.get_received_email("em_1")

    assert result["text"] == "Hello there"
    assert captured["url"] == "https://api.resend.com/emails/receiving/em_1"
    assert captured["auth"] == "Bearer re_test_key"


def test_resend_client_retrieval_failure_and_missing_config() -> None:
    import httpx

    from app.integrations.resend_client import ResendClient

    failing = ResendClient(
        api_key="re_test_key",
        from_email="owner@relay.example",
        max_retries=0,
        client=httpx.Client(
            transport=httpx.MockTransport(lambda request: httpx.Response(500, json={}))
        ),
    )
    try:
        failing.get_received_email("em_1")
        raise AssertionError("Expected EmailDeliveryError")
    except EmailDeliveryError:
        pass

    unconfigured = ResendClient(api_key="", from_email="")
    try:
        unconfigured.get_received_email("em_1")
        raise AssertionError("Expected EmailUnavailableError")
    except EmailUnavailableError:
        pass
