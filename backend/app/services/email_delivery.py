from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from app.integrations.repository import RelayRepository
from app.integrations.resend_client import (
    EmailDeliveryError,
    EmailUnavailableError,
    ResendClient,
)
from app.services.system_control import ensure_not_paused


class SendBlockedError(Exception):
    """Raised when policy prevents a send."""


def _parse_iso(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


class EmailDeliveryService:
    def __init__(self, repo: RelayRepository, sender: ResendClient) -> None:
        self._repo = repo
        self._sender = sender

    def send(self, *, approval_id: str, actor_id: str) -> dict[str, Any]:
        ensure_not_paused(self._repo)
        approval = self._repo.get_approval(approval_id)
        if approval["status"] != "approved":
            raise SendBlockedError(
                "Only an approved record can be sent. Approve the exact message version first."
            )
        if _parse_iso(approval["expires_at"]) <= datetime.now(UTC):
            raise SendBlockedError("This approval has expired. Request a fresh approval.")

        draft = self._repo.get_draft(approval["draft_id"])
        if int(draft["version"]) != int(approval["approved_message_version"]):
            raise SendBlockedError("The draft changed after approval. Request a fresh approval.")
        if draft["recipient"] != approval["recipient"] or draft["channel"] != approval["channel"]:
            raise SendBlockedError("Recipient or channel changed after approval.")
        if self._repo.is_suppressed(
            channel=approval["channel"], identifier=approval["recipient"]
        ):
            raise SendBlockedError("This recipient is suppressed and cannot be contacted.")

        idempotency_key = (
            f"send:{approval['draft_id']}:v{approval['approved_message_version']}"
        )
        existing = self._repo.get_outbound_by_idempotency_key(idempotency_key)
        if existing and existing["delivery_status"] != "failed":
            # A queued/sent/delivered record means this exact version was already
            # attempted; never send it again.
            return existing

        self._enforce_daily_cap()

        if existing:
            # Reuse the failed row and the same Resend idempotency key for a safe retry.
            outbound = existing
        else:
            outbound = self._repo.create_outbound_message(
                {
                    "lead_id": approval["lead_id"],
                    "draft_id": approval["draft_id"],
                    "approval_id": approval["id"],
                    "channel": approval["channel"],
                    "recipient": approval["recipient"],
                    "subject": approval["exact_subject_snapshot"],
                    "body": approval["exact_body_snapshot"],
                    "message_version": approval["approved_message_version"],
                    "idempotency_key": idempotency_key,
                    "provider": "resend",
                    "delivery_status": "queued",
                },
                actor_id=actor_id,
            )

        try:
            result = self._sender.send_email(
                to=approval["recipient"],
                subject=approval["exact_subject_snapshot"] or "Relay outreach",
                body=approval["exact_body_snapshot"],
                idempotency_key=idempotency_key,
            )
        except (EmailUnavailableError, EmailDeliveryError) as exc:
            self._repo.update_outbound_message(
                outbound["id"],
                delivery_status="failed",
                provider_message_id=None,
                error_detail=str(exc)[:500],
                sent_at=None,
                actor_id=actor_id,
            )
            raise

        sent_at = datetime.now(UTC).isoformat()
        rfc_message_id = result.get("rfc_message_id") if isinstance(result, dict) else None
        if isinstance(rfc_message_id, str) and rfc_message_id.strip():
            try:
                self._repo.set_outbound_rfc_message_id(
                    outbound["id"], rfc_message_id.strip()
                )
            except Exception:
                pass
        updated = self._repo.update_outbound_message(
            outbound["id"],
            delivery_status="sent",
            provider_message_id=result["provider_message_id"],
            error_detail=None,
            sent_at=sent_at,
            actor_id=actor_id,
        )
        self._repo.consume_approval(approval["id"], actor_id=actor_id)
        self._repo.mark_draft_sent(draft["id"], actor_id=actor_id)
        self._repo.update_lead(
            approval["lead_id"],
            {"stage": "contacted"},
            actor_id=actor_id,
        )
        return updated

    def _enforce_daily_cap(self) -> None:
        settings = {item["key"]: item["value"] for item in self._repo.list_settings()}
        caps = settings.get("daily_caps", {})
        cap = int(caps.get("max_outbound_emails_per_day", 5))
        start_of_day = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
        sent_today = self._repo.count_outbound_sent_since(start_of_day.isoformat())
        if sent_today >= cap:
            raise SendBlockedError(
                f"Daily outbound cap reached ({cap}). No email was sent."
            )
