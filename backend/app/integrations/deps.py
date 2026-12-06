from __future__ import annotations

from fastapi import Request

from app.core.config import Settings
from app.integrations.repository import RelayRepository, build_repository


def init_repository(settings: Settings) -> RelayRepository:
    return build_repository(settings)


def get_repository(request: Request) -> RelayRepository:
    repo = getattr(request.app.state, "repository", None)
    if repo is None:
        settings: Settings = request.app.state.settings
        repo = build_repository(settings)
        request.app.state.repository = repo
    return repo
