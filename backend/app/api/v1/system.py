from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.core.config import Settings, get_settings
from app.integrations.deps import get_repository
from app.integrations.repository import RelayRepository
from app.schemas.domain import (
    DashboardMetrics,
    SourcePerformanceOut,
    SourcePerformanceResponse,
)
from app.security.dependencies import OwnerPrincipal, require_owner

router = APIRouter(prefix="/system", tags=["system"])


class ReadinessResponse(BaseModel):
    status: str
    phase: str
    environment: str
    storage_backend: str
    owner_email: str
    timestamp: str
    integrations: dict[str, bool]
    missing_config: list[str]
    paused: bool
    render_notes: str


@router.get("/source-performance", response_model=SourcePerformanceResponse)
def source_performance(
    _: Annotated[OwnerPrincipal, Depends(require_owner)],
    repo: Annotated[RelayRepository, Depends(get_repository)],
) -> SourcePerformanceResponse:
    """Real per-source lead/reply/outcome counts for measured iteration."""
    rows = repo.get_source_performance()
    return SourcePerformanceResponse(
        items=[SourcePerformanceOut(**row) for row in rows]
    )


@router.get("/metrics", response_model=DashboardMetrics)
def dashboard_metrics(
    _: Annotated[OwnerPrincipal, Depends(require_owner)],
    repo: Annotated[RelayRepository, Depends(get_repository)],
) -> DashboardMetrics:
    """Real persisted counts for the owner dashboard."""
    return DashboardMetrics(**repo.get_metrics())


@router.get("/readiness", response_model=ReadinessResponse)
def system_readiness(
    owner: Annotated[OwnerPrincipal, Depends(require_owner)],
    settings: Annotated[Settings, Depends(get_settings)],
    repo: Annotated[RelayRepository, Depends(get_repository)],
) -> ReadinessResponse:
    """Owner-only system readiness summary (never exposes secrets or DB contents)."""
    return ReadinessResponse(
        status="ok",
        phase="phase_10_measurement_and_pilot",
        environment=settings.environment,
        storage_backend=settings.storage_backend,
        owner_email=owner.email,
        timestamp=datetime.now(UTC).isoformat(),
        integrations=settings.integration_readiness,
        missing_config=settings.missing_config,
        paused=repo.is_system_paused(),
        render_notes="Free web services sleep after 15m idle; durable state belongs in Supabase.",
    )
