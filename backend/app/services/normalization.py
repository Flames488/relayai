from __future__ import annotations

import re
from urllib.parse import urlparse


def normalize_business_name(name: str) -> str:
    cleaned = re.sub(r"[^a-z0-9\s]", " ", name.strip().lower())
    return re.sub(r"\s+", " ", cleaned).strip()


def extract_domain(website_url: str | None) -> str | None:
    if not website_url or not website_url.strip():
        return None
    raw = website_url.strip()
    if "://" not in raw:
        raw = f"https://{raw}"
    parsed = urlparse(raw)
    host = (parsed.hostname or "").lower().strip(".")
    if host.startswith("www."):
        host = host[4:]
    return host or None


def normalize_url(url: str | None) -> str | None:
    if not url or not url.strip():
        return None
    raw = url.strip()
    if "://" not in raw:
        raw = f"https://{raw}"
    parsed = urlparse(raw)
    if not parsed.netloc:
        return None
    scheme = (parsed.scheme or "https").lower()
    netloc = parsed.netloc.lower()
    path = parsed.path.rstrip("/")
    query = f"?{parsed.query}" if parsed.query else ""
    return f"{scheme}://{netloc}{path}{query}"


def normalize_phone(phone: str | None) -> str | None:
    if not phone or not phone.strip():
        return None
    stripped = phone.strip()
    has_plus = stripped.startswith("+")
    digits = re.sub(r"\D", "", stripped)
    if not digits:
        return None
    return f"+{digits}" if has_plus else digits


def normalize_email(email: str | None) -> str | None:
    if not email or not email.strip():
        return None
    cleaned = email.strip().lower()
    return cleaned if "@" in cleaned else None
