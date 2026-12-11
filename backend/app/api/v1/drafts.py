from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.integrations.deps import get_ai_client, get_repository
from app.integrations.groq_client import AIResponseError, AIUnavailableError, GroqClient
from app.integrations.repository import RelayRepository
from app.schemas.domain import DraftCreate, DraftOut, DraftStatus, DraftUpdate
from app.schemas.outreach import DraftGenerationRequest
from app.security.csrf import require_csrf
from app.security.dependencies import OwnerPrincipal, require_owner
from app.services.outreach import OutreachGenerationError, OutreachService
from app.services.system_control import SystemPausedError

router = APIRouter(prefix="/drafts", tags=["drafts"])


@router.get("", response_model=list[DraftOut])
def list_drafts(
    _: Annotated[OwnerPrincipal, Depends(require_owner)],
    repo: Annotated[RelayRepository, Depends(get_repository)],
    lead_id: Annotated[str | None, Query()] = None,
    draft_status: Annotated[DraftStatus | None, Query(alias="status")] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[DraftOut]:
    rows = repo.list_drafts(lead_id=lead_id, status=draft_status, limit=limit)
    return [DraftOut(**row) for row in rows]


@router.post("", response_model=DraftOut, status_code=status.HTTP_201_CREATED)
def create_draft(
    payload: DraftCreate,
    owner: Annotated[OwnerPrincipal, Depends(require_owner)],
    repo: Annotated[RelayRepository, Depends(get_repository)],
    _csrf: Annotated[None, Depends(require_csrf)],
) -> DraftOut:
    created = repo.create_draft(payload.model_dump(), actor_id=owner.email)
    return DraftOut(**created)


@router.post("/generate", response_model=DraftOut, status_code=status.HTTP_201_CREATED)
def generate_draft(
    payload: DraftGenerationRequest,
    owner: Annotated[OwnerPrincipal, Depends(require_owner)],
    repo: Annotated[RelayRepository, Depends(get_repository)],
    ai_client: Annotated[GroqClient, Depends(get_ai_client)],
    _csrf: Annotated[None, Depends(require_csrf)],
) -> DraftOut:
    service = OutreachService(repo, ai_client)
    try:
        created = service.generate(lead_id=payload.lead_id, actor_id=owner.email)
    except SystemPausedError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except OutreachGenerationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except AIUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)
        ) from exc
    except AIResponseError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
    return DraftOut(**created)


@router.patch("/{draft_id}", response_model=DraftOut)
def update_draft(
    draft_id: str,
    payload: DraftUpdate,
    owner: Annotated[OwnerPrincipal, Depends(require_owner)],
    repo: Annotated[RelayRepository, Depends(get_repository)],
    _csrf: Annotated[None, Depends(require_csrf)],
) -> DraftOut:
    updated = repo.update_draft(
        draft_id,
        payload.model_dump(exclude_unset=True),
        actor_id=owner.email,
    )
    return DraftOut(**updated)
