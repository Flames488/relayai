from __future__ import annotations

from fastapi import APIRouter

from app.api.v1 import (
    activity,
    approvals,
    auth,
    discovery,
    drafts,
    health,
    leads,
    settings,
    system,
    telegram,
)

api_v1_router = APIRouter()
api_v1_router.include_router(health.router)
api_v1_router.include_router(auth.router)
api_v1_router.include_router(discovery.router)
api_v1_router.include_router(telegram.router)
api_v1_router.include_router(system.router)
api_v1_router.include_router(leads.router)
api_v1_router.include_router(drafts.router)
api_v1_router.include_router(approvals.router)
api_v1_router.include_router(activity.router)
api_v1_router.include_router(settings.router)
