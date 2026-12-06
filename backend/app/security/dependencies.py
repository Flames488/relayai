from __future__ import annotations

from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status

from app.core.config import Settings, get_settings
from app.security.passwords import constant_time_email_match
from app.security.sessions import verify_session_token


@dataclass(frozen=True)
class OwnerPrincipal:
    email: str


def require_owner(
    request: Request,
    settings: Annotated[Settings, Depends(get_settings)],
) -> OwnerPrincipal:
    token = request.cookies.get(settings.cookie_name, "")
    payload = verify_session_token(
        token=token,
        secret=settings.effective_session_secret,
        max_age=settings.session_ttl_seconds,
    )
    if not payload or not settings.owner_email.strip():
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
        )

    subject = str(payload.get("sub", ""))
    if not constant_time_email_match(subject, settings.owner_email):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid owner session.",
        )

    return OwnerPrincipal(email=settings.owner_email.strip().lower())
