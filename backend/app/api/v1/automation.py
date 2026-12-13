from __future__ import annotations

import hmac
import logging
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, HTTPException, status

from app.core.config import Settings, get_settings
from app.integrations.deps import (
    get_ai_client,
    get_discovery_source,
    get_google_maps_source,
    get_repository,
    get_telegram_client,
)
from app.integrations.google_maps import GoogleMapsDiscoverySource
from app.integrations.groq_client import GroqClient
from app.integrations.overpass import OverpassDiscoverySource
from app.integrations.repository import RelayRepository
from app.integrations.telegram_client import (
    TelegramClient,
    TelegramDeliveryError,
    TelegramUnavailableError,
)
from app.security.dependencies import OwnerPrincipal, require_owner
from app.services.automation import AutomationService
from app.services.system_control import SystemPausedError

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/automation", tags=["automation"])


def _require_token(provided: str, settings: Settings) -> None:
    expected = settings.automation_run_token.strip()
    if not expected:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="AUTOMATION_RUN_TOKEN is not configured.",
        )
    if not provided or not hmac.compare_digest(provided, expected):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid automation token.",
        )


@router.post("/run")
def run_automation(
    repo: Annotated[RelayRepository, Depends(get_repository)],
    settings: Annotated[Settings, Depends(get_settings)],
    ai_client: Annotated[GroqClient, Depends(get_ai_client)],
    telegram: Annotated[TelegramClient, Depends(get_telegram_client)],
    overpass: Annotated[OverpassDiscoverySource, Depends(get_discovery_source)],
    google: Annotated[GoogleMapsDiscoverySource, Depends(get_google_maps_source)],
    x_automation_token: Annotated[str, Header(alias="X-Automation-Token")] = "",
) -> dict[str, Any]:
    """Token-authenticated daily run for the scheduler (no owner session required)."""
    _require_token(x_automation_token, settings)
    if not settings.automation_enabled:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Scheduled automation is disabled (AUTOMATION_ENABLED=false).",
        )

    service = AutomationService(
        repo=repo,
        settings=settings,
        ai_client=ai_client,
        telegram=telegram,
        overpass_source=overpass,
        google_source=google,
    )
    try:
        return service.run()
    except SystemPausedError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Scheduled automation run failed")
        if telegram.configured and settings.telegram_allowed_user_id_set:
            for chat_id in sorted(settings.telegram_allowed_user_id_set):
                try:
                    telegram.send_message(
                        chat_id=chat_id,
                        text=(
                            "Relay automation run failed before completing. "
                            "Check the Render logs for details."
                        ),
                    )
                except (TelegramUnavailableError, TelegramDeliveryError):
                    continue
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Automation run failed. Check Render logs.",
        ) from exc


@router.get("/status")
def automation_status(
    _: Annotated[OwnerPrincipal, Depends(require_owner)],
    repo: Annotated[RelayRepository, Depends(get_repository)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> dict[str, Any]:
    """Readiness report for the scheduled workflow. Never returns secret values."""
    return {
        "enabled": settings.automation_enabled,
        "run_token_configured": bool(settings.automation_run_token.strip()),
        "schedule": ["10:00", "12:00", "16:00"],
        "timezone": "Africa/Lagos",
        "cities": settings.automation_city_list,
        "categories": settings.automation_category_list,
        "sources": ["openstreetmap_overpass"]
        + (["google_maps_places"] if settings.google_maps_api_key.strip() else []),
        "google_maps_configured": bool(settings.google_maps_api_key.strip()),
        "ai_configured": bool(settings.groq_api_key.strip()),
        "email_configured": bool(
            settings.resend_api_key.strip() and settings.resend_from_email.strip()
        ),
        "telegram_configured": bool(
            settings.telegram_bot_token.strip() and settings.telegram_allowed_user_id_set
        ),
        "paused": repo.is_system_paused(),
        "qualify_min_score": settings.automation_qualify_min_score,
        "per_run_limits": {
            "discovery": settings.automation_discovery_limit,
            "research": settings.automation_research_limit,
            "drafts": settings.automation_draft_limit,
        },
    }
