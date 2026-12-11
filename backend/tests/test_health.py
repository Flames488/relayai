from __future__ import annotations

from datetime import datetime

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from app.security.passwords import hash_password


def test_health_endpoint_is_lightweight_and_secret_free() -> None:
    settings = Settings(
        environment="development",
        session_secret="test-session-secret-minimum-32-characters-long",
        csrf_secret="test-csrf-secret-minimum-32-characters-long",
        owner_email="owner@relay.local",
        owner_password_hash=hash_password("RelayOwner!StrongPassword2026"),
        supabase_service_role_key="super-secret-supabase-role-key",
        groq_api_key="xai-secret-api-key",
        resend_api_key="re_secret_resend_key",
        telegram_bot_token="123456789:secretTelegramTokenValue",
    )
    app = create_app(settings_override=settings)
    client = TestClient(app)

    response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert set(body.keys()) == {"status", "timestamp"}
    assert body["status"] == "ok"
    datetime.fromisoformat(body["timestamp"])

    serialized = response.text
    for secret in (
        "super-secret-supabase-role-key",
        "xai-secret-api-key",
        "re_secret_resend_key",
        "secretTelegramTokenValue",
        "test-session-secret",
    ):
        assert secret not in serialized


def test_api_v1_health_matches_root_health(client: TestClient) -> None:
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"
