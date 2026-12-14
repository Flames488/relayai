"""Symmetric encryption for stored OAuth refresh tokens (Fernet / AES-128-CBC + HMAC)."""
from __future__ import annotations

from cryptography.fernet import Fernet, InvalidToken


class TokenCryptoError(Exception):
    """Raised when token encryption or decryption cannot be performed safely."""


def _fernet(key: str) -> Fernet:
    raw = (key or "").strip().encode("ascii", errors="ignore")
    if not raw:
        raise TokenCryptoError("GMAIL_TOKEN_ENCRYPTION_KEY is not configured.")
    try:
        return Fernet(raw)
    except (ValueError, TypeError):
        raise TokenCryptoError(
            "GMAIL_TOKEN_ENCRYPTION_KEY is not a valid Fernet key."
        ) from None


def encrypt_token(plaintext: str, key: str) -> str:
    return _fernet(key).encrypt(plaintext.encode("utf-8")).decode("ascii")


def decrypt_token(ciphertext: str, key: str) -> str:
    try:
        return _fernet(key).decrypt(ciphertext.encode("ascii")).decode("utf-8")
    except (InvalidToken, ValueError, TypeError):
        raise TokenCryptoError("Stored Gmail token could not be decrypted.") from None
