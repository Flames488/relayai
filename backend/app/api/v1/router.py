from __future__ import annotations

from fastapi import APIRouter

from app.api.v1 import (
    activity,
    agents,
    approvals,
    auth,
    automation,
    conversations,
    discovery,
    drafts,
    followups,
    health,
    integrations_gmail,
    leads,
    settings,
    system,
    telegram,
    webhooks_resend,
)

api_v1_router = APIRouter()
api_v1_router.include_router(health.router)
api_v1_router.include_router(auth.router)
api_v1_router.include_router(discovery.router)
api_v1_router.include_router(automation.router)
api_v1_router.include_router(telegram.router)
api_v1_router.include_router(webhooks_resend.router)
api_v1_router.include_router(integrations_gmail.router)
api_v1_router.include_router(conversations.router)
api_v1_router.include_router(agents.router)
api_v1_router.include_router(followups.router)
api_v1_router.include_router(system.router)
api_v1_router.include_router(leads.router)
api_v1_router.include_router(drafts.router)
api_v1_router.include_router(approvals.router)
api_v1_router.include_router(activity.router)
api_v1_router.include_router(settings.router)
