from __future__ import annotations

import secrets
from functools import lru_cache
from typing import Literal

from pydantic import Field, PrivateAttr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Backend configuration loaded strictly from server-side environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    environment: Literal["development", "production"] = "development"
    app_name: str = "Relay API"
    api_v1_prefix: str = "/api/v1"
    log_level: str = "INFO"

    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    session_secret: str = ""
    csrf_secret: str = ""
    session_ttl_seconds: int = Field(default=43200, ge=300, le=604800)
    challenge_ttl_seconds: int = Field(default=300, ge=60, le=900)
    cookie_name: str = "relay_session"
    csrf_cookie_name: str = "relay_csrf"
    cookie_secure: bool = False
    cookie_samesite: Literal["lax", "strict", "none"] = "lax"

    owner_email: str = ""
    owner_display_name: str = ""
    owner_username: str = ""
    owner_password_hash: str = ""
    totp_enabled: bool = False
    owner_totp_secret: str = ""
    owner_recovery_code_hashes: str = ""

    login_max_attempts: int = Field(default=5, ge=1, le=50)
    login_window_seconds: int = Field(default=300, ge=30, le=3600)
    login_lockout_seconds: int = Field(default=900, ge=60, le=86400)
    api_rate_limit_per_minute: int = Field(default=120, ge=10, le=10000)
    followups_enabled: bool = False
    followup_gate_verified: bool = False
    max_followups_per_lead: int = Field(default=2, ge=1, le=10)
    followup_interval_days: int = Field(default=3, ge=1, le=30)

    # Local dev durable fallback (ignored when Supabase is configured; blocked in production)
    dev_sqlite_path: str = "data/relay_dev.db"

    # Backend-only integration configuration (populated in later phases)
    supabase_url: str = ""
    supabase_anon_key: str = ""
    supabase_service_role_key: str = ""
    groq_api_key: str = ""
    groq_model: str = "llama-3.3-70b-versatile"
    groq_base_url: str = "https://api.groq.com/openai/v1"
    resend_api_key: str = ""
    resend_from_email: str = ""
    resend_webhook_secret: str = ""
    telegram_bot_token: str = ""
    telegram_webhook_secret: str = ""
    telegram_allowed_user_ids: str = ""
    telegram_api_base_url: str = "https://api.telegram.org"
    telegram_digest_token: str = ""
    frontend_base_url: str = "http://localhost:5174"

    # Phase 3 discovery (public OpenStreetMap data via the Overpass API)
    overpass_api_url: str = "https://overpass-api.de/api/interpreter"
    overpass_fallback_api_urls: str = ""
    overpass_user_agent: str = "Relay/0.3 (private business-development assistant)"
    discovery_min_interval_seconds: int = Field(default=2, ge=1, le=60)

    # Optional Google Maps Places API (New) discovery source. Disabled when empty.
    google_maps_api_key: str = ""
    google_maps_api_url: str = "https://places.googleapis.com/v1/places:searchText"

    # Gmail integration (OAuth 2.0, read-only scope)
    google_oauth_client_id: str = ""
    google_oauth_client_secret: str = ""
    google_oauth_redirect_uri: str = ""
    gmail_token_encryption_key: str = ""
    gmail_oauth_state_secret: str = ""
    # Gmail reply sync (read-only polling)
    gmail_sync_token: str = ""
    gmail_sync_previous_token: str = ""
    gmail_sync_max_messages: int = Field(default=25, ge=1, le=100)
    gmail_sync_lease_seconds: int = Field(default=300, ge=60, le=3600)
    gmail_sync_initial_days: int = Field(default=7, ge=1, le=30)

    # Scheduled prospecting automation (GitHub Actions / Render Cron call a token endpoint)
    automation_enabled: bool = True
    automation_run_token: str = ""
    automation_cities: str = "Lagos,Enugu"
    automation_categories: str = "restaurant,hotel"
    automation_discovery_limit: int = Field(default=8, ge=1, le=25)
    automation_research_limit: int = Field(default=5, ge=1, le=20)
    automation_draft_limit: int = Field(default=5, ge=1, le=20)
    automation_qualify_min_score: float = Field(default=60, ge=0, le=100)

    _ephemeral_session_secret: str = PrivateAttr(default="")
    _ephemeral_csrf_secret: str = PrivateAttr(default="")

    @model_validator(mode="after")
    def validate_security_settings(self) -> Settings:
        if self.environment == "production":
            if len(self.session_secret.strip()) < 32:
                raise ValueError("SESSION_SECRET must be at least 32 characters in production.")
            if len(self.csrf_secret.strip()) < 32:
                raise ValueError("CSRF_SECRET must be at least 32 characters in production.")
            if not self.owner_email.strip() or not self.owner_password_hash.strip():
                raise ValueError("OWNER_EMAIL and OWNER_PASSWORD_HASH are required in production.")
            if not self.cookie_secure:
                raise ValueError("COOKIE_SECURE must be true in production.")
            if self.totp_enabled and not self.owner_totp_secret.strip():
                raise ValueError("OWNER_TOTP_SECRET is required when TOTP_ENABLED=true in production.")
            if not self.supabase_url.strip() or not self.supabase_service_role_key.strip():
                raise ValueError(
                    "SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY are required in production."
                )
        else:
            if not self.session_secret.strip():
                self._ephemeral_session_secret = secrets.token_urlsafe(48)
            if not self.csrf_secret.strip():
                self._ephemeral_csrf_secret = secrets.token_urlsafe(48)
        return self

    @property
    def effective_session_secret(self) -> str:
        return self.session_secret.strip() or self._ephemeral_session_secret

    @property
    def effective_csrf_secret(self) -> str:
        return self.csrf_secret.strip() or self._ephemeral_csrf_secret

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip().rstrip("/") for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def gmail_oauth_configured(self) -> bool:
        return bool(
            self.google_oauth_client_id.strip()
            and self.google_oauth_client_secret.strip()
            and self.google_oauth_redirect_uri.strip()
        )

    @property
    def effective_gmail_state_secret(self) -> str:
        return self.gmail_oauth_state_secret.strip() or self.effective_session_secret

    @property
    def automation_city_list(self) -> list[str]:
        return [item.strip() for item in self.automation_cities.split(",") if item.strip()]

    @property
    def automation_category_list(self) -> list[str]:
        return [
            item.strip().lower()
            for item in self.automation_categories.split(",")
            if item.strip()
        ]

    @property
    def recovery_code_hash_list(self) -> list[str]:
        return [item.strip().lower() for item in self.owner_recovery_code_hashes.split(",") if item.strip()]

    @property
    def overpass_fallback_url_list(self) -> list[str]:
        return [
            item.strip()
            for item in self.overpass_fallback_api_urls.split(",")
            if item.strip()
        ]

    @property
    def telegram_allowed_user_id_set(self) -> set[str]:
        return {
            item.strip()
            for item in self.telegram_allowed_user_ids.split(",")
            if item.strip().lstrip("-").isdigit()
        }

    @property
    def storage_backend(self) -> Literal["supabase", "sqlite_dev"]:
        if self.supabase_url.strip() and self.supabase_service_role_key.strip():
            return "supabase"
        return "sqlite_dev"

    @property
    def integration_readiness(self) -> dict[str, bool]:
        """Boolean configuration flags only; never expose key material."""
        return {
            "supabase_configured": bool(self.supabase_url.strip() and self.supabase_service_role_key.strip()),
            "groq_configured": bool(self.groq_api_key.strip()),
            "resend_configured": bool(self.resend_api_key.strip() and self.resend_from_email.strip()),
            "telegram_configured": bool(
                self.telegram_bot_token.strip()
                and self.telegram_webhook_secret.strip()
                and self.telegram_allowed_user_ids.strip()
            ),
        }

    @property
    def missing_config(self) -> list[str]:
        """Names of missing pilot settings only; never includes secret values."""
        missing: list[str] = []
        if not self.owner_email.strip():
            missing.append("OWNER_EMAIL")
        if not self.owner_password_hash.strip():
            missing.append("OWNER_PASSWORD_HASH")
        if len(self.session_secret.strip()) < 32:
            missing.append("SESSION_SECRET (32+ chars)")
        if len(self.csrf_secret.strip()) < 32:
            missing.append("CSRF_SECRET (32+ chars)")
        if self.environment == "production" and not self.cookie_secure:
            missing.append("COOKIE_SECURE=true")
        if not self.integration_readiness["supabase_configured"]:
            missing.append("SUPABASE_URL + SUPABASE_SERVICE_ROLE_KEY")
        if not self.integration_readiness["groq_configured"]:
            missing.append("GROQ_API_KEY")
        if not self.integration_readiness["resend_configured"]:
            missing.append("RESEND_API_KEY + RESEND_FROM_EMAIL")
        if not self.resend_webhook_secret.strip():
            missing.append("RESEND_WEBHOOK_SECRET")
        if not self.integration_readiness["telegram_configured"]:
            missing.append("TELEGRAM_BOT_TOKEN + TELEGRAM_WEBHOOK_SECRET + TELEGRAM_ALLOWED_USER_IDS")
        if not self.frontend_base_url.strip():
            missing.append("FRONTEND_BASE_URL")
        if not self.totp_enabled:
            missing.append("TOTP_ENABLED=true")
        elif not self.owner_totp_secret.strip():
            missing.append("OWNER_TOTP_SECRET")
        if not self.owner_recovery_code_hashes.strip():
            missing.append("OWNER_RECOVERY_CODE_HASHES")
        return missing


@lru_cache
def get_settings() -> Settings:
    return Settings()
