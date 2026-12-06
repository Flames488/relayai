from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from app.security.passwords import hash_password
from tests.conftest import TEST_EMAIL, TEST_PASSWORD


def _auth_headers(client: TestClient) -> dict[str, str]:
    csrf = client.get("/api/v1/auth/csrf").json()["csrf_token"]
    headers = {"X-CSRF-Token": csrf, "Origin": "http://localhost:5173"}
    res = client.post(
        "/api/v1/auth/login",
        json={"email": TEST_EMAIL, "password": TEST_PASSWORD},
        headers=headers,
    )
    assert res.status_code == 200
    return headers


def test_phase2_routes_require_authentication(client: TestClient) -> None:
    assert client.get("/api/v1/leads").status_code == 401
    assert client.get("/api/v1/drafts").status_code == 401
    assert client.get("/api/v1/approvals").status_code == 401
    assert client.get("/api/v1/activity").status_code == 401
    assert client.get("/api/v1/settings").status_code == 401


def test_lead_crud_search_duplicate_detection_and_restart_persistence(tmp_path: Path) -> None:
    db_file = str(tmp_path / "restart_test.db")
    pw_hash = hash_password(TEST_PASSWORD)
    settings = Settings(
        environment="development",
        session_secret="test-session-secret-minimum-32-characters-long",
        csrf_secret="test-csrf-secret-minimum-32-characters-long",
        cors_origins="http://localhost:5173",
        owner_email=TEST_EMAIL,
        owner_password_hash=pw_hash,
        dev_sqlite_path=db_file,
    )

    client1 = TestClient(create_app(settings_override=settings))
    headers1 = _auth_headers(client1)

    created = client1.post(
        "/api/v1/leads",
        headers=headers1,
        json={
            "business_name": "Oak & Ember Kitchen",
            "category": "Restaurant",
            "location": "Enugu",
            "source_name": "manual",
            "source_url": "https://example.org/oak-ember/",
            "contact_email": "hello@oakember.example",
            "contact_phone": "+234 800 123 4567",
            "website_url": "https://www.OakEmber.example/",
            "website_status": "outdated",
        },
    )
    assert created.status_code == 201
    lead = created.json()
    lead_id = lead["id"]
    assert lead["normalized_name"] == "oak ember kitchen"
    assert lead["domain"] == "oakember.example"
    assert lead["contact_phone"] == "+2348001234567"

    # Duplicate check: normalized name + domain with different formatting/punctuation
    dup_domain = client1.post(
        "/api/v1/leads",
        headers=headers1,
        json={
            "business_name": "  oak  &  ember   kitchen! ",
            "website_url": "http://oakember.example",
        },
    )
    assert dup_domain.status_code == 409
    assert dup_domain.json()["existing_lead_id"] == lead_id
    assert dup_domain.json()["match_reason"] == "normalized_name+domain"

    # Duplicate check: normalized name + phone
    dup_phone = client1.post(
        "/api/v1/leads",
        headers=headers1,
        json={
            "business_name": "Oak & Ember Kitchen",
            "contact_phone": "+234-800-123-4567",
        },
    )
    assert dup_phone.status_code == 409
    assert dup_phone.json()["existing_lead_id"] == lead_id

    # Update lead stage and score
    patched = client1.patch(
        f"/api/v1/leads/{lead_id}",
        headers=headers1,
        json={"stage": "qualified", "score": 82.5, "notes": "Verified menu gap"},
    )
    assert patched.status_code == 200
    assert patched.json()["stage"] == "qualified"

    # Simulate full FastAPI backend restart with a fresh app instance pointing at same DB
    client2 = TestClient(create_app(settings_override=settings))
    headers2 = _auth_headers(client2)

    listed = client2.get("/api/v1/leads", params={"q": "oakember", "stage": "qualified"})
    assert listed.status_code == 200
    assert listed.json()["total"] == 1
    assert listed.json()["items"][0]["id"] == lead_id

    detail = client2.get(f"/api/v1/leads/{lead_id}")
    assert detail.status_code == 200
    assert detail.json()["lead"]["notes"] == "Verified menu gap"
    assert len(detail.json()["activity"]) >= 2

    activity = client2.get("/api/v1/activity")
    assert activity.status_code == 200
    assert any(item["action"] == "lead.created" for item in activity.json()["items"])

    # Settings persistence across restart
    saved_setting = client2.put(
        "/api/v1/settings/target_scope",
        headers=headers2,
        json={"value": {"target_location": "Enugu", "categories": ["Restaurant", "Hotel"]}},
    )
    assert saved_setting.status_code == 200
    assert saved_setting.json()["value"]["target_location"] == "Enugu"


def test_draft_edit_invalidates_prior_approval(client: TestClient) -> None:
    headers = _auth_headers(client)
    lead_id = client.post(
        "/api/v1/leads",
        headers=headers,
        json={"business_name": "Cedarview Suites", "contact_email": "info@cedar.example"},
    ).json()["id"]

    draft = client.post(
        "/api/v1/drafts",
        headers=headers,
        json={
            "lead_id": lead_id,
            "recipient": "info@cedar.example",
            "subject": "Direct bookings",
            "body": "Hi Cedarview Suites, I'm Emmanuel. Quick idea for direct bookings.",
        },
    ).json()
    assert draft["version"] == 1

    approval = client.post(
        "/api/v1/approvals",
        headers=headers,
        json={"draft_id": draft["id"], "expires_in_minutes": 60},
    ).json()
    assert approval["status"] == "pending"

    approved = client.post(
        f"/api/v1/approvals/{approval['id']}/decide",
        headers=headers,
        json={"decision": "approve"},
    )
    assert approved.status_code == 200
    assert approved.json()["status"] == "approved"

    # Editing the draft increments version and invalidates the prior approval
    edited = client.patch(
        f"/api/v1/drafts/{draft['id']}",
        headers=headers,
        json={"body": "Hi Cedarview Suites, I'm Emmanuel. Updated outreach draft."},
    )
    assert edited.status_code == 200
    assert edited.json()["version"] == 2
    assert edited.json()["status"] == "needs_review"

    approvals_after = client.get("/api/v1/approvals", params={"lead_id": lead_id}).json()
    assert approvals_after[0]["status"] == "invalidated"
