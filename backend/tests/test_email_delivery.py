from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.integrations.deps import get_resend_client
from app.integrations.repository import SqliteDevRepository
from app.integrations.resend_client import EmailDeliveryError
from app.services.email_delivery import EmailDeliveryService, SendBlockedError
from tests.conftest import TEST_EMAIL, TEST_PASSWORD


class FakeSender:
    def __init__(self, *, fail: bool = False) -> None:
        self.fail = fail
        self.calls = 0

    def send_email(self, *, to: str, subject: str, body: str, idempotency_key: str) -> dict[str, Any]:
        self.calls += 1
        assert to and body and idempotency_key
        if self.fail:
            raise EmailDeliveryError("Simulated provider failure.")
        return {"provider_message_id": "re_fake_message_123", "status": "sent"}


def _approved(repo: SqliteDevRepository) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    lead = repo.create_lead(
        {
            "business_name": "Send Test Kitchen",
            "contact_email": "hello@sendtest.example",
            "source_url": "https://example.org/send-test",
        },
        actor_id=TEST_EMAIL,
    )
    draft = repo.create_draft(
        {
            "lead_id": lead["id"],
            "recipient": "hello@sendtest.example",
            "subject": "A simple menu idea",
            "body": "Hi Send Test Kitchen, I'm Emmanuel. Quick idea for your menu.",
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
    return lead, draft, approval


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


def test_send_records_delivery_once_and_consumes_approval(tmp_path) -> None:
    repo = SqliteDevRepository(str(tmp_path / "send_once.db"))
    lead, draft, approval = _approved(repo)
    sender = FakeSender()

    outbound = EmailDeliveryService(repo, sender).send(
        approval_id=approval["id"], actor_id=TEST_EMAIL
    )

    assert sender.calls == 1
    assert outbound["delivery_status"] == "sent"
    assert outbound["provider_message_id"] == "re_fake_message_123"
    assert repo.get_approval(approval["id"])["status"] == "consumed"
    assert repo.get_draft(draft["id"])["status"] == "sent"
    assert repo.get_lead(lead["id"])["stage"] == "contacted"

    with pytest.raises(SendBlockedError, match="approved"):
        EmailDeliveryService(repo, sender).send(
            approval_id=approval["id"], actor_id=TEST_EMAIL
        )
    assert sender.calls == 1


def test_idempotency_returns_existing_outbound_without_resending(tmp_path) -> None:
    repo = SqliteDevRepository(str(tmp_path / "send_idempotent.db"))
    _, draft, approval = _approved(repo)
    key = f"send:{draft['id']}:v1"
    existing = repo.create_outbound_message(
        {
            "lead_id": approval["lead_id"],
            "draft_id": draft["id"],
            "approval_id": approval["id"],
            "channel": "email",
            "recipient": approval["recipient"],
            "subject": approval["exact_subject_snapshot"],
            "body": approval["exact_body_snapshot"],
            "message_version": 1,
            "idempotency_key": key,
            "delivery_status": "sent",
            "provider_message_id": "re_existing",
        },
        actor_id=TEST_EMAIL,
    )
    sender = FakeSender()

    result = EmailDeliveryService(repo, sender).send(
        approval_id=approval["id"], actor_id=TEST_EMAIL
    )
    assert result["id"] == existing["id"]
    assert sender.calls == 0


def test_daily_cap_and_provider_failure_are_recorded(tmp_path) -> None:
    repo = SqliteDevRepository(str(tmp_path / "send_cap.db"))
    _, _, approval = _approved(repo)
    repo.upsert_setting(
        key="daily_caps",
        value={"max_outbound_emails_per_day": 0},
        updated_by=TEST_EMAIL,
    )
    with pytest.raises(SendBlockedError, match="cap"):
        EmailDeliveryService(repo, FakeSender()).send(
            approval_id=approval["id"], actor_id=TEST_EMAIL
        )

    repo.upsert_setting(
        key="daily_caps",
        value={"max_outbound_emails_per_day": 5},
        updated_by=TEST_EMAIL,
    )
    failing = FakeSender(fail=True)
    with pytest.raises(EmailDeliveryError):
        EmailDeliveryService(repo, failing).send(
            approval_id=approval["id"], actor_id=TEST_EMAIL
        )
    row = repo.get_outbound_by_idempotency_key(
        f"send:{approval['draft_id']}:v{approval['approved_message_version']}"
    )
    assert row is not None
    assert row["delivery_status"] == "failed"


def test_send_api_requires_approved_record_and_reports_missing_provider(
    client: TestClient,
) -> None:
    assert client.post("/api/v1/approvals/anything/send").status_code == 401

    client.app.dependency_overrides[get_resend_client] = lambda: FakeSender()
    headers = _auth_headers(client)
    lead = client.post(
        "/api/v1/leads",
        headers=headers,
        json={"business_name": "API Send Kitchen", "contact_email": "hello@apisend.example"},
    ).json()
    draft = client.post(
        "/api/v1/drafts",
        headers=headers,
        json={
            "lead_id": lead["id"],
            "recipient": "hello@apisend.example",
            "subject": "Quick idea",
            "body": "Hi API Send Kitchen, I'm Emmanuel. Quick idea for your menu.",
        },
    ).json()
    approval = client.post(
        "/api/v1/approvals",
        headers=headers,
        json={"draft_id": draft["id"], "expires_in_minutes": 60},
    ).json()

    blocked = client.post(f"/api/v1/approvals/{approval['id']}/send", headers=headers)
    assert blocked.status_code == 409

    client.post(
        f"/api/v1/approvals/{approval['id']}/decide",
        headers=headers,
        json={"decision": "approve"},
    )
    sent = client.post(f"/api/v1/approvals/{approval['id']}/send", headers=headers)
    assert sent.status_code == 200
    assert sent.json()["delivery_status"] == "sent"

    # The same approval cannot be sent twice.
    again = client.post(f"/api/v1/approvals/{approval['id']}/send", headers=headers)
    assert again.status_code == 409
