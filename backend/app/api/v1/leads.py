from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.integrations.deps import get_ai_client, get_repository
from app.integrations.groq_client import AIResponseError, AIUnavailableError, GroqClient
from app.integrations.repository import RelayRepository
from app.schemas.domain import (
    ConversationOut,
    InboundMessageOut,
    LeadCreate,
    LeadDetailResponse,
    LeadListResponse,
    LeadOut,
    LeadStage,
    LeadUpdate,
)
from app.schemas.research import ResearchRunListResponse, ResearchRunOut
from app.security.csrf import require_csrf
from app.security.dependencies import OwnerPrincipal, require_owner
from app.services.research import ResearchService
from app.services.system_control import SystemPausedError

router = APIRouter(prefix="/leads", tags=["leads"])


@router.get("", response_model=LeadListResponse)
def list_leads(
    _: Annotated[OwnerPrincipal, Depends(require_owner)],
    repo: Annotated[RelayRepository, Depends(get_repository)],
    q: Annotated[str, Query(max_length=200)] = "",
    stage: Annotated[LeadStage | None, Query()] = None,
    category: Annotated[str | None, Query(max_length=120)] = None,
    location: Annotated[str | None, Query(max_length=160)] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> LeadListResponse:
    items, total = repo.list_leads(
        q=q,
        stage=stage,
        category=category,
        location=location,
        limit=limit,
        offset=offset,
    )
    return LeadListResponse(items=[LeadOut(**item) for item in items], total=total)


@router.post("", response_model=LeadOut, status_code=status.HTTP_201_CREATED)
def create_lead(
    payload: LeadCreate,
    owner: Annotated[OwnerPrincipal, Depends(require_owner)],
    repo: Annotated[RelayRepository, Depends(get_repository)],
    _csrf: Annotated[None, Depends(require_csrf)],
) -> LeadOut:
    created = repo.create_lead(payload.model_dump(), actor_id=owner.email)
    return LeadOut(**created)


@router.get("/{lead_id}", response_model=LeadDetailResponse)
def get_lead_detail(
    lead_id: str,
    _: Annotated[OwnerPrincipal, Depends(require_owner)],
    repo: Annotated[RelayRepository, Depends(get_repository)],
) -> LeadDetailResponse:
    lead = repo.get_lead(lead_id)
    drafts = repo.list_drafts(lead_id=lead_id, limit=25)
    approvals = repo.list_approvals(lead_id=lead_id, limit=25)
    activity = repo.list_audit_logs(entity_type="lead", entity_id=lead_id, limit=25)
    conversation = repo.get_conversation(lead_id)
    inbound = repo.list_inbound_messages(lead_id=lead_id, limit=25)
    return LeadDetailResponse(
        lead=LeadOut(**lead),
        drafts=drafts,
        approvals=approvals,
        activity=activity,
        conversation=ConversationOut(**conversation) if conversation else None,
        inbound_messages=[InboundMessageOut(**item) for item in inbound],
    )


@router.post("/{lead_id}/research", response_model=ResearchRunOut)
def run_lead_research(
    lead_id: str,
    owner: Annotated[OwnerPrincipal, Depends(require_owner)],
    repo: Annotated[RelayRepository, Depends(get_repository)],
    ai_client: Annotated[GroqClient, Depends(get_ai_client)],
    _csrf: Annotated[None, Depends(require_csrf)],
) -> ResearchRunOut:
    service = ResearchService(repo, ai_client)
    try:
        result = service.run(lead_id=lead_id, actor_id=owner.email)
    except SystemPausedError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except AIUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    except AIResponseError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc
    return ResearchRunOut(**result)


@router.get("/{lead_id}/research", response_model=ResearchRunListResponse)
def list_lead_research(
    lead_id: str,
    _: Annotated[OwnerPrincipal, Depends(require_owner)],
    repo: Annotated[RelayRepository, Depends(get_repository)],
) -> ResearchRunListResponse:
    repo.get_lead(lead_id)
    rows = repo.list_research_runs(lead_id=lead_id, limit=20)
    return ResearchRunListResponse(items=[ResearchRunOut(**row) for row in rows])


@router.patch("/{lead_id}", response_model=LeadOut)
def update_lead(
    lead_id: str,
    payload: LeadUpdate,
    owner: Annotated[OwnerPrincipal, Depends(require_owner)],
    repo: Annotated[RelayRepository, Depends(get_repository)],
    _csrf: Annotated[None, Depends(require_csrf)],
) -> LeadOut:
    updates = payload.model_dump(exclude_unset=True)
    updated = repo.update_lead(lead_id, updates, actor_id=owner.email)
    return LeadOut(**updated)
