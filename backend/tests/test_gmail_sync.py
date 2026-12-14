from __future__ import annotations

import base64
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.integrations.deps import get_google_oauth_client, get_telegram_client
from app.integrations.google_oauth import (
    GMAIL_READONLY_SCOPE,
    GmailApiError,
    GoogleOAuthClient,
    GoogleOAuthError,
)
from app.integrations.repository import SqliteDevRepository
from app.main import create_app
from app.security.passwords import hash_password
from app.security.token_crypto import encrypt_token
from app.services.gmail_sync import GmailSyncService
from tests.conftest import TEST_EMAIL, TEST_PASSWORD

FERNET_KEY = Fernet.generate_key().decode()
REFRESH_TOKEN = "refresh-token-secret-value"
CURRENT_TOKEN = "sync-token-current"
OLD_TOKEN = "sync-token-previous"


def _settings(tmp_path: Path, **overrides: Any) -> Settings:
    values: dict[str, Any] = {
        "environment": "development",
        "session_secret": "test-session-secret-minimum-32-characters-long",
        "csrf_secret": "test-csrf-secret-minimum-32-characters-long",
        "cors_origins": "http://localhost:5174",
        "owner_email": TEST_EMAIL,
        "owner_password_hash": hash_password(TEST_PASSWORD),
        "telegram_bot_token": "test-bot-token",
        "telegram_allowed_user_ids": "12345",
        "gmail_token_encryption_key": FERNET_KEY,
        "google_oauth_client_id": "cid",
        "google_oauth_client_secret": "csecret",
        "google_oauth_redirect_uri": "https://relay.example/api/v1/integrations/gmail/callback",
        "gmail_sync_token": CURRENT_TOKEN,
        "gmail_sync_previous_token": OLD_TOKEN,
        "dev_sqlite_path": str(tmp_path / "sync.db"),
    }
    values.update(overrides)
    return Settings(**values)


class FakeTelegram:
    def __init__(self) -> None:
        self.messages: list[str] = []

    @property
    def configured(self) -> bool:
        return True

    def send_message(self, *, chat_id: int | str, text: str, reply_markup=None) -> None:
        self.messages.append(text)

    def send_approval_request(self, *, chat_id: int | str, approval, lead) -> None:
        pass


class FakeGmail:
    def __init__(self) -> None:
        self.refresh_error: Exception | None = None
        self.history_error: Exception | None = None
        self.history_response: dict[str, Any] = {"history": []}
        self.list_response: dict[str, Any] = {}
        self.messages: dict[str, dict[str, Any]] = {}
        self.message_errors: dict[str, Exception] = {}
        self.history_calls: list[str] = []
        self.list_calls: list[str] = []
        self.history_at_start = "200"

    def refresh_access_token(self, *, refresh_token: str) -> dict[str, Any]:
        if self.refresh_error is not None:
            raise self.refresh_error
        assert refresh_token == REFRESH_TOKEN
        return {"access_token": "access-token-secret-value"}

    def get_history_id(self, *, access_token: str) -> str:
        return self.history_at_start

    def list_history(
        self,
        *,
        access_token: str,
        start_history_id: str,
        page_token=None,
        max_results=100,
    ):
        self.history_calls.append(start_history_id)
        if self.history_error is not None:
            raise self.history_error
        return self.history_response

    def list_messages(
        self, *, access_token: str, query: str, max_results: int = 50, page_token=None
    ):
        self.list_calls.append(query)
        return self.list_response

    def get_message(self, *, access_token: str, message_id: str) -> dict[str, Any]:
        if message_id in self.message_errors:
            raise self.message_errors[message_id]
        return self.messages[message_id]


def _encode(text: str) -> str:
    return base64.urlsafe_b64encode(text.encode()).decode().rstrip("=")


