from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.integrations.deps import get_telegram_client
from app.main import create_app
from app.security.passwords import hash_password
from tests.conftest import TEST_EMAIL, TEST_PASSWORD

SECRET = "telegram-test-webhook-secret"
ALLOWED_ID = 111


class FakeTelegram:
    configured = True

    def __init__(self) -> None:
        self.messages: list[dict[str, Any]] = []
        self.answers: list[dict[str, Any]] = []
        self.approvals: list[dict[str, Any]] = []

    def send_message(
        self, *, chat_id: int | str, text: str, reply_markup: dict[str, Any] | None = None
    ) -> None:
        self.messages.append({"chat_id": chat_id, "text": text, "reply_markup": reply_markup})

    def answer_callback(self, *, callback_query_id: str, text: str) -> None:
        self.answers.append({"callback_query_id": callback_query_id, "text": text})

    def send_approval_request(
        self, *, chat_id: int | str, approval: dict[str, Any], lead: dict[str, Any]
    ) -> None:
        self.approvals.append({"chat_id": chat_id, "approval": approval, "lead": lead})


def _telegram_client(tmp_path: Path) -> tuple[TestClient, FakeTelegram]:
    settings = Settings(
        environment="development",
        session_secret="test-session-secret-minimum-32-characters-long",
        csrf_secret="test-csrf-secret-minimum-32-characters-long",
        cors_origins="http://localhost:5174",
        owner_email=TEST_EMAIL,
        owner_password_hash=hash_password(TEST_PASSWORD),
        telegram_bot_token="123456:test-token",
        telegram_webhook_secret=SECRET,
        telegram_allowed_user_ids=f"{ALLOWED_ID},222",
        frontend_base_url="http://localhost:5174",
        dev_sqlite_path=str(tmp_path / "telegram.db"),
    )
    fake = FakeTelegram()
    app = create_app(settings_override=settings)
    app.dependency_overrides[get_telegram_client] = lambda: fake
    return TestClient(app), fake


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


def _pending_approval(client: TestClient, headers: dict[str, str]) -> tuple[str, str]:
    lead = client.post(
        "/api/v1/leads",
        headers=headers,
        json={"business_name": "Telegram Test Kitchen", "contact_email": "hello@telegram.example"},
    ).json()
    draft = client.post(
        "/api/v1/drafts",
        headers=headers,
        json={
            "lead_id": lead["id"],
            "recipient": "hello@telegram.example",
            "subject": "A quick idea",
            "body": "Hi Telegram Test Kitchen, I'm Emmanuel. A quick idea for your menu.",
        },
    ).json()
    approval = client.post(
        "/api/v1/approvals",
        headers=headers,
        json={"draft_id": draft["id"], "expires_in_minutes": 60},
    ).json()
    return lead["id"], approval["id"]


def _callback(
    approval_id: str, *, user_id: int = ALLOWED_ID, action: str = "approve"
) -> dict[str, Any]:
    return {
        "update_id": 1,
        "callback_query": {
            "id": "callback-1",
            "from": {"id": user_id, "is_bot": False},
            "message": {"message_id": 10, "chat": {"id": user_id}},
            "data": f"{action}:{approval_id}",
        },
    }


def test_webhook_rejects_missing_or_wrong_secret(tmp_path) -> None:
    client, _ = _telegram_client(tmp_path)
    payload = _callback("00000000-0000-0000-0000-000000000000")
    assert client.post("/api/v1/telegram/webhook", json=payload).status_code == 403
    assert (
        client.post(
            "/api/v1/telegram/webhook",
            json=payload,
            headers={"X-Telegram-Bot-Api-Secret-Token": "wrong"},
        ).status_code
        == 403
    )


def test_approval_creation_notifies_allowlisted_chat(tmp_path) -> None:
    client, fake = _telegram_client(tmp_path)
    headers = _auth_headers(client)
    _pending_approval(client, headers)

    assert len(fake.approvals) >= 2
    assert {item["chat_id"] for item in fake.approvals} == {str(ALLOWED_ID), "222"}
    assert fake.approvals[0]["lead"]["business_name"] == "Telegram Test Kitchen"


def test_unallowlisted_callback_is_ignored(tmp_path) -> None:
    client, fake = _telegram_client(tmp_path)
    headers = _auth_headers(client)
    _, approval_id = _pending_approval(client, headers)

    response = client.post(
        "/api/v1/telegram/webhook",
        json=_callback(approval_id, user_id=999),
        headers={"X-Telegram-Bot-Api-Secret-Token": SECRET},
    )
    assert response.status_code == 200
    assert response.json()["result"]["handled"] is False
    assert fake.answers == []
    pending = client.get("/api/v1/approvals", params={"status": "pending"}).json()
    assert any(item["id"] == approval_id for item in pending)


def test_allowlisted_callback_approves_once_and_replay_is_rejected(tmp_path) -> None:
    client, fake = _telegram_client(tmp_path)
    headers = _auth_headers(client)
    _, approval_id = _pending_approval(client, headers)

    first = client.post(
        "/api/v1/telegram/webhook",
        json=_callback(approval_id),
        headers={"X-Telegram-Bot-Api-Secret-Token": SECRET},
    )
    assert first.status_code == 200
    assert first.json()["result"]["reason"] == "approve"
    assert any("Approved exact version" in item["text"] for item in fake.messages)

    approved = client.get("/api/v1/approvals", params={"status": "approved"}).json()
    record = next(item for item in approved if item["id"] == approval_id)
    assert record["approver_type"] == "telegram"
    assert record["approver_id"] == str(ALLOWED_ID)

    replay = client.post(
        "/api/v1/telegram/webhook",
        json=_callback(approval_id),
        headers={"X-Telegram-Bot-Api-Secret-Token": SECRET},
    )
    assert replay.status_code == 200
    assert replay.json()["result"]["reason"] == "conflict"
    approved_after = client.get("/api/v1/approvals", params={"status": "approved"}).json()
    assert sum(item["id"] == approval_id for item in approved_after) == 1


def test_edit_callback_links_to_the_lead_record(tmp_path) -> None:
    client, fake = _telegram_client(tmp_path)
    headers = _auth_headers(client)
    lead_id, approval_id = _pending_approval(client, headers)

    response = client.post(
        "/api/v1/telegram/webhook",
        json=_callback(approval_id, action="edit"),
        headers={"X-Telegram-Bot-Api-Secret-Token": SECRET},
    )
    assert response.status_code == 200
    assert response.json()["result"]["reason"] == "edit_redirect"
    assert any(f"/app/leads/{lead_id}" in item["text"] for item in fake.messages)
    assert not any(f"/app/leads/{approval_id}" in item["text"] for item in fake.messages)


def test_pending_command_returns_real_records(tmp_path) -> None:
    client, fake = _telegram_client(tmp_path)
    headers = _auth_headers(client)
    _pending_approval(client, headers)

    response = client.post(
        "/api/v1/telegram/webhook",
        json={
            "update_id": 2,
            "message": {
                "message_id": 11,
                "from": {"id": ALLOWED_ID, "is_bot": False},
                "chat": {"id": ALLOWED_ID},
                "text": "/pending",
            },
        },
        headers={"X-Telegram-Bot-Api-Secret-Token": SECRET},
    )
    assert response.status_code == 200
    assert any("Telegram Test Kitchen" in item["text"] for item in fake.messages)
