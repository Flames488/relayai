from __future__ import annotations

from app.integrations.repository import RelayRepository


class SystemPausedError(Exception):
    """Raised when owner-triggered emergency pause blocks an action."""


def ensure_not_paused(repo: RelayRepository) -> None:
    if repo.is_system_paused():
        raise SystemPausedError(
            "Relay is paused. Resume processing from Settings or Telegram before continuing."
        )
