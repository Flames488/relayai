"""Bounded Resend email adapter for approved, one-at-a-time delivery."""
from __future__ import annotations

import time
from typing import Any

import httpx


class EmailUnavailableError(Exception):
    """Raised when Resend is not configured."""


class EmailDeliveryError(Exception):
    """Raised when Resend rejects or cannot deliver a message."""


class ResendClient:
    def __init__(
        self,
        *,
        api_key: str,
        from_email: str,
        base_url: str = "https://api.resend.com",
        timeout_seconds: float = 30.0,
        max_retries: int = 1,
        client: httpx.Client | None = None,
    ) -> None:
        self._api_key = api_key.strip()
        self._from_email = from_email.strip()
        self._base_url = base_url.rstrip("/")
        self._max_retries = max(0, max_retries)
        self._client = client or httpx.Client(timeout=timeout_seconds)

    @property
    def configured(self) -> bool:
        return bool(self._api_key and self._from_email)

    def send_email(
        self,
        *,
        to: str,
        subject: str,
        body: str,
        idempotency_key: str,
    ) -> dict[str, Any]:
        if not self.configured:
            raise EmailUnavailableError(
                "Resend is not configured. Set RESEND_API_KEY and RESEND_FROM_EMAIL."
            )

        payload = {
            "from": self._from_email,
            "to": [to],
            "subject": subject,
            "text": body,
        }
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
            "Idempotency-Key": idempotency_key,
        }

        response: httpx.Response | None = None
        for attempt in range(self._max_retries + 1):
            try:
                response = self._client.post(
                    f"{self._base_url}/emails", json=payload, headers=headers
                )
            except httpx.HTTPError as exc:
                if attempt < self._max_retries:
                    time.sleep(1.5**attempt)
                    continue
                raise EmailDeliveryError(
                    "Resend could not be reached. The message was not sent."
                ) from exc

            if response.status_code in (429, 500, 502, 503, 504) and attempt < self._max_retries:
                time.sleep(1.5**attempt)
                continue
            break

        if response is None:
            raise EmailDeliveryError("Resend did not return a response.")
        if response.status_code in (401, 403):
            raise EmailUnavailableError(
                "Resend rejected the configured credentials. Check RESEND_API_KEY."
            )
        if response.status_code >= 400:
            raise EmailDeliveryError(
                f"Resend rejected the message ({response.status_code}). It was not sent."
            )

        try:
            data = response.json()
        except ValueError as exc:
            raise EmailDeliveryError("Resend returned an unreadable response.") from exc
        provider_message_id = data.get("id") if isinstance(data, dict) else None
        if not provider_message_id:
            raise EmailDeliveryError("Resend did not return a provider message ID.")
        return {"provider_message_id": str(provider_message_id), "status": "sent"}
