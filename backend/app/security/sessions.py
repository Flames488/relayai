from __future__ import annotations

from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

_SESSION_SALT = "relay-owner-session"
_CHALLENGE_SALT = "relay-2fa-challenge"


def create_session_token(owner_email: str, secret: str) -> str:
    serializer = URLSafeTimedSerializer(secret, salt=_SESSION_SALT)
    return serializer.dumps({"sub": owner_email.strip().lower(), "type": "session"})


def verify_session_token(token: str, secret: str, max_age: int) -> dict[str, str] | None:
    if not token or not secret:
        return None
    serializer = URLSafeTimedSerializer(secret, salt=_SESSION_SALT)
    try:
        payload = serializer.loads(token, max_age=max_age)
    except (BadSignature, SignatureExpired):
        return None
    if not isinstance(payload, dict) or payload.get("type") != "session":
        return None
    return payload


def create_2fa_challenge_token(owner_email: str, secret: str) -> str:
    serializer = URLSafeTimedSerializer(secret, salt=_CHALLENGE_SALT)
    return serializer.dumps({"sub": owner_email.strip().lower(), "type": "2fa_challenge"})


def verify_2fa_challenge_token(token: str, secret: str, max_age: int) -> dict[str, str] | None:
    if not token or not secret:
        return None
    serializer = URLSafeTimedSerializer(secret, salt=_CHALLENGE_SALT)
    try:
        payload = serializer.loads(token, max_age=max_age)
    except (BadSignature, SignatureExpired):
        return None
    if not isinstance(payload, dict) or payload.get("type") != "2fa_challenge":
        return None
    return payload
