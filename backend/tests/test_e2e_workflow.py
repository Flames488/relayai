from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.integrations.deps import get_ai_client, get_resend_client
from app.main import create_app
from app.security.passwords import hash_password
from tests.conftest import TEST_EMAIL, TEST_PASSWORD

WEBHOOK_KEY = b"e2e-webhook-key"
WEBHOOK_SECRET = "whsec_" + base64.b64encode(WEBHOOK_KEY).decode()


class WorkflowAI:
    model = "fake-groq"

    def complete_json(self, *, system_prompt: str, user_prompt: str) -> dict[str, Any]:
        prompt = system_prompt.lower()
        if "research assistant" in prompt:
            return {
                "opportunity_summary": "The restaurant is listed publicly without a website.",
                "recommended_service": "Digital menu",
                "verified_facts": [
                    {
                        "claim": "Listed as a restaurant in Lagos.",
                        "source_url": "https://www.openstreetmap.org/node/999",
                        "confidence": "high",
                    }
                ],
                "hypotheses": [
                    {
                        "claim": "A digital menu may improve browsing.",
                        "source_url": None,
                        "confidence": "low",
                    }
                ],
                "confidence": 0.75,
                "score": 74.0,
                "rubric_breakdown": {"service_fit": 20, "evidence": 15},
                "outreach_angle": "Offer a simple digital menu.",
            }
        if "outreach drafting" in prompt:
            return {
                "subject": "A simpler menu for E2E Kitchen",
                "body": (
                    "Hi E2E Kitchen, I'm Emmanuel. I noticed your restaurant listing in Lagos "
                    "and thought a simple digital menu could help customers browse more easily. "
                    "Would you be open to seeing a short example?"
                ),
                "personalisation_basis": "OpenStreetMap listing shows a Lagos restaurant.",
            }
        if "conversation-intelligence" in prompt:
            return {
                "summary": "The prospect asked to be removed from contact.",
                "suggested_reply": "Understood. I will not contact you again.",
            }
        raise AssertionError(f"Unexpected prompt: {system_prompt[:80]}")


class WorkflowSender:
    def __init__(self) -> None:
        self.calls = 0
        self.received_ids: list[str] = []

    def send_email(
        self, *, to: str, subject: str, body: str, idempotency_key: str
    ) -> dict[str, Any]:
        self.calls += 1
        assert to and subject and body and idempotency_key
        return {"provider_message_id": "re_e2e_1", "status": "sent"}

    def get_received_email(self, email_id: str) -> dict[str, Any]:
        self.received_ids.append(email_id)
        return {
            "id": email_id,
            "text": "Please unsubscribe me and do not contact us again.",
            "html": "<p>Please unsubscribe me and do not contact us again.</p>",
        }


def _settings(tmp_path: Path) -> Settings:
    return Settings(
        environment="development",
        session_secret="test-session-secret-minimum-32-characters-long",
        csrf_secret="test-csrf-secret-minimum-32-characters-long",
        cors_origins="http://localhost:5174",
        owner_email=TEST_EMAIL,
        owner_password_hash=hash_password(TEST_PASSWORD),
        resend_webhook_secret=WEBHOOK_SECRET,
        dev_sqlite_path=str(tmp_path / "e2e.db"),
    )


def _auth_headers(client: TestClient) -> dict[str, str]:
    csrf = client.get("/api/v1/auth/csrf").json()["csrf_token"]
    headers = {"X-CSRF-Token": csrf, "Origin": "http://localhost:5174"}
    login = client.post(
        "/api/v1/auth/login",
        json={"email": TEST_EMAIL, "password": TEST_PASSWORD},
        headers=headers,
    )
    assert login.status_code == 200
    return headers


def _signed(body: bytes, *, message_id: str = "e2e-msg-1") -> dict[str, str]:
    timestamp = str(int(time.time()))
    signed = f"{message_id}.{timestamp}.".encode() + body
    signature = base64.b64encode(
        hmac.new(WEBHOOK_KEY, signed, hashlib.sha256).digest()
    ).decode("ascii")
    return {
        "svix-id": message_id,
        "svix-timestamp": timestamp,
        "svix-signature": f"v1,{signature}",
        "content-type": "application/json",
    }


def test_full_approval_send_and_reply_workflow(tmp_path) -> None:
    ai = WorkflowAI()
    sender = WorkflowSender()
    app = create_app(settings_override=_settings(tmp_path))
    app.dependency_overrides[get_ai_client] = lambda: ai
    app.dependency_overrides[get_resend_client] = lambda: sender
    client = TestClient(app)
    headers = _auth_headers(client)

    lead = client.post(
        "/api/v1/leads",
        headers=headers,
        json={
            "business_name": "E2E Kitchen",
            "category": "Restaurant",
            "location": "Lagos",
            "contact_email": "hello@e2e.example",
            "source_url": "https://www.openstreetmap.org/node/999",
        },
    ).json()

    research = client.post(f"/api/v1/leads/{lead['id']}/research", headers=headers)
    assert research.status_code == 200
    assert research.json()["recommended_service"] == "Digital menu"

    draft = client.post(
        "/api/v1/drafts/generate",
        headers=headers,
        json={"lead_id": lead["id"]},
    )
    assert draft.status_code == 201
    draft_id = draft.json()["id"]

    approval = client.post(
        "/api/v1/approvals",
        headers=headers,
        json={"draft_id": draft_id, "expires_in_minutes": 60},
    )
    assert approval.status_code == 201
    approval_id = approval.json()["id"]
    assert approval.json()["telegram_notified"] is False

    approved = client.post(
        f"/api/v1/approvals/{approval_id}/decide",
        headers=headers,
        json={"decision": "approve"},
    )
    assert approved.status_code == 200

    sent = client.post(f"/api/v1/approvals/{approval_id}/send", headers=headers)
    assert sent.status_code == 200
    assert sent.json()["delivery_status"] == "sent"
    assert sender.calls == 1

    duplicate = client.post(f"/api/v1/approvals/{approval_id}/send", headers=headers)
    assert duplicate.status_code == 409
    assert sender.calls == 1

    payload = {
        "type": "email.received",
        "created_at": "2026-12-10T22:00:00+00:00",
        "data": {
            "email_id": "em_e2e",
            "from": "hello@e2e.example",
            "to": ["owner@relay.local"],
            "subject": "Re: menu idea",
            "text": "Please unsubscribe me and do not contact us again.",
        },
    }
    body = json.dumps(payload).encode()
    reply = client.post("/api/v1/webhooks/resend", content=body, headers=_signed(body))
    assert reply.status_code == 200
    assert reply.json()["result"]["intent"] == "opt_out"
    assert reply.json()["result"]["suppressed"] is True

    detail = client.get(f"/api/v1/leads/{lead['id']}")
    assert detail.json()["lead"]["stage"] == "suppressed"
    assert len(detail.json()["inbound_messages"]) == 1

    metrics = client.get("/api/v1/system/metrics").json()
    assert metrics["messages_sent"] == 1
    assert metrics["replies_received"] == 1
    assert metrics["suppression_total"] == 1

    performance = client.get("/api/v1/system/source-performance")
    assert performance.status_code == 200
    row = performance.json()["items"][0]
    assert row["leads"] == 1
    assert row["sent"] == 1
    assert row["replies"] == 1
    assert row["suppressed"] == 1
