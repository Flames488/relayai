from __future__ import annotations

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.core.config import Settings, get_settings
from app.integrations.deps import get_repository, get_resend_client, get_telegram_client
from app.integrations.repository import RelayRepository
from app.integrations.resend_client import EmailDeliveryError, EmailUnavailableError, ResendClient
from app.integrations.telegram_client import (
    TelegramClient,
    TelegramDeliveryError,
    TelegramUnavailableError,
)
from app.schemas.domain import (
    ApprovalCreate,
    ApprovalDecisionRequest,
    ApprovalOut,
    ApprovalStatus,
    OutboundMessageOut,
)
from app.security.csrf import require_csrf
from app.security.dependencies import OwnerPrincipal, require_owner
from app.services.email_delivery import EmailDeliveryService, SendBlockedError
from app.services.system_control import SystemPausedError

router = APIRouter(prefix="/approvals", tags=["approvals"])
logger = logging.getLogger(__name__)


@router.get("", response_model=list[ApprovalOut])
def list_approvals(
    _: Annotated[OwnerPrincipal, Depends(require_owner)],
    repo: Annotated[RelayRepository, Depends(get_repository)],
    lead_id: Annotated[str | None, Query()] = None,
    approval_status: Annotated[ApprovalStatus | None, Query(alias="status")] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[ApprovalOut]:
    rows = repo.list_approvals(lead_id=lead_id, status=approval_status, limit=limit)
    return [ApprovalOut(**row) for row in rows]


@router.post("", response_model=ApprovalOut, status_code=status.HTTP_201_CREATED)
def create_approval(
    payload: ApprovalCreate,
    owner: Annotated[OwnerPrincipal, Depends(require_owner)],
    repo: Annotated[RelayRepository, Depends(get_repository)],
    telegram: Annotated[TelegramClient, Depends(get_telegram_client)],
    settings: Annotated[Settings, Depends(get_settings)],
    _csrf: Annotated[None, Depends(require_csrf)],
) -> ApprovalOut:
    created = repo.create_approval(
        draft_id=payload.draft_id,
        expires_in_minutes=payload.expires_in_minutes,
        actor_id=owner.email,
    )
    telegram_notified = False
    if telegram.configured and settings.telegram_allowed_user_id_set:
        try:
            lead = repo.get_lead(created["lead_id"])
            for chat_id in settings.telegram_allowed_user_id_set:
                telegram.send_approval_request(
                    chat_id=chat_id,
                    approval=created,
                    lead=lead,
                )
            telegram_notified = True
        except (TelegramUnavailableError, TelegramDeliveryError) as exc:
            logger.warning("Telegram approval notification failed: %s", exc)
    return ApprovalOut(**created, telegram_notified=telegram_notified)


@router.post("/{approval_id}/send", response_model=OutboundMessageOut)
def send_approved_message(
    approval_id: str,
    owner: Annotated[OwnerPrincipal, Depends(require_owner)],
    repo: Annotated[RelayRepository, Depends(get_repository)],
    sender: Annotated[ResendClient, Depends(get_resend_client)],
    _csrf: Annotated[None, Depends(require_csrf)],
) -> OutboundMessageOut:
    service = EmailDeliveryService(repo, sender)
    try:
        result = service.send(approval_id=approval_id, actor_id=owner.email)
    except SystemPausedError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except SendBlockedError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except EmailUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)
        ) from exc
    except EmailDeliveryError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
    return OutboundMessageOut(**result)


@router.post("/{approval_id}/decide", response_model=ApprovalOut)
def decide_approval(
    approval_id: str,
    payload: ApprovalDecisionRequest,
    owner: Annotated[OwnerPrincipal, Depends(require_owner)],
    repo: Annotated[RelayRepository, Depends(get_repository)],
    _csrf: Annotated[None, Depends(require_csrf)],
) -> ApprovalOut:
    updated = repo.decide_approval(
        approval_id=approval_id,
        decision=payload.decision,
        approver_type="dashboard",
        approver_id=owner.email,
    )
    return ApprovalOut(**updated)
