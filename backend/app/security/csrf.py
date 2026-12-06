from __future__ import annotations

import hmac
import secrets
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from app.core.config import Settings, get_settings

_CSRF_SALT = "relay-csrf-token"


def generate_csrf_token(secret: str) -> str:
    serializer = URLSafeTimedSerializer(secret, salt=_CSRF_SALT)
    return serializer.dumps({"nonce": secrets.token_urlsafe(16)})


def verify_csrf_token(token: str, secret: str, max_age: int = 43200) -> bool:
    if not token or not secret:
        return False
    serializer = URLSafeTimedSerializer(secret, salt=_CSRF_SALT)
    try:
        payload = serializer.loads(token, max_age=max_age)
    except (BadSignature, SignatureExpired):
        return False
    return isinstance(payload, dict) and bool(payload.get("nonce"))


def require_csrf(request: Request, settings: Annotated[Settings, Depends(get_settings)]) -> None:
    """Validate Origin (when present) and double-submit CSRF cookie + header."""
    origin = request.headers.get("origin")
    if origin:
        normalized_origin = origin.rstrip("/")
        if normalized_origin not in settings.cors_origin_list:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Origin is not allowed.",
            )

    cookie_token = request.cookies.get(settings.csrf_cookie_name, "")
    header_token = request.headers.get("x-csrf-token", "")
    if (
        not cookie_token
        or not header_token
        or not hmac.compare_digest(cookie_token, header_token)
        or not verify_csrf_token(header_token, settings.effective_csrf_secret, settings.session_ttl_seconds)
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid or missing CSRF token.",
        )
