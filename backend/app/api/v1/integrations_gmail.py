from __future__ import annotations

import hmac
import logging
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from fastapi.responses import RedirectResponse

from app.core.config import Settings, get_settings
from app.integrations.deps import (
    get_ai_client,
    get_google_oauth_client,
    get_repository,
    get_telegram_client,
)
from app.integrations.google_oauth import (
    GMAIL_READONLY_SCOPE,
    GoogleOAuthClient,
    GoogleOAuthError,
    GoogleOAuthUnavailableError,
)
from app.integrations.groq_client import GroqClient
from app.integrations.repository import RelayRepository
from app.integrations.telegram_client import TelegramClient
from app.security.csrf import require_csrf
from app.security.dependencies import OwnerPrincipal, require_owner
from app.security.oauth_state import (
    OAUTH_STATE_TTL_SECONDS,
    create_oauth_state,
    hash_oauth_state,
    verify_oauth_state,
)
from app.security.token_crypto import TokenCryptoError, encrypt_token
from app.services.gmail_sync import GmailSyncService

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/integrations/gmail", tags=["gmail"])


def _ensure_configured(settings: Settings) -> None:
    if not settings.gmail_oauth_configured:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "Gmail OAuth is not configured. Set GOOGLE_OAUTH_CLIENT_ID, "
                "GOOGLE_OAUTH_CLIENT_SECRET and GOOGLE_OAUTH_REDIRECT_URI."
            ),
        )
    if not settings.gmail_token_encryption_key.strip():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="GMAIL_TOKEN_ENCRYPTION_KEY is not configured.",
        )


@router.get("/status")
def gmail_status(
    _: Annotated[OwnerPrincipal, Depends(require_owner)],
    repo: Annotated[RelayRepository, Depends(get_repository)],
) -> dict[str, object]:
    """Owner-only connection summary. Never returns tokens or secrets."""
    connection = repo.get_gmail_connection()
    if not connection:
        return {"connected": False, "status": "disconnected", "account_email": ""}
    status_value = str(connection.get("status") or "disconnected")
    return {
        "connected": status_value == "connected",
        "status": status_value,
        "account_email": str(connection.get("account_email") or ""),
    }


def _sync_service(
    *,
    repo: RelayRepository,
    settings: Settings,
    oauth: GoogleOAuthClient,
    telegram: TelegramClient,
    ai_client: GroqClient,
) -> GmailSyncService:
    return GmailSyncService(
        repo=repo,
        oauth=oauth,
        settings=settings,
        telegram=telegram,
        ai_client=ai_client,
    )


@router.post("/sync")
def sync_gmail_now(
    owner: Annotated[OwnerPrincipal, Depends(require_owner)],
    repo: Annotated[RelayRepository, Depends(get_repository)],
    settings: Annotated[Settings, Depends(get_settings)],
    oauth: Annotated[GoogleOAuthClient, Depends(get_google_oauth_client)],
    telegram: Annotated[TelegramClient, Depends(get_telegram_client)],
    ai_client: Annotated[GroqClient, Depends(get_ai_client)],
    _csrf: Annotated[None, Depends(require_csrf)],
) -> dict[str, Any]:
    """Owner-triggered read-only Gmail sync."""
    try:
        return _sync_service(
            repo=repo, settings=settings, oauth=oauth, telegram=telegram, ai_client=ai_client
        ).run(actor_id=owner.email)
    except Exception as exc:
        logger.error("Gmail sync failed: %s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Gmail sync failed. Check Render logs.",
        ) from exc


