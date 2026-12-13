from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.integrations.deps import (
    get_ai_client,
    get_discovery_source,
    get_google_maps_source,
    get_telegram_client,
)
from app.integrations.google_maps import GoogleMapsError
from app.main import create_app
from app.security.passwords import hash_password
from tests.conftest import TEST_EMAIL, TEST_PASSWORD

TOKEN = "automation-test-token"


class FakeAI:
    model = "fake-groq"

    def complete_json(self, *, system_prompt: str, user_prompt: str) -> dict[str, Any]:
        prompt = system_prompt.lower()
        if "research assistant" in prompt:
            return {
                "opportunity_summary": "Public listing without a website.",
                "recommended_service": "Digital menu",
                "verified_facts": [
                    {
                        "claim": "Listed as a restaurant in Lagos.",
                        "source_url": "https://www.openstreetmap.org/node/1",
                        "confidence": "high",
                    }
                ],
                "hypotheses": [
                    {"claim": "A menu page may help.", "source_url": None, "confidence": "low"}
                ],
                "confidence": 0.75,
                "score": 74.0,
                "rubric_breakdown": {"service_fit": 20, "evidence": 15},
                "outreach_angle": "Offer a simple digital menu.",
            }
        if "outreach drafting" in prompt:
            return {
                "subject": "A simpler menu for your restaurant",
                "body": (
                    "Hello, I noticed your restaurant listing in Lagos and thought a simple "
                    "digital menu could help customers browse more easily. Would you be open "
                    "to seeing a short example this week?"
                ),
                "personalisation_basis": "OpenStreetMap listing shows a Lagos restaurant.",
            }
        raise AssertionError(f"Unexpected prompt: {system_prompt[:80]}")


def _candidate(name: str, email: str | None, node: int) -> dict[str, Any]:
    return {
        "business_name": name,
        "category": "Restaurant",
        "location": "Lagos",
        "source_name": "openstreetmap_overpass",
        "source_url": f"https://www.openstreetmap.org/node/{node}",
        "provider_id": f"node/{node}",
        "contact_channel": "email",
        "contact_email": email,
        "contact_phone": None,
        "website_url": None,
        "website_status": "unknown",
        "evidence": [
            {
                "source": "OpenStreetMap (Overpass API)",
                "source_url": f"https://www.openstreetmap.org/node/{node}",
                "retrieved_at": "2026-12-13T09:00:00+00:00",
                "tags": {"amenity": "restaurant"},
            }
        ],
        "score": None,
        "stage": "discovered",
        "notes": "Test discovery record.",
    }


class FakeOverpass:
    def __init__(self) -> None:
        self.calls = 0

    def search(self, *, city: str, category: str, limit: int) -> list[dict[str, Any]]:
        self.calls += 1
        return [
            _candidate("Mama Ngozi Kitchen", "hello@mamangozi.example", 1),
            _candidate("No Email Bistro", None, 2),
        ]


class FakeGoogle:
    def __init__(self, *, configured: bool = True, error: Exception | None = None) -> None:
        self._configured = configured
        self._error = error

    @property
    def configured(self) -> bool:
        return self._configured

    def search(self, *, city: str, category: str, limit: int) -> list[dict[str, Any]]:
        if self._error is not None:
            raise self._error
        candidate = _candidate("Google Maps Cafe", None, 3)
        candidate["source_name"] = "google_maps_places"
        candidate["source_url"] = "https://www.google.com/maps/place/?q=place_id:abc"
        return [candidate]


class FakeTelegram:
    def __init__(self) -> None:
        self.messages: list[str] = []
        self.approval_cards = 0

    @property
    def configured(self) -> bool:
        return True

    def send_message(self, *, chat_id: int | str, text: str, reply_markup=None) -> None:
        self.messages.append(text)

    def send_approval_request(self, *, chat_id: int | str, approval, lead) -> None:
        self.approval_cards += 1


def _settings(tmp_path: Path, *, token: str = TOKEN) -> Settings:
    return Settings(
        environment="development",
        session_secret="test-session-secret-minimum-32-characters-long",
        csrf_secret="test-csrf-secret-minimum-32-characters-long",
        cors_origins="http://localhost:5174",
        owner_email=TEST_EMAIL,
        owner_password_hash=hash_password(TEST_PASSWORD),
        telegram_bot_token="test-bot-token",
        telegram_allowed_user_ids="12345",
        automation_run_token=token,
        automation_cities="Lagos",
        automation_categories="restaurant",
        automation_qualify_min_score=50,
        dev_sqlite_path=str(tmp_path / "automation.db"),
    )


