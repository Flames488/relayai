from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.integrations.repository import SqliteDevRepository
from app.main import create_app
from app.security.passwords import hash_password
from app.services.email_delivery import EmailDeliveryService
from app.services.system_control import SystemPausedError
from app.services.telegram_approvals import TelegramApprovalService
from tests.conftest import TEST_EMAIL, TEST_PASSWORD

ALLOWED_ID = 111


class FakeSender:
    def send_email(
        self, *, to: str, subject: str, body: str, idempotency_key: str
    ) -> dict[str, Any]:
        return {"provider_message_id": "re_pause_1", "status": "sent"}


class FakeTelegram:
    configured = True

    def send_message(
        self, *, chat_id: int | str, text: str, reply_markup: dict[str, Any] | None = None
    ) -> None:
        pass

    def answer_callback(self, *, callback_query_id: str, text: str) -> None:
        pass


def _settings(tmp_path: Path) -> Settings:
    return Settings(
        environment="development",
        session_secret="test-session-secret-minimum-32-characters-long",
        csrf_secret="test-csrf-secret-minimum-32-characters-long",
        cors_origins="http://localhost:5174",
        owner_email=TEST_EMAIL,
        owner_password_hash=hash_password(TEST_PASSWORD),
        telegram_bot_token="123456:test-token",
        telegram_webhook_secret="telegram-secret",
        telegram_allowed_user_ids=str(ALLOWED_ID),
        dev_sqlite_path=str(tmp_path / "pause.db"),
    )


def _approved(repo: SqliteDevRepository) -> dict[str, Any]:
    lead = repo.create_lead(
        {"business_name": "Pause Test Hotel", "contact_email": "hello@pause.example"},
        actor_id=TEST_EMAIL,
    )
    draft = repo.create_draft(
        {
            "lead_id": lead["id"],
            "recipient": "hello@pause.example",
            "subject": "Initial idea",
            "body": "Hi Pause Test Hotel, I'm Emmanuel. A quick initial idea.",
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
    return approval


def test_emergency_pause_blocks_sending(tmp_path) -> None:
    repo = SqliteDevRepository(str(tmp_path / "pause_send.db"))
    approval = _approved(repo)
    assert repo.is_system_paused() is False

    repo.set_system_paused(paused=True, reason="pilot review", actor_id=TEST_EMAIL)
    assert repo.is_system_paused() is True

    with pytest.raises(SystemPausedError, match="paused"):
        EmailDeliveryService(repo, FakeSender()).send(
            approval_id=approval["id"], actor_id=TEST_EMAIL
        )

    repo.set_system_paused(paused=False, reason="resume", actor_id=TEST_EMAIL)
    assert repo.is_system_paused() is False


def test_telegram_pause_and_resume_commands(tmp_path) -> None:
    repo = SqliteDevRepository(str(tmp_path / "pause_telegram.db"))
    settings = _settings(tmp_path)
    service = TelegramApprovalService(
        repo=repo, telegram=FakeTelegram(), settings=settings
    )

    def message(text: str) -> dict[str, Any]:
        return {
            "message": {
                "message_id": 1,
                "from": {"id": ALLOWED_ID, "is_bot": False},
                "chat": {"id": ALLOWED_ID},
                "text": text,
            }
        }

    assert service.handle_update(message("/pause"))["handled"] is True
    assert repo.is_system_paused() is True
    assert service.handle_update(message("/resume"))["handled"] is True
    assert repo.is_system_paused() is False


def test_settings_api_can_pause_and_resume(tmp_path) -> None:
    app = create_app(settings_override=_settings(tmp_path))
    client = TestClient(app)
    csrf = client.get("/api/v1/auth/csrf").json()["csrf_token"]
    headers = {"X-CSRF-Token": csrf, "Origin": "http://localhost:5174"}
    assert client.post(
        "/api/v1/auth/login",
        json={"email": TEST_EMAIL, "password": TEST_PASSWORD},
        headers=headers,
    ).status_code == 200

    paused = client.put(
        "/api/v1/settings/system_control",
        headers=headers,
        json={"value": {"paused": True, "reason": "manual test"}},
    )
    assert paused.status_code == 200
    assert paused.json()["value"]["paused"] is True
    assert app.state.repository.is_system_paused() is True
    readiness = client.get("/api/v1/system/readiness")
    assert readiness.status_code == 200
    assert readiness.json()["paused"] is True
