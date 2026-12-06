from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.integrations.deps import get_repository
from app.integrations.repository import RelayRepository
from app.schemas.domain import AuditLogListResponse, AuditLogOut
from app.security.dependencies import OwnerPrincipal, require_owner

router = APIRouter(prefix="/activity", tags=["activity"])


@router.get("", response_model=AuditLogListResponse)
def list_activity(
    _: Annotated[OwnerPrincipal, Depends(require_owner)],
    repo: Annotated[RelayRepository, Depends(get_repository)],
    entity_type: str | None = Query(default=None, max_length=64),
    entity_id: str | None = Query(default=None, max_length=64),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> AuditLogListResponse:
    rows = repo.list_audit_logs(
        entity_type=entity_type,
        entity_id=entity_id,
        limit=limit,
        offset=offset,
    )
    return AuditLogListResponse(items=[AuditLogOut(**row) for row in rows])
