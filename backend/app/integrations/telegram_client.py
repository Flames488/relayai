"""Private Telegram Bot API adapter for approvals and owner notifications."""
from __future__ import annotations

from typing import Any

import httpx


class TelegramUnavailableError(Exception):
    """Raised when Telegram is not configured."""


class TelegramDeliveryError(Exception):
    """Raised when Telegram rejects a request."""


class TelegramClient:
    def __init__(
        self,
        *,
        bot_token: str,
        api_base_url: str = "https://api.telegram.org",
        frontend_base_url: str = "http://localhost:5174",
        timeout_seconds: float = 15.0,
        client: httpx.Client | None = None,
    ) -> None:
        self._token = bot_token.strip()
        self._base_url = api_base_url.rstrip("/")
        self._frontend_base_url = frontend_base_url.rstrip("/")
        self._client = client or httpx.Client(timeout=timeout_seconds)

    @property
    def configured(self) -> bool:
        return bool(self._token)

    def _post(self, method: str, payload: dict[str, Any]) -> dict[str, Any]:
        if not self.configured:
            raise TelegramUnavailableError("TELEGRAM_BOT_TOKEN is not configured.")
        try:
            response = self._client.post(
                f"{self._base_url}/bot{self._token}/{method}",
                json=payload,
            )
        except httpx.HTTPError as exc:
            raise TelegramDeliveryError("Telegram could not be reached.") from exc
        if response.status_code >= 400:
            raise TelegramDeliveryError(
                f"Telegram rejected the request ({response.status_code})."
            )
        try:
            body = response.json()
        except ValueError as exc:
            raise TelegramDeliveryError("Telegram returned an unreadable response.") from exc
        if not body.get("ok"):
            raise TelegramDeliveryError("Telegram reported that the request failed.")
        return body

    def send_message(
        self,
        *,
        chat_id: int | str,
        text: str,
        reply_markup: dict[str, Any] | None = None,
    ) -> None:
        payload: dict[str, Any] = {
            "chat_id": chat_id,
            "text": text[:3800],
            "disable_web_page_preview": True,
        }
        if reply_markup:
            payload["reply_markup"] = reply_markup
        self._post("sendMessage", payload)

    def get_updates(self, *, offset: int | None = None, timeout: int = 25) -> list[dict[str, Any]]:
        payload: dict[str, Any] = {
            "timeout": timeout,
            "allowed_updates": ["message", "callback_query"],
        }
        if offset is not None:
            payload["offset"] = offset
        result = self._post("getUpdates", payload).get("result")
        return result if isinstance(result, list) else []

    def delete_webhook(self) -> None:
        self._post("deleteWebhook", {"drop_pending_updates": False})

    def answer_callback(self, *, callback_query_id: str, text: str) -> None:
        self._post(
            "answerCallbackQuery",
            {"callback_query_id": callback_query_id, "text": text[:180]},
        )

    def send_approval_request(
        self,
        *,
        chat_id: int | str,
        approval: dict[str, Any],
        lead: dict[str, Any],
    ) -> None:
        text = (
            "APPROVAL REQUIRED\n\n"
            f"Business: {lead.get('business_name', 'Unknown')}\n"
            f"Category: {lead.get('category', '') or 'Unspecified'}\n"
            f"Location: {lead.get('location', '') or 'Unspecified'}\n"
            f"Recipient: {approval.get('recipient', '')}\n"
            f"Version: {approval.get('approved_message_version')}\n"
            f"Expires: {approval.get('expires_at')}\n\n"
            f"Subject: {approval.get('exact_subject_snapshot', '')}\n\n"
            f"{approval.get('exact_body_snapshot', '')}"
        )
        keyboard = {
            "inline_keyboard": [
                [
                    {"text": "APPROVE", "callback_data": f"approve:{approval['id']}"},
                    {"text": "REJECT", "callback_data": f"reject:{approval['id']}"},
                ],
                [
                    {"text": "EDIT IN DASHBOARD", "callback_data": f"edit:{approval['id']}"},
                ],
                [
                    {
                        "text": "VIEW LEAD",
                        "url": f"{self._frontend_base_url}/app/leads/{approval['lead_id']}",
                    }
                ],
            ]
        }
        self.send_message(chat_id=chat_id, text=text, reply_markup=keyboard)
