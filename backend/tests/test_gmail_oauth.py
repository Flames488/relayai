from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, quote, urlparse

import httpx
import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.integrations.deps import get_google_oauth_client
from app.integrations.google_oauth import (
    GMAIL_READONLY_SCOPE,
    GoogleOAuthClient,
    GoogleOAuthError,
    GoogleOAuthUnavailableError,
)
from app.main import create_app
from app.security.oauth_state import (
    create_oauth_state,
    hash_oauth_state,
    verify_oauth_state,
)
from app.security.passwords import hash_password
from app.security.token_crypto import TokenCryptoError, decrypt_token, encrypt_token
from tests.conftest import TEST_EMAIL, TEST_PASSWORD

FERNET_KEY = Fernet.generate_key().decode()
OTHER_FERNET_KEY = Fernet.generate_key().decode()
STATE_SECRET = "gmail-state-secret-minimum-32-characters"
REDIRECT_URI = "https://relayai-m27z.onrender.com/api/v1/integrations/gmail/callback"
REFRESH_TOKEN = "refresh-token-secret-value"


class FakeOAuth:
    def __init__(
        self,
        *,
        token_response: dict[str, Any] | None = None,
        error: Exception | None = None,
    ) -> None:
        self.token_response = token_response
        self.error = error
        self.exchanged: list[str] = []
        self.profile_calls = 0

    def build_authorization_url(self, *, state: str) -> str:
        return (
            "https://accounts.google.com/o/oauth2/v2/auth"
            f"?state={quote(state)}&scope={quote(GMAIL_READONLY_SCOPE)}"
        )

    def exchange_code(self, *, code: str) -> dict[str, Any]:
        self.exchanged.append(code)
        if self.error is not None:
            raise self.error
        if self.token_response is not None:
            return self.token_response
        return {
            "access_token": "access-token-secret-value",
            "refresh_token": REFRESH_TOKEN,
            "scope": GMAIL_READONLY_SCOPE,
            "token_type": "Bearer",
        }

    def get_profile_email(self, *, access_token: str) -> str:
        self.profile_calls += 1
        assert access_token == "access-token-secret-value"
        return "prospect-mailbox@gmail.com"


def _settings(tmp_path: Path, **overrides: Any) -> Settings:
    values: dict[str, Any] = {
        "environment": "development",
        "session_secret": "test-session-secret-minimum-32-characters-long",
        "csrf_secret": "test-csrf-secret-minimum-32-characters-long",
        "cors_origins": "http://localhost:5174",
        "owner_email": TEST_EMAIL,
        "owner_password_hash": hash_password(TEST_PASSWORD),
        "google_oauth_client_id": "google-client-id.apps.googleusercontent.com",
        "google_oauth_client_secret": "google-client-secret",
        "google_oauth_redirect_uri": REDIRECT_URI,
        "gmail_token_encryption_key": FERNET_KEY,
        "gmail_oauth_state_secret": STATE_SECRET,
        "dev_sqlite_path": str(tmp_path / "gmail.db"),
    }
    values.update(overrides)
    return Settings(**values)


def _client(tmp_path: Path, oauth: FakeOAuth | None = None, **overrides: Any):
    fake = oauth or FakeOAuth()
    app = create_app(settings_override=_settings(tmp_path, **overrides))
    app.dependency_overrides[get_google_oauth_client] = lambda: fake
    return app, TestClient(app), fake


def _login(client: TestClient) -> None:
    csrf = client.get("/api/v1/auth/csrf").json()["csrf_token"]
    response = client.post(
        "/api/v1/auth/login",
        json={"email": TEST_EMAIL, "password": TEST_PASSWORD},
        headers={"X-CSRF-Token": csrf, "Origin": "http://localhost:5174"},
    )
    assert response.status_code == 200


def _pending_state(app: Any, *, secret: str = STATE_SECRET) -> str:
    state = create_oauth_state(secret)
    app.state.repository.create_gmail_oauth_state(
        state_hash=hash_oauth_state(state),
        expires_at=(datetime.now(UTC) + timedelta(seconds=600)).isoformat(),
    )
    return state


