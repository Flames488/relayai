from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.core.config import Settings, get_settings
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
    render_notes: str


@router.get("/readiness", response_model=ReadinessResponse)
def system_readiness(
    owner: Annotated[OwnerPrincipal, Depends(require_owner)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> ReadinessResponse:
    """Owner-only system readiness summary (never exposes secrets or DB contents)."""
    return ReadinessResponse(
        status="ok",
        phase="phase_2_database_and_core_api",
        environment=settings.environment,
        storage_backend=settings.storage_backend,
        owner_email=owner.email,
        timestamp=datetime.now(UTC).isoformat(),
        integrations=settings.integration_readiness,
        render_notes="Free web services sleep after 15m idle; durable state belongs in Supabase.",
    )
