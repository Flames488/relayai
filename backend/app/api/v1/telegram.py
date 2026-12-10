from __future__ import annotations

import hmac
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request, status

from app.core.config import Settings, get_settings
from app.integrations.deps import get_repository, get_telegram_client
from app.integrations.repository import RelayRepository
from app.integrations.telegram_client import (
    TelegramClient,
    TelegramDeliveryError,
)
from app.services.telegram_approvals import TelegramApprovalService

router = APIRouter(prefix="/telegram", tags=["telegram"])


@router.post("/webhook")
async def telegram_webhook(
    request: Request,
    settings: Annotated[Settings, Depends(get_settings)],
    repo: Annotated[RelayRepository, Depends(get_repository)],
    telegram: Annotated[TelegramClient, Depends(get_telegram_client)],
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

    service = TelegramApprovalService(repo=repo, telegram=telegram, settings=settings)
    try:
        result = service.handle_update(update)
    except TelegramDeliveryError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc
    return {"ok": True, "result": result}
