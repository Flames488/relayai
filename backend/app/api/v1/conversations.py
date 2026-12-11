from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.integrations.deps import get_ai_client, get_repository
from app.integrations.groq_client import AIResponseError, AIUnavailableError, GroqClient
from app.integrations.repository import RelayRepository
from app.schemas.analysis import ConversationAnalysisOutput
from app.schemas.domain import (
    ConversationListResponse,
    ConversationSummaryOut,
    InboundMessageListResponse,
    InboundMessageOut,
)
from app.security.csrf import require_csrf
from app.security.dependencies import OwnerPrincipal, require_owner
from app.services.conversation_intelligence import (
    ConversationAnalysisError,
    ConversationIntelligenceService,
)

router = APIRouter(prefix="/conversations", tags=["conversations"])


@router.get("", response_model=ConversationListResponse)
def list_conversations(
    _: Annotated[OwnerPrincipal, Depends(require_owner)],
    repo: Annotated[RelayRepository, Depends(get_repository)],
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> ConversationListResponse:
    rows = repo.list_conversations(limit=limit)
    return ConversationListResponse(
        items=[ConversationSummaryOut(**row) for row in rows]
    )


@router.post("/{lead_id}/analyze", response_model=ConversationAnalysisOutput)
def analyze_conversation(
    lead_id: str,
    owner: Annotated[OwnerPrincipal, Depends(require_owner)],
    repo: Annotated[RelayRepository, Depends(get_repository)],
    ai_client: Annotated[GroqClient, Depends(get_ai_client)],
    _csrf: Annotated[None, Depends(require_csrf)],
) -> ConversationAnalysisOutput:
    service = ConversationIntelligenceService(repo, ai_client)
    try:
        result = service.analyze(lead_id=lead_id, actor_id=owner.email)
    except ConversationAnalysisError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except AIUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)
        ) from exc
    except AIResponseError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
    return ConversationAnalysisOutput(**result)


@router.get("/{lead_id}/messages", response_model=InboundMessageListResponse)
def list_conversation_messages(
    lead_id: str,
    _: Annotated[OwnerPrincipal, Depends(require_owner)],
    repo: Annotated[RelayRepository, Depends(get_repository)],
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
) -> InboundMessageListResponse:
    repo.get_lead(lead_id)
    rows = repo.list_inbound_messages(lead_id=lead_id, limit=limit)
    return InboundMessageListResponse(
        items=[InboundMessageOut(**row) for row in rows]
    )
