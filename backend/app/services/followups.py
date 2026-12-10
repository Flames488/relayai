from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from app.core.config import Settings
from app.integrations.repository import RelayRepository
from app.services.system_control import ensure_not_paused


class FollowupError(Exception):
    """Raised when follow-up scheduling is unsafe or disabled."""


class FollowupService:
    def __init__(self, repo: RelayRepository, settings: Settings) -> None:
        self._repo = repo
        self._settings = settings

    def status(self, *, lead_id: str) -> dict[str, Any]:
        self._repo.get_lead(lead_id)
        return {
            "enabled": self._settings.followups_enabled
            and self._settings.followup_gate_verified,
            "gate_verified": self._settings.followup_gate_verified,
            "max_followups": self._settings.max_followups_per_lead,
            "interval_days": self._settings.followup_interval_days,
            "items": self._repo.list_followup_schedules(lead_id=lead_id),
        }

    def schedule(self, *, lead_id: str, actor_id: str) -> dict[str, Any]:
        ensure_not_paused(self._repo)
        if not (
            self._settings.followups_enabled and self._settings.followup_gate_verified
        ):
            raise FollowupError(
                "Follow-up scheduling is disabled. It requires both FOLLOWUPS_ENABLED=true "
                "and FOLLOWUP_GATE_VERIFIED=true after live reply/opt-out/bounce verification."
            )

        lead = self._repo.get_lead(lead_id)
        if lead.get("stage") == "suppressed":
            raise FollowupError("This lead is suppressed and cannot receive follow-ups.")
        if not self._repo.has_sent_outbound(lead_id):
            raise FollowupError(
                "An approved initial email must be sent before scheduling a follow-up."
            )
        if self._repo.list_inbound_messages(lead_id=lead_id, limit=1):
            raise FollowupError("This lead has already replied; follow-ups are cancelled.")
        active = self._repo.count_active_followups(lead_id)
        if active >= self._settings.max_followups_per_lead:
            raise FollowupError(
                f"The maximum of {self._settings.max_followups_per_lead} follow-ups is reached."
            )

        step = active + 1
        conversation = self._repo.get_conversation(lead_id)
        due_at = (
            datetime.now(UTC) + timedelta(days=self._settings.followup_interval_days)
        ).isoformat()
        return self._repo.create_followup_schedule(
            {
                "lead_id": lead_id,
                "conversation_id": conversation["id"] if conversation else None,
                "step_number": step,
                "due_at": due_at,
                "idempotency_key": f"followup:{lead_id}:{step}",
            },
            actor_id=actor_id,
        )

    def cancel(
        self, *, schedule_id: str, reason: str, actor_id: str
    ) -> dict[str, Any]:
        return self._repo.cancel_followup_schedule(
            schedule_id, reason=reason or "manual", actor_id=actor_id
        )
