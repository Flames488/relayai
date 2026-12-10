from __future__ import annotations

import hmac
import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, Field, model_validator

from app.core.config import Settings, get_settings
from app.integrations.deps import get_repository
from app.integrations.repository import RelayRepository
from app.security.csrf import generate_csrf_token, require_csrf
from app.security.dependencies import OwnerPrincipal, require_owner
from app.security.passwords import constant_time_identifier_match, verify_password
from app.security.rate_limit import login_rate_limiter
from app.security.sessions import (
    create_2fa_challenge_token,
    create_session_token,
    verify_2fa_challenge_token,
)
from app.security.totp import hash_recovery_code, verify_totp_code

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/auth", tags=["auth"])

_CHALLENGE_COOKIE = "relay_2fa_challenge"


class LoginRequest(BaseModel):
    email: str | None = Field(default=None, min_length=3, max_length=254)
    identifier: str | None = Field(default=None, min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=512)

    @model_validator(mode="after")
    def require_identifier(self) -> LoginRequest:
        if not (self.identifier or self.email):
            raise ValueError("An email or username is required.")
        return self

    @property
    def login_id(self) -> str:
        return (self.identifier or self.email or "").strip()


class LoginResponse(BaseModel):
    authenticated: bool
    requires_totp: bool
    owner_email: str | None = None


class Verify2FARequest(BaseModel):
    code: str = Field(min_length=4, max_length=32)
    is_recovery_code: bool = False


class CsrfResponse(BaseModel):
    csrf_token: str


class MeResponse(BaseModel):
    authenticated: bool
    owner_email: str
    display_name: str
    username: str
    environment: str
    totp_enabled: bool


def _client_key(request: Request, email: str) -> str:
    ip = request.client.host if request.client else "unknown"
    return f"{ip}:{email.strip().lower()}"


def _set_session_cookie(response: Response, token: str, settings: Settings) -> None:
    response.set_cookie(
        key=settings.cookie_name,
        value=token,
        max_age=settings.session_ttl_seconds,
        httponly=True,
        secure=settings.cookie_secure,
        samesite=settings.cookie_samesite,
        path="/",
    )


def _set_csrf_cookie(response: Response, token: str, settings: Settings) -> None:
    response.set_cookie(
        key=settings.csrf_cookie_name,
        value=token,
        max_age=settings.session_ttl_seconds,
        httponly=False,
        secure=settings.cookie_secure,
        samesite=settings.cookie_samesite,
        path="/",
    )


@router.get("/csrf", response_model=CsrfResponse)
def get_csrf_token(
    response: Response,
    settings: Annotated[Settings, Depends(get_settings)],
) -> CsrfResponse:
    token = generate_csrf_token(settings.effective_csrf_secret)
    _set_csrf_cookie(response, token, settings)
    return CsrfResponse(csrf_token=token)


@router.post("/login", response_model=LoginResponse)
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    settings: Annotated[Settings, Depends(get_settings)],
    _: Annotated[None, Depends(require_csrf)],
) -> LoginResponse:
    if not settings.owner_email.strip() or not settings.owner_password_hash.strip():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Owner credentials are not configured on the backend.",
        )

    login_id = payload.login_id
    throttle_key = _client_key(request, login_id)
    allowed, retry_after = login_rate_limiter.check_allowed(throttle_key)
    if not allowed:
        logger.warning("Owner login throttled", extra={"event": "auth.login.throttled"})
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many failed login attempts. Try again later.",
            headers={"Retry-After": str(retry_after)},
        )

    identifier_ok = constant_time_identifier_match(
        login_id, settings.owner_email, settings.owner_username
    )
    password_ok = verify_password(payload.password, settings.owner_password_hash)
    if not (identifier_ok and password_ok):
        lockout = login_rate_limiter.record_failure(
            key=throttle_key,
            max_attempts=settings.login_max_attempts,
            window_seconds=settings.login_window_seconds,
            lockout_seconds=settings.login_lockout_seconds,
        )
        logger.warning("Owner login failed", extra={"event": "auth.login.failed"})
        headers = {"Retry-After": str(lockout)} if lockout else None
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid credentials.",
            headers=headers,
        )

    login_rate_limiter.record_success(throttle_key)
    owner_email = settings.owner_email.strip().lower()

    if settings.totp_enabled:
        if not settings.owner_totp_secret.strip():
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="TOTP is enabled but OWNER_TOTP_SECRET is not configured.",
            )
        challenge = create_2fa_challenge_token(owner_email, settings.effective_session_secret)
        response.set_cookie(
            key=_CHALLENGE_COOKIE,
            value=challenge,
            max_age=settings.challenge_ttl_seconds,
            httponly=True,
            secure=settings.cookie_secure,
            samesite=settings.cookie_samesite,
            path="/",
        )
        logger.info("Owner password verified; awaiting 2FA", extra={"event": "auth.login.challenge"})
        return LoginResponse(authenticated=False, requires_totp=True)

    session_token = create_session_token(owner_email, settings.effective_session_secret)
    _set_session_cookie(response, session_token, settings)
    logger.info("Owner authenticated", extra={"event": "auth.login.success"})
    return LoginResponse(authenticated=True, requires_totp=False, owner_email=owner_email)


