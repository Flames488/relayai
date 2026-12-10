from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status

from app.integrations.deps import get_repository
from app.integrations.repository import RelayRepository
from app.schemas.domain import SettingOut, SettingUpdate
from app.security.csrf import require_csrf
from app.security.dependencies import OwnerPrincipal, require_owner

router = APIRouter(prefix="/settings", tags=["settings"])

_ALLOWED_SETTING_KEYS: dict[str, dict[str, object]] = {
    "outreach_rules": {
        "require_initial_approval": True,
        "require_followup_approval": True,
        "pause_on_opt_out": True,
    },
    "target_scope": {
        "target_location": "",
        "categories": [],
        "first_discovery_source": "",
    },
    "daily_caps": {
        "max_discovery_per_day": 10,
        "max_outbound_emails_per_day": 5,
    },
    "system_control": {
        "paused": False,
        "reason": "",
    },
}


@router.get("", response_model=list[SettingOut])
def list_settings(
    _: Annotated[OwnerPrincipal, Depends(require_owner)],
    repo: Annotated[RelayRepository, Depends(get_repository)],
) -> list[SettingOut]:
    persisted = {item["key"]: item for item in repo.list_settings()}
    results: list[SettingOut] = []
    for key, defaults in _ALLOWED_SETTING_KEYS.items():
        if key in persisted:
            results.append(SettingOut(**persisted[key]))
        else:
            results.append(
                SettingOut(key=key, value=defaults, updated_by="default", updated_at="")
            )
    return results


@router.put("/{key}", response_model=SettingOut)
def update_setting(
    key: str,
    payload: SettingUpdate,
    owner: Annotated[OwnerPrincipal, Depends(require_owner)],
    repo: Annotated[RelayRepository, Depends(get_repository)],
    _csrf: Annotated[None, Depends(require_csrf)],
) -> SettingOut:
    if key not in _ALLOWED_SETTING_KEYS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported setting key '{key}'.",
        )
    if key == "system_control":
        saved = repo.set_system_paused(
            paused=bool(payload.value.get("paused")),
            reason=str(payload.value.get("reason", "")),
            actor_id=owner.email,
        )
    else:
        saved = repo.upsert_setting(key=key, value=payload.value, updated_by=owner.email)
    return SettingOut(**saved)
