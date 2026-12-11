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


def test_missing_config_lists_names_without_values() -> None:
    settings = Settings(
        environment="development",
        session_secret="test-session-secret-minimum-32-characters-long",
        csrf_secret="test-csrf-secret-minimum-32-characters-long",
        owner_email="owner@relay.local",
        owner_password_hash="$argon2id$example",
    )
    missing = settings.missing_config
    assert "GROQ_API_KEY" in missing
    assert "SUPABASE_URL + SUPABASE_SERVICE_ROLE_KEY" in missing
    assert all("$argon2id" not in item for item in missing)


def test_missing_config_is_empty_when_all_pilot_values_are_present() -> None:
    settings = Settings(
        environment="production",
        cookie_secure=True,
        session_secret="test-session-secret-minimum-32-characters-long",
        csrf_secret="test-csrf-secret-minimum-32-characters-long",
        owner_email="owner@relay.local",
        owner_password_hash="$argon2id$example",
        supabase_url="https://example.supabase.co",
        supabase_service_role_key="service-role-key",
        groq_api_key="groq-key",
        resend_api_key="re-key",
        resend_from_email="owner@relay.local",
        resend_webhook_secret="whsec_value",
        telegram_bot_token="123456:token",
        telegram_webhook_secret="telegram-secret",
        telegram_allowed_user_ids="111",
        frontend_base_url="https://relay.example",
        totp_enabled=True,
        owner_totp_secret="JBSWY3DPEHPK3PXP",
        owner_recovery_code_hashes="hash-one,hash-two",
    )
    assert settings.missing_config == []


def test_log_redaction_strips_provider_tokens() -> None:
    sample = (
        "Authorization: Bearer abc.def.ghi xai-secret123 gsk_groqsecret789 "
        "re_secret456 123456789:ABCDEF123456789012345"
    )
    redacted = redact_sensitive(sample)
    assert "abc.def.ghi" not in redacted
    assert "xai-secret123" not in redacted
    assert "gsk_groqsecret789" not in redacted
    assert "re_secret456" not in redacted
    assert "ABCDEF123456789012345" not in redacted
