from __future__ import annotations

import base64
import hashlib
import hmac
import html
import logging
import re
import time
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request, status

from app.core.config import Settings, get_settings
from app.integrations.deps import get_repository, get_resend_client, get_telegram_client
from app.integrations.repository import RelayRepository
from app.integrations.resend_client import (
    EmailDeliveryError,
    EmailUnavailableError,
    ResendClient,
)
from app.integrations.telegram_client import TelegramClient
from app.services.inbound_replies import InboundEmailEvent, InboundReplyService

router = APIRouter(prefix="/webhooks", tags=["webhooks"])
logger = logging.getLogger(__name__)

_SUPPORTED_EVENTS = {"email.received", "email.bounced", "email.complained"}


def verify_svix_signature(
    *,
    secret: str,
    message_id: str,
    timestamp: str,
    signature_header: str,
    body: bytes,
    now: float | None = None,
) -> bool:
    if not secret or not message_id or not timestamp or not signature_header:
        return False
    try:
        timestamp_value = int(timestamp)
    except ValueError:
        return False
    current = time.time() if now is None else now
    if abs(current - timestamp_value) > 300:
        return False

    key_text = secret[6:] if secret.startswith("whsec_") else secret
    try:
        key = base64.b64decode(key_text)
    except (ValueError, TypeError):
        return False
    signed_content = f"{message_id}.{timestamp}.".encode() + body
    expected = base64.b64encode(
        hmac.new(key, signed_content, hashlib.sha256).digest()
    ).decode("ascii")
    for item in signature_header.split():
        candidate = item[3:] if item.startswith("v1,") else ""
        if candidate and hmac.compare_digest(candidate, expected):
            return True
    return False


def _first_email(value: Any) -> str:
    if isinstance(value, list):
        value = value[0] if value else ""
    if not isinstance(value, str):
        return ""
    match = re.search(r"<([^>]+)>", value)
    return (match.group(1) if match else value).strip().lower()


def _html_to_text(raw_html: str) -> str:
    without_tags = re.sub(r"<[^>]+>", " ", raw_html)
    return re.sub(r"\s+", " ", html.unescape(without_tags)).strip()


def _plain_text(data: dict[str, Any]) -> str:
    text = data.get("text") or data.get("plain") or data.get("body") or ""
    if text:
        return str(text).strip()
    return _html_to_text(str(data.get("html") or ""))


def _retrieved_email_body(received: dict[str, Any]) -> str:
    """Prefer the Receiving API's plain text; fall back to stripped HTML."""
    text = received.get("text")
    if isinstance(text, str) and text.strip():
        return text.strip()
    raw_html = received.get("html")
    if isinstance(raw_html, str) and raw_html.strip():
        return _html_to_text(raw_html)
    return ""


def _normalize_event(
    payload: dict[str, Any],
    headers: dict[str, str],
    body: bytes,
    received_text: str | None = None,
) -> InboundEmailEvent | None:
    event_type = str(payload.get("type", ""))
    if event_type not in _SUPPORTED_EVENTS:
        return None
    data = payload.get("data") if isinstance(payload.get("data"), dict) else {}

    sender = _first_email(data.get("from"))
    recipient = _first_email(data.get("to"))
    match_email = recipient if event_type != "email.received" else sender
    provider_event_id = (
        headers.get("svix-id")
        or str(data.get("email_id") or data.get("message_id") or "")
        or hashlib.sha256(body).hexdigest()
    )
    if event_type == "email.bounced":
        subject = "Delivery failure"
        body_text = f"Delivery failed for {recipient or 'the recipient'}."
    elif event_type == "email.complained":
        subject = "Spam complaint"
        body_text = f"{recipient or 'The recipient'} marked the message as spam."
    else:
        subject = str(data.get("subject") or "")
        body_text = received_text if received_text is not None else _plain_text(data)

    received_at = str(
        data.get("created_at") or payload.get("created_at") or datetime.now(UTC).isoformat()
    )
    return InboundEmailEvent(
        provider_event_id=provider_event_id,
        sender=sender or "unknown@unknown",
        match_email=match_email,
        recipient=recipient,
        subject=subject,
        body=body_text,
        event_type=event_type,
        received_at=received_at,
        raw_payload=payload,
    )


@router.post("/resend")
async def resend_webhook(
    request: Request,
    settings: Annotated[Settings, Depends(get_settings)],
    repo: Annotated[RelayRepository, Depends(get_repository)],
    telegram: Annotated[TelegramClient, Depends(get_telegram_client)],
    resend: Annotated[ResendClient, Depends(get_resend_client)],
) -> dict[str, Any]:
    secret = settings.resend_webhook_secret.strip()
    if not secret:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="RESEND_WEBHOOK_SECRET is not configured.",
        )

    raw_body = await request.body()
    headers = {key.lower(): value for key, value in request.headers.items()}
    if not verify_svix_signature(
        secret=secret,
        message_id=headers.get("svix-id", ""),
        timestamp=headers.get("svix-timestamp", ""),
        signature_header=headers.get("svix-signature", ""),
        body=raw_body,
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid Resend webhook signature.",
        )

    try:
        payload = await request.json()
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid webhook payload.",
        ) from exc
    if not isinstance(payload, dict):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid webhook payload.",
        )

    received_text: str | None = None
    if str(payload.get("type", "")) == "email.received":
        data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
        email_id = str(data.get("email_id") or "").strip()
        if not email_id:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Resend email.received payload is missing email_id.",
            )
        try:
            received = resend.get_received_email(email_id)
        except EmailUnavailableError as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Resend receiving API is not configured (RESEND_API_KEY).",
            ) from exc
        except EmailDeliveryError as exc:
            logger.warning("Inbound email retrieval failed: %s", exc)
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Could not retrieve the inbound email from Resend. Retry later.",
            ) from exc
        received_text = _retrieved_email_body(received)
        if not str(data.get("subject") or "").strip():
            received_subject = received.get("subject")
            if isinstance(received_subject, str) and received_subject.strip():
                data["subject"] = received_subject.strip()
        if not received_text:
            # Without a retrievable body this is not a genuine reply: do not cancel
            # follow-ups, suppress a lead, or notify the owner.
            return {"ok": True, "ignored": True, "reason": "empty_body"}

    event = _normalize_event(payload, headers, raw_body, received_text=received_text)
    if event is None:
        return {"ok": True, "ignored": True}

    service = InboundReplyService(repo=repo, telegram=telegram, settings=settings)
    result = service.process(event, actor_id="resend_webhook")
    return {"ok": True, "result": result}
