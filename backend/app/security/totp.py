from __future__ import annotations

import hashlib
import hmac
import secrets
from threading import Lock

import pyotp


def generate_totp_secret() -> str:
    return pyotp.random_base32()


def build_totp_uri(secret: str, owner_email: str, issuer: str = "Relay") -> str:
    return pyotp.TOTP(secret).provisioning_uri(name=owner_email, issuer_name=issuer)


def verify_totp_code(secret: str, code: str) -> bool:
    normalized = code.strip().replace(" ", "")
    if not secret or not normalized.isdigit():
        return False
    return pyotp.TOTP(secret).verify(normalized, valid_window=1)


def hash_recovery_code(code: str) -> str:
    normalized = code.strip().upper().replace(" ", "")
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def generate_recovery_codes(count: int = 8) -> tuple[list[str], list[str]]:
    plain_codes: list[str] = []
    hashed_codes: list[str] = []
    for _ in range(count):
        raw = secrets.token_hex(4).upper()
        formatted = f"{raw[:4]}-{raw[4:]}"
        plain_codes.append(formatted)
        hashed_codes.append(hash_recovery_code(formatted))
    return plain_codes, hashed_codes


class RecoveryCodeTracker:
    """Tracks single-use recovery codes consumed in the current runtime.

    Phase 2 will persist consumed recovery code hashes in Supabase so consumption
    also survives Render restarts.
    """

    def __init__(self) -> None:
        self._consumed: set[str] = set()
        self._lock = Lock()

    def consume(self, code: str, allowed_hashes: list[str]) -> bool:
        candidate = hash_recovery_code(code)
        with self._lock:
            if candidate in self._consumed:
                return False
            for expected in allowed_hashes:
                if hmac.compare_digest(candidate, expected.lower()):
                    self._consumed.add(candidate)
                    return True
            return False

    def reset(self) -> None:
        with self._lock:
            self._consumed.clear()


recovery_code_tracker = RecoveryCodeTracker()