def _build(tmp_path: Path, **kwargs: Any) -> tuple[TestClient, Any, FakeTelegram, FakeOverpass]:
    settings = _settings(tmp_path, **kwargs)
    telegram = FakeTelegram()
    overpass = FakeOverpass()
    app = create_app(settings_override=settings)
    app.dependency_overrides[get_ai_client] = lambda: FakeAI()
    app.dependency_overrides[get_telegram_client] = lambda: telegram
    app.dependency_overrides[get_discovery_source] = lambda: overpass
    app.dependency_overrides[get_google_maps_source] = lambda: FakeGoogle()
    return TestClient(app), app, telegram, overpass


def _run(client: TestClient, token: str = TOKEN) -> Any:
    return client.post("/api/v1/automation/run", headers={"X-Automation-Token": token})


def _login(client: TestClient) -> dict[str, str]:
    csrf = client.get("/api/v1/auth/csrf").json()["csrf_token"]
    headers = {"X-CSRF-Token": csrf, "Origin": "http://localhost:5174"}
    response = client.post(
        "/api/v1/auth/login",
        json={"email": TEST_EMAIL, "password": TEST_PASSWORD},
        headers=headers,
    )
    assert response.status_code == 200
    return headers


def test_run_requires_valid_token(tmp_path: Path) -> None:
    client, _, _, _ = _build(tmp_path)
    assert _run(client, token="").status_code == 403
    assert _run(client, token="wrong").status_code == 403

    no_token_client, _, _, _ = _build(tmp_path / "unconfigured", token="")
    assert _run(no_token_client).status_code == 503


def test_first_run_discovers_researches_drafts_and_queues_approval(tmp_path: Path) -> None:
    client, app, telegram, overpass = _build(tmp_path)
    response = _run(client)
    assert response.status_code == 200
    body = response.json()

    assert body["status"] == "ok"
    assert overpass.calls == 1
    assert body["discovery"]["created"] == 3
    assert "google_maps_places" in body["discovery"]["sources"]
    assert body["research"]["processed"] == 3
    assert body["research"]["qualified"] == 3
    # Only the lead with a contact email can receive a draft.
    assert body["drafting"]["created"] == 1
    assert body["drafting"]["skipped"] == 2
    assert body["approvals"]["prepared"] == 1
    assert body["digest"]["sent"] == 1

    repo = app.state.repository
    drafts = repo.list_drafts(limit=10)
    assert len(drafts) == 1
    assert drafts[0]["status"] == "needs_review"
    approvals = repo.list_approvals(status="pending", limit=10)
    assert len(approvals) == 1
    # Automation never sends email; sending requires an explicit owner approval.
    assert repo.count_outbound_sent_since("1970-01-01T00:00:00+00:00") == 0
    run_records = repo.list_audit_logs(entity_type="automation_run", limit=5)
    assert len(run_records) == 1
    assert run_records[0]["action"] == "automation.run.completed"
    assert any("need your approval" in message for message in telegram.messages)


def test_second_run_creates_no_duplicates(tmp_path: Path) -> None:
    client, app, _, _ = _build(tmp_path)
    assert _run(client).status_code == 200
    body = _run(client).json()

    assert body["status"] == "ok"
    assert body["discovery"]["created"] == 0
    assert body["discovery"]["skipped_duplicates"] == 3
    assert body["research"]["processed"] == 0
    assert body["drafting"]["created"] == 0
    assert body["approvals"]["prepared"] == 0

    repo = app.state.repository
    leads, total = repo.list_leads(limit=20)
    assert total == 3
    assert len(repo.list_drafts(limit=10)) == 1


def test_source_failure_is_reported_and_notified(tmp_path: Path) -> None:
    client, app, telegram, _ = _build(tmp_path)
    app.dependency_overrides[get_google_maps_source] = lambda: FakeGoogle(
        error=GoogleMapsError("Google Maps rejected the search: quota exceeded")
    )
    body = _run(client).json()

    assert body["status"] == "partial"
    assert body["failure_notification"] == "sent"
    assert any(error["stage"] == "discovery" for error in body["errors"])
    assert any("issue(s)" in message for message in telegram.messages)


def test_status_endpoint_reports_readiness_for_owner(tmp_path: Path) -> None:
    client, _, _, _ = _build(tmp_path)
    assert client.get("/api/v1/automation/status").status_code == 401

    _login(client)
    response = client.get("/api/v1/automation/status")
    assert response.status_code == 200
    body = response.json()
    assert body["schedule"] == ["10:00", "12:00", "16:00"]
    assert body["timezone"] == "Africa/Lagos"
    assert body["run_token_configured"] is True
    assert body["google_maps_configured"] is False
    assert body["email_configured"] is False
