from __future__ import annotations

import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from app.security.passwords import hash_password
from app.security.rate_limit import api_rate_limiter, login_rate_limiter
from app.security.totp import (
    generate_recovery_codes,
    generate_totp_secret,
    recovery_code_tracker,
)

# Tests must never use real integration credentials from a developer .env file.
for _integration_key in (
    "SUPABASE_URL",
    "SUPABASE_ANON_KEY",
    "SUPABASE_SERVICE_ROLE_KEY",
    "GROQ_API_KEY",
    "RESEND_API_KEY",
    "RESEND_FROM_EMAIL",
    "RESEND_WEBHOOK_SECRET",
    "TELEGRAM_BOT_TOKEN",
    "TELEGRAM_WEBHOOK_SECRET",
    "TELEGRAM_ALLOWED_USER_IDS",
    "TELEGRAM_DIGEST_TOKEN",
    "GOOGLE_MAPS_API_KEY",
    "AUTOMATION_RUN_TOKEN",
    "GOOGLE_OAUTH_CLIENT_ID",
    "GOOGLE_OAUTH_CLIENT_SECRET",
    "GOOGLE_OAUTH_REDIRECT_URI",
    "GMAIL_TOKEN_ENCRYPTION_KEY",
    "GMAIL_OAUTH_STATE_SECRET",
    "GMAIL_SYNC_TOKEN",
    "GMAIL_SYNC_PREVIOUS_TOKEN",
):
    os.environ[_integration_key] = ""

# A developer .env must not change test behaviour: TestClient talks plain http
# (so Secure/SameSite=None cookies are dropped) and tests should not inherit the
# owner's live 2FA state.
os.environ["COOKIE_SECURE"] = "false"
os.environ["COOKIE_SAMESITE"] = "lax"
os.environ["TOTP_ENABLED"] = "false"
os.environ["OWNER_TOTP_SECRET"] = ""
os.environ["OWNER_RECOVERY_CODE_HASHES"] = ""

TEST_PASSWORD = "RelayOwner!StrongPassword2026"
TEST_EMAIL = "owner@relay.local"


@pytest.fixture(autouse=True)
def reset_security_state() -> None:
    login_rate_limiter.reset()
    api_rate_limiter.reset()
    recovery_code_tracker.reset()


@pytest.fixture
def base_settings(tmp_path: Path) -> Settings:
    return Settings(
        environment="development",
        session_secret="test-session-secret-minimum-32-characters-long",
        csrf_secret="test-csrf-secret-minimum-32-characters-long",
        cookie_secure=False,
        cookie_samesite="lax",
        cors_origins="http://testserver,http://localhost:5173",
        owner_email=TEST_EMAIL,
        owner_password_hash=hash_password(TEST_PASSWORD),
        totp_enabled=False,
        login_max_attempts=3,
        login_window_seconds=300,
        login_lockout_seconds=60,
        dev_sqlite_path=str(tmp_path / "relay_test.db"),
    )


@pytest.fixture
def totp_bundle() -> tuple[str, list[str], list[str]]:
    secret = generate_totp_secret()
    plain_codes, hashed_codes = generate_recovery_codes(count=2)
    return secret, plain_codes, hashed_codes


@pytest.fixture
def client(base_settings: Settings) -> TestClient:
    app = create_app(settings_override=base_settings)
    return TestClient(app)
