from __future__ import annotations

import hmac
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request, status

from app.core.config import Settings, get_settings
from app.integrations.deps import (
    get_repository,
    get_resend_client,
    get_telegram_client,
)
from app.integrations.repository import RelayRepository
from app.integrations.resend_client import ResendClient
from app.integrations.telegram_client import (
    TelegramClient,
    TelegramDeliveryError,
    TelegramUnavailableError,
)
from app.security.csrf import require_csrf
from app.security.dependencies import OwnerPrincipal, require_owner
from app.services.email_delivery import EmailDeliveryService
from app.services.telegram_approvals import TelegramApprovalService

router = APIRouter(prefix="/telegram", tags=["telegram"])


def _send_digest(
    *,
    repo: RelayRepository,
    telegram: TelegramClient,
    settings: Settings,
    prepare: bool = False,
) -> dict[str, Any]:
    service = TelegramApprovalService(repo=repo, telegram=telegram, settings=settings)
    try:
        prepared = (
            service.prepare_pending_approvals(actor_id="scheduler:telegram-digest")
            if prepare
            else 0
        )
        result = service.send_pending_digest()
        result["prepared"] = prepared
        return result
    except TelegramUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)
        ) from exc
    except TelegramDeliveryError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)
        ) from exc


@router.post("/digest")
def send_digest(
    _: Annotated[OwnerPrincipal, Depends(require_owner)],
    repo: Annotated[RelayRepository, Depends(get_repository)],
    telegram: Annotated[TelegramClient, Depends(get_telegram_client)],
    settings: Annotated[Settings, Depends(get_settings)],
    _csrf: Annotated[None, Depends(require_csrf)],
) -> dict[str, Any]:
    """Owner-triggered morning digest from the dashboard."""
    return _send_digest(repo=repo, telegram=telegram, settings=settings)


@router.post("/digest/scheduled")
def send_scheduled_digest(
    request: Request,
    repo: Annotated[RelayRepository, Depends(get_repository)],
    telegram: Annotated[TelegramClient, Depends(get_telegram_client)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> dict[str, Any]:
    """Token-authenticated digest for a daily scheduler (Render Cron or GitHub Actions)."""
    expected = settings.telegram_digest_token.strip()
    if not expected:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="TELEGRAM_DIGEST_TOKEN is not configured.",
        )
    provided = request.headers.get("x-digest-token", "")
    if not provided or not hmac.compare_digest(provided, expected):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid digest token.",
        )
    return _send_digest(
        repo=repo, telegram=telegram, settings=settings, prepare=True
    )


@router.post("/webhook")
async def telegram_webhook(
    request: Request,
    settings: Annotated[Settings, Depends(get_settings)],
    repo: Annotated[RelayRepository, Depends(get_repository)],
    telegram: Annotated[TelegramClient, Depends(get_telegram_client)],
    resend: Annotated[ResendClient, Depends(get_resend_client)],
) -> dict[str, Any]:
    expected_secret = settings.telegram_webhook_secret.strip()
    provided_secret = request.headers.get("x-telegram-bot-api-secret-token", "")
    if (
        not expected_secret
        or not provided_secret
        or not hmac.compare_digest(provided_secret, expected_secret)
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid Telegram webhook secret.",
        )
    if not settings.telegram_bot_token.strip():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Telegram bot token is not configured.",
        )

    try:
        update = await request.json()
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid Telegram update payload.",
        ) from exc
    if not isinstance(update, dict):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid Telegram update payload.",
        )

    service = TelegramApprovalService(
        repo=repo,
        telegram=telegram,
        settings=settings,
        email_service=EmailDeliveryService(repo, resend),
    )
    try:
        result = service.handle_update(update)
    except TelegramDeliveryError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc
    return {"ok": True, "result": result}
