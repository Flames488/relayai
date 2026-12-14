"""Read-only Gmail reply synchronization (polling). Never modifies Gmail."""
from __future__ import annotations

import base64
import html
import logging
import re
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from app.core.config import Settings
from app.integrations.google_oauth import (
    GmailApiError,
    GoogleOAuthClient,
    GoogleOAuthError,
    GoogleOAuthUnavailableError,
)
from app.integrations.repository import RelayRepository
from app.integrations.telegram_client import (
    TelegramClient,
    TelegramDeliveryError,
    TelegramUnavailableError,
)
from app.security.token_crypto import TokenCryptoError, decrypt_token
from app.services.conversation_intelligence import ConversationIntelligenceService
from app.services.inbound_replies import InboundEmailEvent, InboundReplyService

logger = logging.getLogger(__name__)

_SKIP_LABELS = {"SENT", "DRAFT", "TRASH", "SPAM"}
_REPLY_PREFIX = re.compile(r"^\s*((re|fw|fwd)\s*:\s*)+", re.IGNORECASE)
_MSG_ID = re.compile(r"<([^<>]+)>")


def _header_map(payload: dict[str, Any]) -> dict[str, str]:
    headers: dict[str, str] = {}
    for item in payload.get("headers") or []:
        if isinstance(item, dict):
            name = str(item.get("name") or "").strip().lower()
            if name:
                headers[name] = str(item.get("value") or "")
    return headers


def _first_email(value: str) -> str:
    match = re.search(r"<([^>]+)>", value)
    return (match.group(1) if match else value).strip().lower()


def _decode_part(data: str) -> str:
    padded = data + "=" * (-len(data) % 4)
    try:
        return base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8", errors="replace")
    except (ValueError, TypeError):
        return ""


def _html_to_text(raw_html: str) -> str:
    without_tags = re.sub(r"<[^>]+>", " ", raw_html)
    return re.sub(r"\s+", " ", html.unescape(without_tags)).strip()


def _collect_bodies(part: dict[str, Any], plain: list[str], html_parts: list[str]) -> None:
    mime = str(part.get("mimeType") or "").lower()
    body = part.get("body") if isinstance(part.get("body"), dict) else {}
    data = body.get("data") if isinstance(body, dict) else None
    if isinstance(data, str) and data:
        decoded = _decode_part(data)
        if mime == "text/plain":
            plain.append(decoded)
        elif mime == "text/html":
            html_parts.append(decoded)
    for child in part.get("parts") or []:
        if isinstance(child, dict):
            _collect_bodies(child, plain, html_parts)


def _extract_body(message: dict[str, Any]) -> str:
    payload = message.get("payload") if isinstance(message.get("payload"), dict) else {}
    plain: list[str] = []
    html_parts: list[str] = []
    _collect_bodies(payload, plain, html_parts)
    text = "\n".join(item.strip() for item in plain if item.strip()).strip()
    if text:
        return text
    for raw in html_parts:
        cleaned = _html_to_text(raw)
        if cleaned:
            return cleaned
    return ""


def _normalize_subject(subject: str) -> str:
    return re.sub(r"\s+", " ", _REPLY_PREFIX.sub("", subject or "")).strip().lower()


def _reference_ids(headers: dict[str, str]) -> list[str]:
    raw = f"{headers.get('in-reply-to', '')} {headers.get('references', '')}"
    ids = [item.strip() for item in _MSG_ID.findall(raw) if item.strip()]
    if not ids:
        ids = [token.strip() for token in raw.split() if token.strip()]
    seen: list[str] = []
    for item in ids:
        normalized = item.strip("<>")
        if normalized and normalized not in seen:
            seen.append(normalized)
    return seen


