from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.integrations.deps import get_repository
from app.integrations.repository import RelayRepository
from app.schemas.domain import (
    ConversationListResponse,
    ConversationSummaryOut,
    InboundMessageListResponse,
    InboundMessageOut,
)
from app.security.dependencies import OwnerPrincipal, require_owner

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
