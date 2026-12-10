from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from app.security.passwords import hash_password
from app.security.rate_limit import RequestRateLimiter
from tests.conftest import TEST_EMAIL, TEST_PASSWORD


def _settings(tmp_path: Path, *, rate_limit: int = 10) -> Settings:
    return Settings(
        environment="development",
        session_secret="test-session-secret-minimum-32-characters-long",
        csrf_secret="test-csrf-secret-minimum-32-characters-long",
        owner_email=TEST_EMAIL,
        owner_password_hash=hash_password(TEST_PASSWORD),
        api_rate_limit_per_minute=rate_limit,
        dev_sqlite_path=str(tmp_path / "hardening.db"),
    )


def test_security_headers_are_applied(tmp_path: Path) -> None:
    client = TestClient(create_app(settings_override=_settings(tmp_path)))
    response = client.get("/health")
    assert response.status_code == 200
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert "default-src 'none'" in response.headers["content-security-policy"]
    assert "camera=()" in response.headers["permissions-policy"]
    assert response.headers["cross-origin-opener-policy"] == "same-origin"


def test_request_rate_limiter_counts_window() -> None:
    limiter = RequestRateLimiter()
    assert limiter.check("client", limit=2, now=0.0)[0] is True
    assert limiter.check("client", limit=2, now=1.0)[0] is True
    allowed, retry_after = limiter.check("client", limit=2, now=2.0)
    assert allowed is False
    assert retry_after >= 1
    assert limiter.check("client", limit=2, now=61.0)[0] is True


def test_api_rate_limit_returns_429_but_health_is_exempt(tmp_path) -> None:
    client = TestClient(create_app(settings_override=_settings(tmp_path, rate_limit=10)))
    statuses = [client.get("/api/v1/leads").status_code for _ in range(11)]
    assert statuses[:10] == [401] * 10
    assert statuses[10] == 429

    for _ in range(15):
        assert client.get("/api/v1/health").status_code == 200
