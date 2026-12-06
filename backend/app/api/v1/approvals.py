from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query, status

from app.integrations.deps import get_repository
from app.integrations.repository import RelayRepository
from app.schemas.domain import (
    ApprovalCreate,
    ApprovalDecisionRequest,
    ApprovalOut,
    ApprovalStatus,
)
from app.security.csrf import require_csrf
from app.security.dependencies import OwnerPrincipal, require_owner

router = APIRouter(prefix="/approvals", tags=["approvals"])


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
    _csrf: Annotated[None, Depends(require_csrf)],
) -> ApprovalOut:
    created = repo.create_approval(
        draft_id=payload.draft_id,
        expires_in_minutes=payload.expires_in_minutes,
        actor_id=owner.email,
    )
    return ApprovalOut(**created)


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
        approver_type="owner",
        approver_id=owner.email,
    )
    return ApprovalOut(**updated)