@router.post("/verify-2fa", response_model=LoginResponse)
def verify_2fa(
    payload: Verify2FARequest,
    request: Request,
    response: Response,
    settings: Annotated[Settings, Depends(get_settings)],
    repo: Annotated[RelayRepository, Depends(get_repository)],
    _: Annotated[None, Depends(require_csrf)],
) -> LoginResponse:
    if not settings.totp_enabled:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="TOTP is not enabled.")

    challenge_token = request.cookies.get(_CHALLENGE_COOKIE, "")
    challenge = verify_2fa_challenge_token(
        token=challenge_token,
        secret=settings.effective_session_secret,
        max_age=settings.challenge_ttl_seconds,
    )
    if not challenge:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="2FA challenge expired or missing. Please log in again.",
        )

    owner_email = str(challenge.get("sub", ""))
    throttle_key = _client_key(request, f"2fa:{owner_email}")
    allowed, retry_after = login_rate_limiter.check_allowed(throttle_key)
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many failed 2FA attempts. Try again later.",
            headers={"Retry-After": str(retry_after)},
        )

    if payload.is_recovery_code:
        candidate = hash_recovery_code(payload.code)
        verified = False
        for expected in settings.recovery_code_hash_list:
            if hmac.compare_digest(candidate, expected.lower()):
                verified = repo.consume_recovery_code(
                    candidate, actor_id=owner_email
                )
                break
    else:
        verified = verify_totp_code(settings.owner_totp_secret, payload.code)

    if not verified:
        login_rate_limiter.record_failure(
            key=throttle_key,
            max_attempts=settings.login_max_attempts,
            window_seconds=settings.login_window_seconds,
            lockout_seconds=settings.login_lockout_seconds,
        )
        logger.warning("Owner 2FA failed", extra={"event": "auth.2fa.failed"})
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid 2FA code.")

    login_rate_limiter.record_success(throttle_key)
    response.delete_cookie(key=_CHALLENGE_COOKIE, path="/")
    session_token = create_session_token(owner_email, settings.effective_session_secret)
    _set_session_cookie(response, session_token, settings)
    logger.info("Owner 2FA authenticated", extra={"event": "auth.2fa.success"})
    return LoginResponse(authenticated=True, requires_totp=False, owner_email=owner_email)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    response: Response,
    settings: Annotated[Settings, Depends(get_settings)],
    _: Annotated[None, Depends(require_csrf)],
) -> None:
    response.delete_cookie(key=settings.cookie_name, path="/")
    response.delete_cookie(key=_CHALLENGE_COOKIE, path="/")
    logger.info("Owner logged out", extra={"event": "auth.logout"})


@router.get("/me", response_model=MeResponse)
def get_me(
    owner: Annotated[OwnerPrincipal, Depends(require_owner)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> MeResponse:
    return MeResponse(
        authenticated=True,
        owner_email=owner.email,
        display_name=settings.owner_display_name.strip() or owner.email,
        username=settings.owner_username.strip() or owner.email,
        environment=settings.environment,
        totp_enabled=settings.totp_enabled,
    )
