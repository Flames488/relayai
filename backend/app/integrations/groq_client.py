"""Minimal, bounded Groq client used for evidence-only research.

The client never exposes credentials to the frontend, never executes model
output, and fails loudly instead of inventing a result.
"""
from __future__ import annotations

import json
import time
from typing import Any

import httpx


class AIUnavailableError(Exception):
    """Raised when the AI provider is not configured or rejects credentials."""


class AIResponseError(Exception):
    """Raised when the provider returns an unusable response."""


class GroqClient:
    def __init__(
        self,
        *,
        api_key: str,
        base_url: str = "https://api.groq.com/openai/v1",
        model: str = "llama-3.3-70b-versatile",
        timeout_seconds: float = 45.0,
        max_retries: int = 2,
        client: httpx.Client | None = None,
    ) -> None:
        self._api_key = api_key.strip()
        self._base_url = base_url.rstrip("/")
        self.model = model
        self._max_retries = max(0, max_retries)
        self._client = client or httpx.Client(timeout=timeout_seconds)

    def complete_json(self, *, system_prompt: str, user_prompt: str) -> dict[str, Any]:
        if not self._api_key:
            raise AIUnavailableError("GROQ_API_KEY is not configured on the backend.")

        payload = {
            "model": self.model,
            "temperature": 0.2,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "response_format": {"type": "json_object"},
        }
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }

        response: httpx.Response | None = None
        for attempt in range(self._max_retries + 1):
            try:
                response = self._client.post(
                    f"{self._base_url}/chat/completions",
                    json=payload,
                    headers=headers,
                )
            except httpx.HTTPError as exc:
                if attempt < self._max_retries:
                    time.sleep(1.5**attempt)
                    continue
                raise AIUnavailableError(
                    "The AI provider could not be reached. No research was saved."
                ) from exc

            if response.status_code in (429, 500, 502, 503, 504) and attempt < self._max_retries:
                time.sleep(1.5**attempt)
                continue
            break

        if response is None:
            raise AIUnavailableError("The AI provider did not return a response.")
        if response.status_code in (401, 403):
            raise AIUnavailableError(
                "The AI provider rejected the configured credentials. Check GROQ_API_KEY."
            )
        if response.status_code >= 400:
            raise AIResponseError(
                f"The AI provider returned an error ({response.status_code}). No research was saved."
            )

        try:
            body = response.json()
            content = body["choices"][0]["message"]["content"]
            parsed = json.loads(_strip_code_fence(str(content)))
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise AIResponseError(
                "The AI provider returned an unreadable response. No research was saved."
            ) from exc
        if not isinstance(parsed, dict):
            raise AIResponseError("The AI provider did not return a JSON object.")
        return parsed


def _strip_code_fence(value: str) -> str:
    text = value.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines:
            lines = lines[1:]
        if lines and lines[-1].strip().startswith("```"):
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end != -1 and end > start:
        return text[start : end + 1]
    return text