class GmailSyncService:
    def __init__(
        self,
        *,
        repo: RelayRepository,
        oauth: GoogleOAuthClient,
        settings: Settings,
        telegram: TelegramClient | None = None,
        ai_client: Any = None,
    ) -> None:
        self._repo = repo
        self._oauth = oauth
        self._settings = settings
        self._telegram = telegram
        self._ai = ai_client

    def run(self, *, actor_id: str = "scheduler:gmail-sync") -> dict[str, Any]:
        summary: dict[str, Any] = {
            "status": "ok",
            "mode": None,
            "processed": 0,
            "created": 0,
            "duplicates": 0,
            "matched": 0,
            "unmatched": 0,
            "skipped": 0,
            "errors": [],
        }
        connection = self._repo.get_gmail_connection()
        if not connection or connection.get("status") != "connected":
            summary["status"] = "not_connected"
            return summary

        owner = f"gmail-sync:{uuid.uuid4()}"
        now = datetime.now(UTC)
        lease_until = now + timedelta(seconds=self._settings.gmail_sync_lease_seconds)
        if not self._repo.acquire_gmail_sync_lease(
            owner=owner,
            now_iso=now.isoformat(),
            lease_expires_at=lease_until.isoformat(),
        ):
            summary["status"] = "locked"
            return summary

        try:
            self._run_locked(
                connection=connection, owner=owner, summary=summary, actor_id=actor_id
            )
        finally:
            self._repo.release_gmail_sync_lease(owner=owner)
        summary["finished_at"] = datetime.now(UTC).isoformat()
        try:
            self._repo.write_audit_log(
                actor_type="owner",
                actor_id=actor_id,
                action="gmail.sync.completed",
                entity_type="gmail_connection",
                entity_id="owner",
                metadata={
                    "status": summary["status"],
                    "mode": summary["mode"],
                    "processed": summary["processed"],
                    "created": summary["created"],
                    "duplicates": summary["duplicates"],
                    "matched": summary["matched"],
                    "unmatched": summary["unmatched"],
                    "errors": len(summary["errors"]),
                },
            )
        except Exception as exc:
            logger.warning("Could not record gmail sync audit: %s", type(exc).__name__)
        logger.info(
            "gmail.sync.completed",
            extra={
                "event": "gmail.sync",
                "status": summary["status"],
                "messages_created": summary["created"],
                "duplicates": summary["duplicates"],
                "errors": len(summary["errors"]),
            },
        )
        return summary

    def _run_locked(
        self,
        *,
        connection: dict[str, Any],
        owner: str,
        summary: dict[str, Any],
        actor_id: str,
    ) -> None:
        try:
            refresh_token = decrypt_token(
                str(connection.get("refresh_token_encrypted") or ""),
                self._settings.gmail_token_encryption_key,
            )
        except TokenCryptoError as exc:
            self._error(summary, "decrypt", str(exc))
            return

        try:
            tokens = self._oauth.refresh_access_token(refresh_token=refresh_token)
        except GoogleOAuthUnavailableError as exc:
            self._error(summary, "auth_config", str(exc))
            return
        except GoogleOAuthError as exc:
            if "invalid_grant" in str(exc):
                self._repo.set_gmail_connection_status(
                    status_value="needs_reauth", actor_id=actor_id
                )
                summary["status"] = "needs_reauth"
                self._notify("Gmail connection expired. Reconnect Gmail in Relay Settings.")
            else:
                self._error(summary, "auth", str(exc))
            return

        access_token = str(tokens.get("access_token") or "")
        if not access_token:
            self._error(summary, "auth", "No access token returned.")
            return

        try:
            history_at_start = self._oauth.get_history_id(access_token=access_token)
        except GmailApiError as exc:
            self._error(summary, "history_id", str(exc))
            return

        cursor = str(connection.get("history_id") or "").strip() or None
        try:
            message_ids, mode = self._collect_message_ids(
                access_token=access_token, cursor=cursor
            )
        except GmailApiError as exc:
            self._error(summary, "list", str(exc))
            return
        summary["mode"] = mode
        account_email = str(connection.get("account_email") or "").strip().lower()

        failed = False
        for message_id in message_ids:
            try:
                outcome = self._process_message(
                    access_token=access_token,
                    message_id=message_id,
                    account_email=account_email,
                    actor_id=actor_id,
                )
            except Exception as exc:
                failed = True
                self._error(summary, "message", f"{message_id}: {type(exc).__name__}")
                continue
            summary["processed"] += 1
            if outcome == "duplicate":
                summary["duplicates"] += 1
            elif outcome == "matched":
                summary["created"] += 1
                summary["matched"] += 1
            elif outcome == "unmatched":
                summary["created"] += 1
                summary["unmatched"] += 1
            else:
                summary["skipped"] += 1

        if summary["errors"]:
            summary["status"] = "partial" if not failed else "failed"
            self._notify(
                f"Gmail sync finished with {len(summary['errors'])} issue(s). "
                "Check Relay backend logs."
            )
        if failed:
            return
        if not self._repo.update_gmail_sync_state(
            history_id=history_at_start,
            last_synced_at=datetime.now(UTC).isoformat(),
            owner=owner,
        ):
            self._error(summary, "state", "Sync lease was lost before saving progress.")
            summary["status"] = "failed"

    def _collect_message_ids(
        self, *, access_token: str, cursor: str | None
    ) -> tuple[list[str], str]:
        limit = self._settings.gmail_sync_max_messages
        seen: set[str] = set()
        ids: list[str] = []
        if cursor:
            try:
                page: str | None = None
                for _ in range(5):
                    data = self._oauth.list_history(
                        access_token=access_token,
                        start_history_id=cursor,
                        page_token=page,
                    )
                    for record in data.get("history") or []:
                        if not isinstance(record, dict):
                            continue
                        for added in record.get("messagesAdded") or []:
                            message = added.get("message") if isinstance(added, dict) else None
                            mid = str(message.get("id") or "") if isinstance(message, dict) else ""
                            if mid and mid not in seen and len(ids) < limit:
                                seen.add(mid)
                                ids.append(mid)
                    page = data.get("nextPageToken")
                    if not page or len(ids) >= limit:
                        break
                return ids, "history"
            except GmailApiError as exc:
                if exc.status_code != 404:
                    raise
        ids = []
        seen = set()
        page = None
        query = f"newer_than:{self._settings.gmail_sync_initial_days}d in:anywhere"
        for _ in range(5):
            data = self._oauth.list_messages(
                access_token=access_token,
                query=query,
                max_results=max(1, min(50, limit - len(ids))),
                page_token=page,
            )
            for message in data.get("messages") or []:
                mid = str(message.get("id") or "") if isinstance(message, dict) else ""
                if mid and mid not in seen and len(ids) < limit:
                    seen.add(mid)
                    ids.append(mid)
            page = data.get("nextPageToken")
            if not page or len(ids) >= limit:
                break
        return ids, "full"

    def _process_message(
        self,
        *,
        access_token: str,
        message_id: str,
        account_email: str,
        actor_id: str,
    ) -> str:
        message = self._oauth.get_message(access_token=access_token, message_id=message_id)
        labels = {str(item) for item in (message.get("labelIds") or [])}
        if labels & _SKIP_LABELS:
            return "skipped"
        headers = _header_map(message.get("payload") if isinstance(message.get("payload"), dict) else {})
        sender = _first_email(headers.get("from", ""))
        if not sender or (account_email and sender == account_email):
            return "skipped"
        body = _extract_body(message)
        if not body:
            return "skipped"
        subject = headers.get("subject", "")
        received_at = self._received_at(message)
        thread_id = str(message.get("threadId") or "")
        references = _reference_ids(headers)

        lead_id = self._resolve_lead(
            thread_id=thread_id,
            references=references,
            sender=sender,
            subject=subject,
        )

        event = InboundEmailEvent(
            provider_event_id=f"gmail:{message_id}",
            sender=sender,
            match_email=sender,
            recipient=_first_email(headers.get("to", "")),
            subject=subject,
            body=body,
            event_type="email.received",
            received_at=received_at,
            raw_payload={
                "source": "gmail",
                "message_id": message_id,
                "thread_id": thread_id,
                "labels": sorted(labels),
                "headers": {
                    "message-id": headers.get("message-id", ""),
                    "in-reply-to": headers.get("in-reply-to", ""),
                    "references": headers.get("references", ""),
                },
            },
            lead_id=lead_id,
            strict_match=True,
        )
        service = InboundReplyService(
            repo=self._repo, telegram=self._telegram, settings=self._settings
        )
        result = service.process(event, actor_id=actor_id)
        if result.get("duplicate"):
            return "duplicate"
        matched_lead_id = result.get("lead_id")
        if not matched_lead_id:
            return "unmatched"
        if thread_id:
            conversation = self._repo.get_or_create_conversation(lead_id=matched_lead_id)
            self._repo.save_gmail_thread_link(
                thread_id=thread_id,
                lead_id=matched_lead_id,
                conversation_id=conversation["id"],
            )
        if self._ai is not None and self._settings.groq_api_key.strip():
            try:
                ConversationIntelligenceService(self._repo, self._ai).analyze(
                    lead_id=matched_lead_id, actor_id=actor_id
                )
            except Exception as exc:
                logger.warning("Gmail reply AI analysis skipped: %s", type(exc).__name__)
        return "matched"

    def _resolve_lead(
        self,
        *,
        thread_id: str,
        references: list[str],
        sender: str,
        subject: str,
    ) -> str | None:
        if thread_id:
            link = self._repo.get_gmail_thread_link(thread_id)
            if link and link.get("lead_id"):
                return str(link["lead_id"])
        for ref in references:
            lead_id = self._repo.find_lead_id_by_rfc_message_id(ref)
            if lead_id:
                return lead_id
        # Conservative sender fallback: only when the lead has Relay outreach sent
        # and the message clearly replies to it (reply/forward subject or In-Reply-To).
        lead = self._repo.find_lead_by_email(sender)
        if not lead:
            return None
        if not self._repo.has_sent_outbound(lead["id"]):
            return None
        outbound = self._repo.list_outbound_messages_for_lead(lead["id"], limit=20)
        normalized = _normalize_subject(subject)
        subject_matches = any(
            normalized and normalized == _normalize_subject(str(item.get("subject") or ""))
            for item in outbound
        )
        if subject_matches or references:
            return str(lead["id"])
        return None

    @staticmethod
    def _received_at(message: dict[str, Any]) -> str:
        raw = message.get("internalDate")
        try:
            return datetime.fromtimestamp(int(str(raw)) / 1000, tz=UTC).isoformat()
        except (ValueError, TypeError, OverflowError):
            return datetime.now(UTC).isoformat()

    def _notify(self, text: str) -> None:
        if (
            self._telegram is None
            or not self._telegram.configured
            or not self._settings.telegram_allowed_user_id_set
        ):
            return
        for chat_id in sorted(self._settings.telegram_allowed_user_id_set):
            try:
                self._telegram.send_message(chat_id=chat_id, text=text)
            except (TelegramUnavailableError, TelegramDeliveryError):
                continue

    @staticmethod
    def _error(summary: dict[str, Any], stage: str, message: str) -> None:
        summary["errors"].append({"stage": stage, "message": message[:300]})