def _gmail_message(
    message_id: str,
    *,
    thread_id: str = "thread-1",
    sender: str = "hello@lead.example",
    subject: str = "Re: Menu idea",
    text: str = "Not interested, thanks.",
    html_body: str | None = None,
    labels: list[str] | None = None,
    in_reply_to: str | None = None,
    references: str | None = None,
) -> dict[str, Any]:
    headers = [
        {"name": "From", "value": sender},
        {"name": "To", "value": "owner@gmail.com"},
        {"name": "Subject", "value": subject},
        {"name": "Message-ID", "value": f"<{message_id}@mail.example>"},
    ]
    if in_reply_to:
        headers.append({"name": "In-Reply-To", "value": in_reply_to})
    if references:
        headers.append({"name": "References", "value": references})
    parts: list[dict[str, Any]] = []
    if html_body is not None:
        parts.append({"mimeType": "text/html", "body": {"data": _encode(html_body)}})
    else:
        parts.append({"mimeType": "text/plain", "body": {"data": _encode(text)}})
    return {
        "id": message_id,
        "threadId": thread_id,
        "labelIds": labels if labels is not None else ["INBOX", "UNREAD"],
        "internalDate": str(int(datetime(2026, 12, 14, 10, 0, tzinfo=UTC).timestamp() * 1000)),
        "payload": {"mimeType": "multipart/alternative", "headers": headers, "parts": parts},
    }


def _history(*message_ids: str) -> dict[str, Any]:
    return {"history": [{"messagesAdded": [{"message": {"id": mid}}]} for mid in message_ids]}


def _setup(tmp_path: Path, *, with_connection: bool = True, **overrides: Any):
    settings = _settings(tmp_path, **overrides)
    repo = SqliteDevRepository(str(tmp_path / "sync.db"))
    if with_connection:
        repo.upsert_gmail_connection(
            {
                "account_email": "owner@gmail.com",
                "refresh_token_encrypted": encrypt_token(REFRESH_TOKEN, FERNET_KEY),
                "scopes": GMAIL_READONLY_SCOPE,
                "status": "connected",
            },
            actor_id=TEST_EMAIL,
        )
        now_iso = datetime.now(UTC).isoformat()
        repo.acquire_gmail_sync_lease(
            owner="seed",
            now_iso=now_iso,
            lease_expires_at=(datetime.now(UTC) + timedelta(seconds=300)).isoformat(),
        )
        repo.update_gmail_sync_state(history_id="100", last_synced_at=now_iso, owner="seed")
    lead = repo.create_lead(
        {"business_name": "Reply Test Cafe", "contact_email": "hello@lead.example"},
        actor_id=TEST_EMAIL,
    )
    gmail = FakeGmail()
    telegram = FakeTelegram()
    service = GmailSyncService(repo=repo, oauth=gmail, settings=settings, telegram=telegram)
    return settings, repo, lead, gmail, telegram, service


def _mark_sent(
    repo: SqliteDevRepository,
    lead: dict[str, Any],
    subject: str,
    rfc_id: str | None = None,
) -> None:
    draft = repo.create_draft(
        {
            "lead_id": lead["id"],
            "recipient": lead["contact_email"],
            "subject": subject,
            "body": "Hello there.",
        },
        actor_id=TEST_EMAIL,
    )
    approval = repo.create_approval(draft_id=draft["id"], expires_in_minutes=120, actor_id=TEST_EMAIL)
    repo.create_outbound_message(
        {
            "lead_id": lead["id"],
            "draft_id": draft["id"],
            "approval_id": approval["id"],
            "recipient": lead["contact_email"],
            "subject": subject,
            "body": "Hello there.",
            "message_version": draft["version"],
            "idempotency_key": f"send:{draft['id']}:v1",
            "provider": "resend",
            "delivery_status": "sent",
            "sent_at": datetime.now(UTC).isoformat(),
            "provider_message_id": f"re_{draft['id'][:8]}",
            "rfc_message_id": rfc_id,
        },
        actor_id=TEST_EMAIL,
    )


