"""HMAC-signed, time-limited OAuth state values (CSRF protection for the redirect callback)."""
from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import time

_SEPARATOR = "."
OAUTH_STATE_TTL_SECONDS = 600


def hash_oauth_state(token: str) -> str:
    """Stable hash stored server-side so raw state tokens are never persisted."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _sign(secret: str, payload: str) -> str:
    digest = hmac.new(secret.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).digest()
    return base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")


def create_oauth_state(
    secret: str, *, ttl_seconds: int = 600, now: float | None = None
) -> str:
    if not secret:
        raise ValueError("OAuth state secret is not configured.")
    timestamp = int(time.time() if now is None else now)
    nonce = secrets.token_urlsafe(16)
    payload = f"{timestamp}{_SEPARATOR}{nonce}"
    return f"{payload}{_SEPARATOR}{_sign(secret, payload)}"


def verify_oauth_state(
    token: str,
    secret: str,
    *,
    max_age_seconds: int = 600,
    now: float | None = None,
) -> bool:
    if not token or not secret:
        return False
    parts = token.split(_SEPARATOR)
    if len(parts) != 3:
        return False
    timestamp_text, nonce, signature = parts
    if not nonce or not signature:
        return False
    try:
        timestamp = int(timestamp_text)
    except ValueError:
        return False
    current = time.time() if now is None else now
    if abs(current - timestamp) > max_age_seconds:
        return False
    expected = _sign(secret, f"{timestamp_text}{_SEPARATOR}{nonce}")
    return hmac.compare_digest(signature, expected)
