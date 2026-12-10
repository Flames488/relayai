from __future__ import annotations

import hmac

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

_ph = PasswordHasher()


def hash_password(password: str) -> str:
    return _ph.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    if not password or not password_hash:
        return False
    try:
        return _ph.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def constant_time_email_match(provided: str, expected: str) -> bool:
    return hmac.compare_digest(provided.strip().lower(), expected.strip().lower())


def constant_time_identifier_match(provided: str, *allowed: str) -> bool:
    """Compare a login identifier against every configured owner identifier."""
    candidate = provided.strip().lower()
    matched = False
    for value in allowed:
        if not value.strip():
            continue
        if hmac.compare_digest(candidate, value.strip().lower()):
            matched = True
    return matched