def test_gmail_oauth_refresh_and_read_calls_with_mock_transport() -> None:
    captured: list[tuple[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append((request.method, str(request.url)))
        if str(request.url) == "https://oauth2.googleapis.com/token":
            return httpx.Response(200, json={"access_token": "at_new", "expires_in": 3600})
        if "/users/me/history" in str(request.url):
            return httpx.Response(200, json={"history": []})
        if "/users/me/messages/m1" in str(request.url):
            return httpx.Response(400, json={"error": {"message": "Invalid id"}})
        return httpx.Response(404, json={"error": {"message": "not found"}})

    client = GoogleOAuthClient(
        client_id="cid",
        client_secret="csecret",
        redirect_uri="https://relay.example/cb",
        client=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    tokens = client.refresh_access_token(refresh_token=REFRESH_TOKEN)
    assert tokens["access_token"] == "at_new"
    assert client.list_history(access_token="at_new", start_history_id="100") == {"history": []}
    with pytest.raises(GmailApiError) as excinfo:
        client.get_message(access_token="at_new", message_id="m1")
    assert excinfo.value.status_code == 400
    assert REFRESH_TOKEN not in str(excinfo.value)
    assert any(method == "POST" and "oauth2.googleapis.com/token" in url for method, url in captured)
    assert any("/users/me/history" in url and "startHistoryId=100" in url for _, url in captured)


def test_sync_lease_is_atomic_and_expires(tmp_path: Path) -> None:
    _, repo, _, _, _, _ = _setup(tmp_path)
    now = datetime.now(UTC)
    future = (now + timedelta(seconds=300)).isoformat()
    now_iso = now.isoformat()

    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(
            pool.map(
                lambda i: repo.acquire_gmail_sync_lease(
                    owner=f"worker-{i}", now_iso=now_iso, lease_expires_at=future
                ),
                range(6),
            )
        )
    assert results.count(True) == 1
    assert repo.acquire_gmail_sync_lease(owner="other", now_iso=now_iso, lease_expires_at=future) is False

    assert repo.acquire_gmail_sync_lease(
        owner="recover", now_iso=future, lease_expires_at=(now + timedelta(seconds=600)).isoformat()
    )
    assert repo.update_gmail_sync_state(history_id="999", last_synced_at=now_iso, owner="worker-0") is False
    assert repo.update_gmail_sync_state(history_id="999", last_synced_at=now_iso, owner="recover") is True
    assert repo.get_gmail_connection()["history_id"] == "999"
    assert repo.release_gmail_sync_lease(owner="recover") is None


def test_sync_matches_thread_reply_cancels_followups_and_notifies(tmp_path: Path) -> None:
    _, repo, lead, gmail, telegram, service = _setup(tmp_path)
    repo.save_gmail_thread_link(thread_id="thread-1", lead_id=lead["id"], conversation_id=None)
    repo.create_followup_schedule(
        {
            "lead_id": lead["id"],
            "conversation_id": None,
            "step_number": 1,
            "due_at": "2026-12-20T09:00:00+00:00",
            "idempotency_key": "followup:gmail:1",
        },
        actor_id=TEST_EMAIL,
    )
    gmail.history_response = _history("m1")
    gmail.messages["m1"] = _gmail_message(
        "m1",
        thread_id="thread-1",
        sender="assistant@lead.example",
        subject="Re: Menu idea",
        text="Please remove me from your list.",
    )

    summary = service.run(actor_id="test")

    assert summary["status"] == "ok"
    assert summary["mode"] == "history"
    assert summary["created"] == 1 and summary["matched"] == 1
    messages = repo.list_inbound_messages(lead_id=lead["id"])
    assert len(messages) == 1
    assert messages[0]["provider_event_id"] == "gmail:m1"
    assert messages[0]["body"] == "Please remove me from your list."
    assert repo.list_followup_schedules(lead_id=lead["id"])[0]["status"] == "cancelled"
    assert repo.get_lead(lead["id"])["stage"] == "suppressed"
    assert any(
        "Reply Test Cafe" in msg and "assistant@lead.example" in msg and "Please remove me" in msg
        for msg in telegram.messages
    )
    assert repo.get_gmail_connection()["history_id"] == "200"
    link = repo.get_gmail_thread_link("thread-1")
    assert link is not None and link["lead_id"] == lead["id"] and link["conversation_id"]


def test_sync_matches_via_in_reply_to_references(tmp_path: Path) -> None:
    _, repo, lead, gmail, _, service = _setup(tmp_path)
    _mark_sent(repo, lead, "A simpler menu", rfc_id="orig-123@mail.example")
    gmail.history_response = _history("m2")
    gmail.messages["m2"] = _gmail_message(
        "m2",
        thread_id="brand-new-thread",
        sender="frontdesk@lead.example",
        subject="Re: A simpler menu",
        text="Can you share pricing?",
        in_reply_to="<orig-123@mail.example>",
        references="<orig-123@mail.example>",
    )

    summary = service.run(actor_id="test")

    assert summary["created"] == 1 and summary["matched"] == 1
    inbound = repo.list_inbound_messages(lead_id=lead["id"])
    assert len(inbound) == 1
    assert inbound[0]["intent"] == "asking_about_price"


def test_sender_fallback_is_conservative(tmp_path: Path) -> None:
    settings, repo, lead, gmail, _, service = _setup(tmp_path)
    _mark_sent(repo, lead, "A simpler menu")
    gmail.history_response = _history("m3", "m4")
    gmail.messages["m3"] = _gmail_message(
        "m3", thread_id="x1", sender="hello@lead.example", subject="Weekly promo", text="Unrelated note."
    )
    gmail.messages["m4"] = _gmail_message(
        "m4",
        thread_id="x2",
        sender="hello@lead.example",
        subject="Re: A simpler menu",
        text="Not interested.",
    )

    summary = service.run(actor_id="test")

    assert summary["unmatched"] == 1 and summary["matched"] == 1
    with sqlite3.connect(settings.dev_sqlite_path) as conn:
        rows = conn.execute("SELECT provider_event_id, lead_id FROM inbound_messages").fetchall()
    by_id = {provider_id: lead_id for provider_id, lead_id in rows}
    assert by_id["gmail:m3"] is None
    assert by_id["gmail:m4"] == lead["id"]


def test_sync_processes_archived_skips_sent_self_and_empty(tmp_path: Path) -> None:
    _, repo, lead, gmail, _, service = _setup(tmp_path)
    repo.save_gmail_thread_link(thread_id="t-arch", lead_id=lead["id"], conversation_id=None)
    gmail.history_response = _history("arch", "sent", "self", "empty")
    gmail.messages["arch"] = _gmail_message(
        "arch", thread_id="t-arch", labels=["Label_42"], text="", html_body="<p>Please unsubscribe me.</p>"
    )
    gmail.messages["sent"] = _gmail_message("sent", labels=["SENT"])
    gmail.messages["self"] = _gmail_message("self", sender="owner@gmail.com")
    gmail.messages["empty"] = _gmail_message("empty", text="", html_body=None)
    gmail.messages["empty"]["payload"]["parts"] = []

    summary = service.run(actor_id="test")

    assert summary["created"] == 1 and summary["matched"] == 1
    assert summary["skipped"] == 3
    inbound = repo.list_inbound_messages(lead_id=lead["id"])
    assert inbound[0]["body"] == "Please unsubscribe me."
    assert inbound[0]["intent"] == "opt_out"


def test_duplicate_sync_does_not_duplicate_message_or_telegram(tmp_path: Path) -> None:
    _, repo, lead, gmail, telegram, service = _setup(tmp_path)
    repo.save_gmail_thread_link(thread_id="thread-1", lead_id=lead["id"], conversation_id=None)
    gmail.history_response = _history("m1")
    gmail.messages["m1"] = _gmail_message("m1", text="Thanks for the note.")

    first = service.run(actor_id="test")
    telegram_count = len(telegram.messages)
    second = service.run(actor_id="test")

    assert first["created"] == 1
    assert second["duplicates"] == 1 and second["created"] == 0
    assert len(repo.list_inbound_messages(lead_id=lead["id"])) == 1
    assert len(telegram.messages) == telegram_count


def test_expired_history_falls_back_to_bounded_full_resync(tmp_path: Path) -> None:
    _, repo, lead, gmail, _, service = _setup(tmp_path)
    now = datetime.now(UTC).isoformat()
    repo.acquire_gmail_sync_lease(
        owner="seed", now_iso=now, lease_expires_at=(datetime.now(UTC) + timedelta(seconds=300)).isoformat()
    )
    repo.update_gmail_sync_state(history_id="100", last_synced_at=now, owner="seed")
    gmail.history_error = GmailApiError("Gmail history could not be read (404: notFound).", status_code=404)
    gmail.list_response = {"messages": [{"id": "m5"}]}
    repo.save_gmail_thread_link(thread_id="thread-1", lead_id=lead["id"], conversation_id=None)
    gmail.messages["m5"] = _gmail_message("m5", text="Interested, tell me more.")

    summary = service.run(actor_id="test")

    assert summary["mode"] == "full"
    assert summary["created"] == 1
    assert gmail.list_calls and "in:anywhere" in gmail.list_calls[0]
    assert repo.get_gmail_connection()["history_id"] == "200"


def test_message_failure_keeps_cursor_and_releases_lease(tmp_path: Path) -> None:
    _, repo, _, gmail, _, service = _setup(tmp_path)
    now = datetime.now(UTC).isoformat()
    repo.acquire_gmail_sync_lease(
        owner="seed", now_iso=now, lease_expires_at=(datetime.now(UTC) + timedelta(seconds=300)).isoformat()
    )
    repo.update_gmail_sync_state(history_id="150", last_synced_at="2026-12-13T00:00:00+00:00", owner="seed")
    gmail.history_response = _history("m6")
    gmail.message_errors["m6"] = GmailApiError("Gmail message could not be read (502: x).", status_code=502)

    summary = service.run(actor_id="test")

    assert summary["status"] == "failed"
    assert summary["errors"] and summary["errors"][0]["stage"] == "message"
    connection = repo.get_gmail_connection()
    assert connection["history_id"] == "150"
    assert connection["last_synced_at"] == "2026-12-13T00:00:00+00:00"
    assert connection["sync_lease_owner"] is None


def test_invalid_grant_marks_needs_reauth(tmp_path: Path) -> None:
    _, repo, _, gmail, telegram, service = _setup(tmp_path)
    gmail.refresh_error = GoogleOAuthError("Google token refresh failed (400: invalid_grant).")

    summary = service.run(actor_id="test")

    assert summary["status"] == "needs_reauth"
    assert repo.get_gmail_connection()["status"] == "needs_reauth"
    assert any("Gmail connection expired" in message for message in telegram.messages)


def test_scheduled_endpoint_token_rotation_and_auth(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    gmail = FakeGmail()
    app = create_app(settings_override=settings)
    app.dependency_overrides[get_google_oauth_client] = lambda: gmail
    app.dependency_overrides[get_telegram_client] = lambda: FakeTelegram()
    repo = app.state.repository
    repo.upsert_gmail_connection(
        {
            "account_email": "owner@gmail.com",
            "refresh_token_encrypted": encrypt_token(REFRESH_TOKEN, FERNET_KEY),
            "scopes": GMAIL_READONLY_SCOPE,
            "status": "connected",
        },
        actor_id=TEST_EMAIL,
    )
    client = TestClient(app)
    url = "/api/v1/integrations/gmail/sync/scheduled"

    assert client.post(url).status_code == 403
    assert client.post(url, headers={"X-Gmail-Sync-Token": "wrong"}).status_code == 403
    current = client.post(url, headers={"X-Gmail-Sync-Token": CURRENT_TOKEN})
    assert current.status_code == 200
    assert current.json()["status"] == "ok"
    assert CURRENT_TOKEN not in current.text
    rotated_old = client.post(url, headers={"X-Gmail-Sync-Token": OLD_TOKEN})
    assert rotated_old.status_code == 200
    owner_trigger = client.post("/api/v1/integrations/gmail/sync")
    assert owner_trigger.status_code == 401


def test_scheduled_endpoint_503_when_token_unset(tmp_path: Path) -> None:
    settings = _settings(tmp_path, gmail_sync_token="", gmail_sync_previous_token="")
    app = create_app(settings_override=settings)
    client = TestClient(app)
    response = client.post(
        "/api/v1/integrations/gmail/sync/scheduled",
        headers={"X-Gmail-Sync-Token": "anything"},
    )
    assert response.status_code == 503
