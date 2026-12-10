from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.integrations.deps import get_repository
from app.integrations.repository import RelayRepository
from app.schemas.domain import AgentStatusResponse, AgentTaskOut, AgentTaskSummaryOut
from app.security.dependencies import OwnerPrincipal, require_owner

router = APIRouter(prefix="/agents", tags=["agents"])


@router.get("/status", response_model=AgentStatusResponse)
def agent_status(
    _: Annotated[OwnerPrincipal, Depends(require_owner)],
    repo: Annotated[RelayRepository, Depends(get_repository)],
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> AgentStatusResponse:
    tasks = repo.list_agent_tasks(limit=limit)
    return AgentStatusResponse(
        summary=AgentTaskSummaryOut(**repo.agent_task_summary()),
        tasks=[AgentTaskOut(**task) for task in tasks],
        worker_enabled=False,
        note=(
            "No background worker is enabled on this deployment. Durable tasks appear here "
            "when queued; overdue work recovers on the next backend wake-up."
        ),
    )
