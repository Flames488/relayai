from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from app.core.config import Settings
from app.integrations.repository import RelayRepository
from app.integrations.telegram_client import (
    TelegramClient,
    TelegramDeliveryError,
    TelegramUnavailableError,
)

logger = logging.getLogger(__name__)

_CONVERSATION_STATUS = {
    "interested": "interested",
    "asking_for_details": "interested",
    "asking_about_price": "interested",
    "requesting_meeting": "interested",
    "not_interested": "not_interested",
    "opt_out": "opted_out",
    "bounce": "bounced",
    "out_of_office": "replied",
    "unclear": "replied",
}

_SUPPRESSION_REASON = {
    "opt_out": "opt_out",
    "not_interested": "declined",
    "bounce": "bounce",
}


@dataclass(frozen=True)
class InboundEmailEvent:
    provider_event_id: str
    sender: str
    match_email: str
    recipient: str
    subject: str
    body: str
    event_type: str
    received_at: str
    raw_payload: dict[str, Any]
    lead_id: str | None = None
    strict_match: bool = False


def classify_intent(*, event_type: str, subject: str, body: str) -> tuple[str, float]:
    if event_type in {"email.bounced", "email.complained"}:
        return "bounce", 0.99
    text = f"{subject}\n{body}".lower()
    rules: list[tuple[str, tuple[str, ...]]] = [
        (
            "opt_out",
            (
                "unsubscribe",
                "opt out",
                "opt-out",
                "remove me",
                "stop emailing",
                "do not contact",
                "don't contact",
                "no more emails",
            ),
        ),
        (
            "not_interested",
            ("not interested", "no thanks", "no thank you", "not for us", "decline", "pass"),
        ),
        (
            "out_of_office",
            ("out of office", "auto-reply", "automatic reply", "on leave", "vacation"),
        ),
        ("requesting_meeting", ("meeting", "schedule a call", "book a call", "calendar", "zoom")),
        ("asking_about_price", ("price", "pricing", "cost", "quote", "how much", "fee")),
        ("asking_for_details", ("details", "more info", "information", "example", "portfolio")),
        ("interested", ("interested", "sounds good", "yes please", "tell me more", "keen")),
    ]
    for intent, keywords in rules:
        if any(keyword in text for keyword in keywords):
            return intent, 0.9
    return "unclear", 0.4


class InboundReplyService:
    def __init__(
        self,
        *,
        repo: RelayRepository,
        telegram: TelegramClient | None,
        settings: Settings,
    ) -> None:
        self._repo = repo
        self._telegram = telegram
        self._settings = settings

    def process(
        self, event: InboundEmailEvent, *, actor_id: str = "resend_webhook"
    ) -> dict[str, Any]:
        intent, confidence = classify_intent(
            event_type=event.event_type,
            subject=event.subject,
            body=event.body,
        )
        if event.lead_id:
            try:
                lead = self._repo.get_lead(event.lead_id)
            except Exception:
                lead = None
        elif event.strict_match:
            lead = None
        else:
            lead = self._repo.find_lead_by_email(event.match_email or event.sender)
        conversation = (
            self._repo.get_or_create_conversation(lead_id=lead["id"]) if lead else None
        )

        recorded = self._repo.record_inbound_message(
            {
                "lead_id": lead["id"] if lead else None,
                "conversation_id": conversation["id"] if conversation else None,
                "channel": "email",
                "sender": event.sender,
                "recipient": event.recipient,
                "subject": event.subject,
                "body": event.body,
                "provider_event_id": event.provider_event_id,
                "intent": intent,
                "classification_confidence": confidence,
                "raw_payload": event.raw_payload,
                "received_at": event.received_at,
            },
            actor_id=actor_id,
        )
        if not recorded["created"]:
            return {"duplicate": True, "intent": recorded["message"].get("intent")}

        suppressed = False
        followups_cancelled = 0
        suppression_identifier = event.match_email or event.sender
        if lead:
            # Any genuine reply cancels pending follow-ups, even an unclear one.
            followups_cancelled = self._repo.cancel_followups_for_lead(
                lead_id=lead["id"], reason=f"inbound:{intent}"
            )
            if intent in _SUPPRESSION_REASON:
                suppressed = self._repo.add_suppression(
                    channel="email",
                    identifier=suppression_identifier,
                    reason=_SUPPRESSION_REASON[intent],
                    lead_id=lead["id"],
                    source_event_id=event.provider_event_id,
                    actor_id=actor_id,
                )
            stage = "suppressed" if suppressed else "replied"
            self._repo.update_lead(lead["id"], {"stage": stage}, actor_id=actor_id)
            if conversation:
                self._repo.update_conversation(
                    conversation_id=conversation["id"],
                    status=_CONVERSATION_STATUS.get(intent, "replied"),
                    last_intent=intent,
                    last_message_at=event.received_at,
                    actor_id=actor_id,
                )
        elif intent == "opt_out":
            suppressed = self._repo.add_suppression(
                channel="email",
                identifier=suppression_identifier,
                reason="opt_out",
                lead_id=None,
                source_event_id=event.provider_event_id,
                actor_id=actor_id,
            )

        self._notify_owner(event=event, intent=intent, lead=lead)
        return {
            "duplicate": False,
            "matched": lead is not None,
            "lead_id": lead["id"] if lead else None,
            "intent": intent,
            "confidence": confidence,
            "suppressed": suppressed,
            "followups_cancelled": followups_cancelled,
            "conversation_status": _CONVERSATION_STATUS.get(intent, "replied"),
        }

    def _notify_owner(
        self,
        *,
        event: InboundEmailEvent,
        intent: str,
        lead: dict[str, Any] | None,
    ) -> None:
        if (
            self._telegram is None
            or not self._telegram.configured
            or not self._settings.telegram_allowed_user_id_set
        ):
            return
        business = lead.get("business_name") if lead else "Unmatched sender"
        text = (
            "PROSPECT REPLY\n\n"
            f"Business: {business}\n"
            f"From: {event.sender}\n"
            f"Intent: {intent}\n"
            f"Subject: {event.subject}\n\n"
            f"{event.body[:1200]}"
        )
        try:
            for chat_id in self._settings.telegram_allowed_user_id_set:
                self._telegram.send_message(chat_id=chat_id, text=text)
        except (TelegramUnavailableError, TelegramDeliveryError) as exc:
            logger.warning("Telegram reply notification failed: %s", exc)


def utc_now_iso() -> str:
    return datetime.now(UTC).isoformat()
