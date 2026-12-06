from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.core.logging import redact_sensitive


def test_production_requires_strong_secrets_and_secure_cookies() -> None:
    with pytest.raises(ValidationError):
        Settings(
            environment="production",
            session_secret="short",
            csrf_secret="test-csrf-secret-minimum-32-characters-long",
            owner_email="owner@relay.local",
            owner_password_hash="$argon2id$example",
            cookie_secure=True,
        )

    with pytest.raises(ValidationError):
        Settings(
            environment="production",
            session_secret="test-session-secret-minimum-32-characters-long",
            csrf_secret="test-csrf-secret-minimum-32-characters-long",
            owner_email="owner@relay.local",
            owner_password_hash="$argon2id$example",
            cookie_secure=False,
        )


def test_production_requires_totp_secret_when_totp_enabled() -> None:
    with pytest.raises(ValidationError):
        Settings(
            environment="production",
            session_secret="test-session-secret-minimum-32-characters-long",
            csrf_secret="test-csrf-secret-minimum-32-characters-long",
            owner_email="owner@relay.local",
            owner_password_hash="$argon2id$example",
            cookie_secure=True,
            totp_enabled=True,
            owner_totp_secret="",
            supabase_url="https://example.supabase.co",
            supabase_service_role_key="service-role-key",
        )


def test_production_requires_supabase_credentials() -> None:
    with pytest.raises(ValidationError):
        Settings(
            environment="production",
            session_secret="test-session-secret-minimum-32-characters-long",
            csrf_secret="test-csrf-secret-minimum-32-characters-long",
            owner_email="owner@relay.local",
            owner_password_hash="$argon2id$example",
            cookie_secure=True,
            totp_enabled=False,
        )


def test_log_redaction_strips_provider_tokens() -> None:
    sample = "Authorization: Bearer abc.def.ghi xai-secret123 re_secret456 123456789:ABCDEF123456789012345"
    redacted = redact_sensitive(sample)
    assert "abc.def.ghi" not in redacted
    assert "xai-secret123" not in redacted
    assert "re_secret456" not in redacted
    assert "ABCDEF123456789012345" not in redacted