def test_oauth_state_signature_tamper_and_expiry() -> None:
    now = 1_800_000_000.0
    state = create_oauth_state(STATE_SECRET, now=now)
    assert verify_oauth_state(state, STATE_SECRET, now=now)
    assert not verify_oauth_state(state + "x", STATE_SECRET, now=now)
    assert not verify_oauth_state(state, "other-secret", now=now)
    assert not verify_oauth_state(state, STATE_SECRET, now=now + 601)
    assert not verify_oauth_state("", STATE_SECRET, now=now)
    assert not verify_oauth_state(state, "", now=now)


def test_token_crypto_roundtrip_and_failures() -> None:
    encrypted = encrypt_token(REFRESH_TOKEN, FERNET_KEY)
    assert encrypted != REFRESH_TOKEN
    assert REFRESH_TOKEN not in encrypted
    assert decrypt_token(encrypted, FERNET_KEY) == REFRESH_TOKEN
    with pytest.raises(TokenCryptoError):
        decrypt_token(encrypted, OTHER_FERNET_KEY)
    with pytest.raises(TokenCryptoError):
        encrypt_token(REFRESH_TOKEN, "")
    with pytest.raises(TokenCryptoError):
        encrypt_token(REFRESH_TOKEN, "not-a-fernet-key")


def test_google_oauth_client_builds_offline_readonly_url() -> None:
    client = GoogleOAuthClient(
        client_id="cid",
        client_secret="csecret",
        redirect_uri=REDIRECT_URI,
    )
    url = client.build_authorization_url(state="signed-state")
    parsed = urlparse(url)
    query = parse_qs(parsed.query)
    assert parsed.netloc == "accounts.google.com"
    assert query["client_id"] == ["cid"]
    assert query["redirect_uri"] == [REDIRECT_URI]
    assert query["response_type"] == ["code"]
    assert query["scope"] == [GMAIL_READONLY_SCOPE]
    assert query["access_type"] == ["offline"]
    assert query["prompt"] == ["consent"]
    assert query["state"] == ["signed-state"]

    unconfigured = GoogleOAuthClient(client_id="", client_secret="", redirect_uri="")
    with pytest.raises(GoogleOAuthUnavailableError):
        unconfigured.build_authorization_url(state="s")


