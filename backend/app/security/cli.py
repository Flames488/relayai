"""CLI utilities for generating owner password hashes, TOTP secrets, and recovery codes."""
from __future__ import annotations

import argparse
import getpass
import secrets

from app.core.config import Settings
from app.security.passwords import hash_password
from app.security.totp import (
    build_totp_uri,
    generate_recovery_codes,
    generate_totp_secret,
)


def main() -> None:
    parser = argparse.ArgumentParser(description="Relay security bootstrap helper")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("hash-password", help="Generate an Argon2 hash for OWNER_PASSWORD_HASH")
    totp_parser = sub.add_parser("generate-totp", help="Generate OWNER_TOTP_SECRET and provisioning URI")
    totp_parser.add_argument("--email", required=True, help="Owner email for authenticator label")
    sub.add_parser(
        "generate-recovery-codes",
        help="Generate 8 one-time recovery codes and their SHA-256 hashes",
    )
    sub.add_parser("generate-secrets", help="Generate random SESSION_SECRET and CSRF_SECRET values")
    sub.add_parser(
        "check-config",
        help="List missing pilot configuration names (never secret values)",
    )

    args = parser.parse_args()

    if args.command == "hash-password":
        pw = getpass.getpass("Enter owner password: ")
        confirm = getpass.getpass("Confirm owner password: ")
        if pw != confirm or len(pw) < 12:
            raise SystemExit("Passwords did not match or were shorter than 12 characters.")
        print(f"OWNER_PASSWORD_HASH={hash_password(pw)}")
    elif args.command == "generate-totp":
        secret = generate_totp_secret()
        uri = build_totp_uri(secret=secret, owner_email=args.email)
        print(f"OWNER_TOTP_SECRET={secret}")
        print(f"PROVISIONING_URI={uri}")
    elif args.command == "generate-recovery-codes":
        plain, hashed = generate_recovery_codes()
        print("Save these one-time recovery codes safely (shown once):")
        for code in plain:
            print(f"  {code}")
        print("\nSet in backend environment:")
        print(f"OWNER_RECOVERY_CODE_HASHES={','.join(hashed)}")
    elif args.command == "generate-secrets":
        print(f"SESSION_SECRET={secrets.token_urlsafe(48)}")
        print(f"CSRF_SECRET={secrets.token_urlsafe(48)}")
    elif args.command == "check-config":
        missing = Settings().missing_config
        if not missing:
            print("All pilot configuration is present.")
            return
        print("Missing pilot configuration:")
        for item in missing:
            print(f"  - {item}")
        raise SystemExit(1)


if __name__ == "__main__":
    main()
