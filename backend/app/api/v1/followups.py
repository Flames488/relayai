from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status

from app.core.config import Settings, get_settings
from app.integrations.deps import get_repository
from app.integrations.repository import RelayRepository
from app.schemas.domain import FollowupScheduleOut, FollowupStatusResponse
from app.security.csrf import require_csrf
from app.security.dependencies import OwnerPrincipal, require_owner
from app.services.followups import FollowupError, FollowupService
from app.services.system_control import SystemPausedError

router = APIRouter(prefix="/leads", tags=["followups"])


@router.get("/{lead_id}/followups", response_model=FollowupStatusResponse)
def followup_status(
    lead_id: str,
    _: Annotated[OwnerPrincipal, Depends(require_owner)],
    repo: Annotated[RelayRepository, Depends(get_repository)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> FollowupStatusResponse:
    service = FollowupService(repo, settings)
    return FollowupStatusResponse(**service.status(lead_id=lead_id))


@router.post(
    "/{lead_id}/followups",
    response_model=FollowupScheduleOut,
    status_code=status.HTTP_201_CREATED,
)
def schedule_followup(
    lead_id: str,
    owner: Annotated[OwnerPrincipal, Depends(require_owner)],
    repo: Annotated[RelayRepository, Depends(get_repository)],
    settings: Annotated[Settings, Depends(get_settings)],
    _csrf: Annotated[None, Depends(require_csrf)],
) -> FollowupScheduleOut:
    service = FollowupService(repo, settings)
    try:
        created = service.schedule(lead_id=lead_id, actor_id=owner.email)
    except SystemPausedError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except FollowupError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    return FollowupScheduleOut(**created)


@router.post(
    "/{lead_id}/followups/{schedule_id}/cancel",
    response_model=FollowupScheduleOut,
)
def cancel_followup(
    lead_id: str,
    schedule_id: str,
    owner: Annotated[OwnerPrincipal, Depends(require_owner)],
    repo: Annotated[RelayRepository, Depends(get_repository)],
    settings: Annotated[Settings, Depends(get_settings)],
    _csrf: Annotated[None, Depends(require_csrf)],
) -> FollowupScheduleOut:
    repo.get_lead(lead_id)
    service = FollowupService(repo, settings)
    return FollowupScheduleOut(
        **service.cancel(
            schedule_id=schedule_id,
            reason="manual",
            actor_id=owner.email,
        )
    )
