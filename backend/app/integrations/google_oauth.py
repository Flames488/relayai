"""Minimal Google OAuth 2.0 adapter for Gmail read-only access (httpx, no vendor SDK)."""
from __future__ import annotations

from typing import Any
from urllib.parse import urlencode

import httpx

AUTHORIZATION_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
PROFILE_URL = "https://gmail.googleapis.com/gmail/v1/users/me/profile"
GMAIL_READONLY_SCOPE = "https://www.googleapis.com/auth/gmail.readonly"


class GoogleOAuthError(Exception):
    """Raised when Google OAuth cannot complete safely."""


class GoogleOAuthUnavailableError(GoogleOAuthError):
    """Raised when Google OAuth client settings are missing."""


class GoogleOAuthClient:
    def __init__(
        self,
        *,
        client_id: str,
        client_secret: str,
        redirect_uri: str,
        timeout_seconds: float = 20.0,
        client: httpx.Client | None = None,
    ) -> None:
        self._client_id = client_id.strip()
        self._client_secret = client_secret.strip()
        self._redirect_uri = redirect_uri.strip()
        self._client = client or httpx.Client(timeout=timeout_seconds)

    @property
    def configured(self) -> bool:
        return bool(self._client_id and self._client_secret and self._redirect_uri)

    def build_authorization_url(self, *, state: str) -> str:
        if not self.configured:
            raise GoogleOAuthUnavailableError(
                "Google OAuth is not configured. Set GOOGLE_OAUTH_CLIENT_ID, "
                "GOOGLE_OAUTH_CLIENT_SECRET and GOOGLE_OAUTH_REDIRECT_URI."
            )
        query = urlencode(
            {
                "client_id": self._client_id,
                "redirect_uri": self._redirect_uri,
                "response_type": "code",
                "scope": GMAIL_READONLY_SCOPE,
                "state": state,
                "access_type": "offline",
                "prompt": "consent",
                "include_granted_scopes": "true",
            }
        )
        return f"{AUTHORIZATION_URL}?{query}"

    def exchange_code(self, *, code: str) -> dict[str, Any]:
        if not self.configured:
            raise GoogleOAuthUnavailableError("Google OAuth is not configured.")
        try:
            response = self._client.post(
                TOKEN_URL,
                data={
                    "grant_type": "authorization_code",
                    "code": code,
                    "client_id": self._client_id,
                    "client_secret": self._client_secret,
                    "redirect_uri": self._redirect_uri,
                },
            )
        except httpx.HTTPError as exc:
            raise GoogleOAuthError("Google OAuth could not be reached.") from exc
        return _json_object(response, failure="Google rejected the authorization code")

    def get_profile_email(self, *, access_token: str) -> str:
        try:
            response = self._client.get(
                PROFILE_URL, headers={"Authorization": f"Bearer {access_token}"}
            )
        except httpx.HTTPError as exc:
            raise GoogleOAuthError("Gmail profile could not be reached.") from exc
        data = _json_object(response, failure="Gmail profile could not be read")
        return str(data.get("emailAddress") or "").strip().lower()


def _json_object(response: httpx.Response, *, failure: str) -> dict[str, Any]:
    if response.status_code >= 400:
        error_code = ""
        try:
            body = response.json()
            if isinstance(body, dict):
                error_code = str(body.get("error") or "")[:80]
        except ValueError:
            error_code = ""
        suffix = f": {error_code}" if error_code else ""
        raise GoogleOAuthError(f"{failure} ({response.status_code}{suffix}).")
    try:
        data = response.json()
    except ValueError as exc:
        raise GoogleOAuthError("Google returned an unreadable response.") from exc
    if not isinstance(data, dict):
        raise GoogleOAuthError("Google returned an unexpected response shape.")
    return data