@router.post("/sync/scheduled")
def sync_gmail_scheduled(
    repo: Annotated[RelayRepository, Depends(get_repository)],
    settings: Annotated[Settings, Depends(get_settings)],
    oauth: Annotated[GoogleOAuthClient, Depends(get_google_oauth_client)],
    telegram: Annotated[TelegramClient, Depends(get_telegram_client)],
    ai_client: Annotated[GroqClient, Depends(get_ai_client)],
    x_gmail_sync_token: Annotated[str, Header(alias="X-Gmail-Sync-Token")] = "",
) -> dict[str, Any]:
    """Token-authenticated read-only polling endpoint for the scheduler."""
    configured = [
        item.strip()
        for item in (
            settings.gmail_sync_token,
            settings.gmail_sync_previous_token,
        )
        if item.strip()
    ]
    if not configured:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="GMAIL_SYNC_TOKEN is not configured.",
        )
    provided = x_gmail_sync_token.strip()
    accepted = False
    for expected in configured:
        if provided and hmac.compare_digest(provided, expected):
            accepted = True
    if not accepted:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid Gmail sync token.",
        )
    try:
        return _sync_service(
            repo=repo, settings=settings, oauth=oauth, telegram=telegram, ai_client=ai_client
        ).run()
    except Exception as exc:
        logger.error("Scheduled Gmail sync failed: %s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Gmail sync failed. Check Render logs.",
        ) from exc


@router.get("/connect")
def connect_gmail(
    _: Annotated[OwnerPrincipal, Depends(require_owner)],
    repo: Annotated[RelayRepository, Depends(get_repository)],
    settings: Annotated[Settings, Depends(get_settings)],
    oauth: Annotated[GoogleOAuthClient, Depends(get_google_oauth_client)],
) -> RedirectResponse:
    """Owner-only start of the Google OAuth consent redirect."""
    _ensure_configured(settings)
    state = create_oauth_state(settings.effective_gmail_state_secret)
    repo.create_gmail_oauth_state(
        state_hash=hash_oauth_state(state),
        expires_at=(
            datetime.now(UTC) + timedelta(seconds=OAUTH_STATE_TTL_SECONDS)
        ).isoformat(),
    )
    try:
        authorization_url = oauth.build_authorization_url(state=state)
    except GoogleOAuthUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)
        ) from exc
    return RedirectResponse(authorization_url, status_code=status.HTTP_302_FOUND)


@router.get("/callback")
def gmail_oauth_callback(
    repo: Annotated[RelayRepository, Depends(get_repository)],
    settings: Annotated[Settings, Depends(get_settings)],
    oauth: Annotated[GoogleOAuthClient, Depends(get_google_oauth_client)],
    code: Annotated[str | None, Query()] = None,
    state: Annotated[str | None, Query()] = None,
    error: Annotated[str | None, Query()] = None,
) -> RedirectResponse:
    """Google redirect target. Public (no session); protected by signed state."""
    if not verify_oauth_state(state or "", settings.effective_gmail_state_secret):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired OAuth state.",
        )
    if not repo.consume_gmail_oauth_state(
        state_hash=hash_oauth_state(state or ""),
        now_iso=datetime.now(UTC).isoformat(),
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="OAuth state has already been used or has expired.",
        )
    if error:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Google authorization was denied.",
        )
    if not code:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Missing authorization code.",
        )
    _ensure_configured(settings)

    try:
        token_response = oauth.exchange_code(code=code)
    except GoogleOAuthUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)
        ) from exc
    except GoogleOAuthError as exc:
        logger.warning("Gmail OAuth code exchange failed: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Google OAuth code exchange failed.",
        ) from exc

    refresh_token = token_response.get("refresh_token")
    if not isinstance(refresh_token, str) or not refresh_token.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                "Google did not return a refresh token. Reconnect and grant "
                "offline access."
            ),
        )
    try:
        encrypted_refresh_token = encrypt_token(
            refresh_token, settings.gmail_token_encryption_key
        )
    except TokenCryptoError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)
        ) from exc

    account_email = ""
    access_token = token_response.get("access_token")
    if isinstance(access_token, str) and access_token.strip():
        try:
            account_email = oauth.get_profile_email(access_token=access_token)
        except GoogleOAuthError:
            logger.warning("Gmail profile lookup failed during OAuth callback.")

    repo.upsert_gmail_connection(
        {
            "account_email": account_email,
            "refresh_token_encrypted": encrypted_refresh_token,
            "scopes": str(token_response.get("scope") or GMAIL_READONLY_SCOPE),
            "status": "connected",
        },
        actor_id="owner:gmail-oauth",
    )
    redirect_to = (
        f"{settings.frontend_base_url.rstrip('/')}/app/settings?gmail=connected"
    )
    return RedirectResponse(redirect_to, status_code=status.HTTP_302_FOUND)
