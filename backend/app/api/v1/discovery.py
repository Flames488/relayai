from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status

from app.integrations.deps import get_discovery_source, get_repository
from app.integrations.overpass import (
    CATEGORIES,
    CITY_BOUNDS,
    SOURCE_LABEL,
    SOURCE_NAME,
    SOURCE_URL,
    OverpassDiscoverySource,
    OverpassError,
)
from app.integrations.repository import RelayRepository
from app.schemas.discovery import (
    DiscoveryOptionOut,
    DiscoveryOptionsResponse,
    DiscoverySearchRequest,
    DiscoverySearchResponse,
)
from app.security.csrf import require_csrf
from app.security.dependencies import OwnerPrincipal, require_owner
from app.services.discovery import DiscoveryService
from app.services.system_control import SystemPausedError

router = APIRouter(prefix="/discovery", tags=["discovery"])

_TERMS_URL = "https://operations.osmfoundation.org/policies/api/"


@router.get("/options", response_model=DiscoveryOptionsResponse)
def discovery_options(
    _: Annotated[OwnerPrincipal, Depends(require_owner)],
) -> DiscoveryOptionsResponse:
    return DiscoveryOptionsResponse(
        source=SOURCE_NAME,
        source_label=SOURCE_LABEL,
        source_url=SOURCE_URL,
        terms_url=_TERMS_URL,
        cities=list(CITY_BOUNDS.keys()),
        categories=[
            DiscoveryOptionOut(value=key, label=str(value["label"]))
            for key, value in CATEGORIES.items()
        ],
        max_results=25,
    )


@router.post("/search", response_model=DiscoverySearchResponse)
def search_public_listings(
    payload: DiscoverySearchRequest,
    owner: Annotated[OwnerPrincipal, Depends(require_owner)],
    repo: Annotated[RelayRepository, Depends(get_repository)],
    source: Annotated[OverpassDiscoverySource, Depends(get_discovery_source)],
    _csrf: Annotated[None, Depends(require_csrf)],
) -> DiscoverySearchResponse:
    service = DiscoveryService(repo, source)
    try:
        result = service.search(
            city=payload.city,
            category=payload.category,
            limit=payload.limit,
            actor_id=owner.email,
        )
    except SystemPausedError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except OverpassError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc
    return DiscoverySearchResponse(**result)