def test_google_oauth_exchange_and_profile_with_mock_transport() -> None:
    captured: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        if str(request.url) == "https://oauth2.googleapis.com/token":
            captured["token_body"] = request.content.decode()
            return httpx.Response(
                200, json={"access_token": "at_1", "refresh_token": "rt_1", "scope": GMAIL_READONLY_SCOPE}
            )
        if str(request.url).endswith("/users/me/profile"):
            captured["profile_auth"] = request.headers.get("Authorization")
            return httpx.Response(200, json={"emailAddress": "Owner@Gmail.com"})
        return httpx.Response(404, json={})

    client = GoogleOAuthClient(
        client_id="cid",
        client_secret="csecret",
        redirect_uri=REDIRECT_URI,
        client=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    tokens = client.exchange_code(code="auth-code")
    assert tokens["refresh_token"] == "rt_1"
    assert "grant_type=authorization_code" in captured["token_body"]
    assert "code=auth-code" in captured["token_body"]
    assert client.get_profile_email(access_token="at_1") == "owner@gmail.com"
    assert captured["profile_auth"] == "Bearer at_1"


def test_google_oauth_error_does_not_leak_client_secret() -> None:
    failing = GoogleOAuthClient(
        client_id="cid",
        client_secret="super-secret-client-value",
        redirect_uri=REDIRECT_URI,
        client=httpx.Client(
            transport=httpx.MockTransport(
                lambda request: httpx.Response(400, json={"error": "invalid_grant"})
            )
        ),
    )
    with pytest.raises(GoogleOAuthError) as excinfo:
        failing.exchange_code(code="bad-code")
    message = str(excinfo.value)
    assert "invalid_grant" in message
    assert "super-secret-client-value" not in message


def test_connect_requires_owner_and_redirects_to_google(tmp_path: Path) -> None:
    _, client, _ = _client(tmp_path)
    assert client.get("/api/v1/integrations/gmail/connect", follow_redirects=False).status_code == 401

    _login(client)
    response = client.get("/api/v1/integrations/gmail/connect", follow_redirects=False)
    assert response.status_code == 302
    location = response.headers["location"]
    assert location.startswith("https://accounts.google.com/o/oauth2/v2/auth?")
    state = parse_qs(urlparse(location).query)["state"][0]
    assert verify_oauth_state(state, STATE_SECRET)


def test_connect_returns_503_when_gmail_not_configured(tmp_path: Path) -> None:
    _, client, _ = _client(
        tmp_path,
        google_oauth_client_id="",
        google_oauth_client_secret="",
        google_oauth_redirect_uri="",
    )
    _login(client)
    response = client.get("/api/v1/integrations/gmail/connect", follow_redirects=False)
    assert response.status_code == 503
    assert "GOOGLE_OAUTH_CLIENT_ID" in response.json()["detail"]


def test_callback_rejects_bad_state_denied_and_missing_code(tmp_path: Path) -> None:
    app, client, fake = _client(tmp_path)
    assert client.get("/api/v1/integrations/gmail/callback?code=c&state=bad").status_code == 400
    denied_state = _pending_state(app)
    denied = client.get(
        f"/api/v1/integrations/gmail/callback?state={denied_state}&error=access_denied"
    )
    assert denied.status_code == 400
    missing_state = _pending_state(app)
    missing = client.get(f"/api/v1/integrations/gmail/callback?state={missing_state}")
    assert missing.status_code == 400
    assert fake.exchanged == []


def test_callback_stores_encrypted_token_and_redirects(tmp_path: Path) -> None:
    app, client, fake = _client(tmp_path)
    state = _pending_state(app)
    response = client.get(
        f"/api/v1/integrations/gmail/callback?code=auth-code-1&state={state}",
        follow_redirects=False,
    )
    assert response.status_code == 302
    assert response.headers["location"].endswith("/app/settings?gmail=connected")
    assert REFRESH_TOKEN not in response.text
    assert fake.exchanged == ["auth-code-1"]
    assert fake.profile_calls == 1

    repo = app.state.repository
    connection = repo.get_gmail_connection()
    assert connection is not None
    assert connection["account_email"] == "prospect-mailbox@gmail.com"
    assert connection["scopes"] == GMAIL_READONLY_SCOPE
    assert connection["status"] == "connected"
    assert connection["refresh_token_encrypted"] != REFRESH_TOKEN
    assert REFRESH_TOKEN not in connection["refresh_token_encrypted"]
    assert decrypt_token(connection["refresh_token_encrypted"], FERNET_KEY) == REFRESH_TOKEN
    logs = repo.list_audit_logs(entity_type="gmail_connection", limit=5)
    assert len(logs) == 1 and logs[0]["action"] == "gmail.connected"
    assert REFRESH_TOKEN not in str(logs[0])
    connected_at = connection["connected_at"]

    second_state = _pending_state(app)
    again = client.get(
        f"/api/v1/integrations/gmail/callback?code=auth-code-2&state={second_state}",
        follow_redirects=False,
    )
    assert again.status_code == 302
    updated = repo.get_gmail_connection()
    assert updated is not None and updated["connected_at"] == connected_at


def test_callback_without_refresh_token_is_rejected(tmp_path: Path) -> None:
    app, client, _ = _client(
        tmp_path, oauth=FakeOAuth(token_response={"access_token": "at_1", "scope": GMAIL_READONLY_SCOPE})
    )
    state = _pending_state(app)
    response = client.get(
        f"/api/v1/integrations/gmail/callback?code=c&state={state}",
        follow_redirects=False,
    )
    assert response.status_code == 400
    assert app.state.repository.get_gmail_connection() is None


def test_callback_exchange_failure_returns_502(tmp_path: Path) -> None:
    exchange_error = GoogleOAuthError(
        "Google rejected the authorization code (400: invalid_grant)."
    )
    app, client, _ = _client(tmp_path, oauth=FakeOAuth(error=exchange_error))
    state = _pending_state(app)
    response = client.get(
        f"/api/v1/integrations/gmail/callback?code=c&state={state}",
        follow_redirects=False,
    )
    assert response.status_code == 502
    assert "google-client-secret" not in response.text
    assert app.state.repository.get_gmail_connection() is None


def test_state_is_single_use_and_replay_is_rejected(tmp_path: Path) -> None:
    app, client, fake = _client(tmp_path)
    state = _pending_state(app)

    first = client.get(
        f"/api/v1/integrations/gmail/callback?code=auth-code-1&state={state}",
        follow_redirects=False,
    )
    assert first.status_code == 302
    replay = client.get(
        f"/api/v1/integrations/gmail/callback?code=auth-code-1&state={state}",
        follow_redirects=False,
    )
    assert replay.status_code == 400
    assert "already been used" in replay.json()["detail"]
    assert fake.exchanged == ["auth-code-1"]
    assert (
        app.state.repository.consume_gmail_oauth_state(
            state_hash=hash_oauth_state(state), now_iso=datetime.now(UTC).isoformat()
        )
        is False
    )


def test_tampered_state_is_rejected_without_consuming_original(tmp_path: Path) -> None:
    app, client, fake = _client(tmp_path)
    state = _pending_state(app)
    replacement = "A" if state[-1] != "A" else "B"
    tampered = state[:-1] + replacement

    rejected = client.get(
        f"/api/v1/integrations/gmail/callback?code=c&state={tampered}",
        follow_redirects=False,
    )
    assert rejected.status_code == 400
    assert fake.exchanged == []

    original = client.get(
        f"/api/v1/integrations/gmail/callback?code=c&state={state}",
        follow_redirects=False,
    )
    assert original.status_code == 302
    assert fake.exchanged == ["c"]


def test_expired_state_is_rejected(tmp_path: Path) -> None:
    app, client, fake = _client(tmp_path)
    past = datetime.now(UTC).timestamp() - 700
    stale_state = create_oauth_state(STATE_SECRET, now=past)
    app.state.repository.create_gmail_oauth_state(
        state_hash=hash_oauth_state(stale_state),
        expires_at=(datetime.now(UTC) - timedelta(seconds=100)).isoformat(),
    )
    rejected = client.get(
        f"/api/v1/integrations/gmail/callback?code=c&state={stale_state}",
        follow_redirects=False,
    )
    assert rejected.status_code == 400
    assert fake.exchanged == []


def test_concurrent_state_consumption_allows_only_one(tmp_path: Path) -> None:
    app, _, fake = _client(tmp_path)
    repo = app.state.repository
    state_hash = hash_oauth_state(create_oauth_state(STATE_SECRET))
    repo.create_gmail_oauth_state(
        state_hash=state_hash,
        expires_at=(datetime.now(UTC) + timedelta(seconds=600)).isoformat(),
    )
    now_iso = datetime.now(UTC).isoformat()
    with ThreadPoolExecutor(max_workers=8) as pool:
        repo_results = list(
            pool.map(
                lambda _: repo.consume_gmail_oauth_state(
                    state_hash=state_hash, now_iso=now_iso
                ),
                range(8),
            )
        )
    assert repo_results.count(True) == 1

    http_state = _pending_state(app)

    def hit_callback(_: int) -> int:
        return TestClient(app).get(
            f"/api/v1/integrations/gmail/callback?code=concurrent&state={http_state}",
            follow_redirects=False,
        ).status_code

    with ThreadPoolExecutor(max_workers=6) as pool:
        codes = list(pool.map(hit_callback, range(6)))
    assert codes.count(302) == 1
    assert codes.count(400) == 5
    assert fake.exchanged == ["concurrent"]


def test_status_reports_connection_for_owner_only(tmp_path: Path) -> None:
    app, client, _ = _client(tmp_path)
    assert client.get("/api/v1/integrations/gmail/status").status_code == 401
    _login(client)
    before = client.get("/api/v1/integrations/gmail/status")
    assert before.status_code == 200
    assert before.json() == {
        "connected": False,
        "status": "disconnected",
        "account_email": "",
    }

    state = _pending_state(app)
    client.get(
        f"/api/v1/integrations/gmail/callback?code=c&state={state}",
        follow_redirects=False,
    )
    after = client.get("/api/v1/integrations/gmail/status")
    assert after.status_code == 200
    assert after.json() == {
        "connected": True,
        "status": "connected",
        "account_email": "prospect-mailbox@gmail.com",
    }
    assert REFRESH_TOKEN not in after.text
