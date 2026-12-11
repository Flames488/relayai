"""Local Telegram long-polling loop.

Telegram forks delivery between a webhook and getUpdates. Use this worker on a
machine without a public HTTPS endpoint (local development), and use the signed
webhook in production.

Run from the backend directory:

    python -m app.workers.telegram_poll

If a webhook is currently configured for the bot, getUpdates returns 409.
Review that webhook, then rerun with ``--takeover`` to delete it and poll here.
The webhook secret and allowlist checks remain in force for every update.
"""
from __future__ import annotations

import argparse
import logging
import time
from typing import Any

from app.core.config import Settings, get_settings
from app.integrations.repository import RelayRepository, build_repository
from app.integrations.resend_client import ResendClient
from app.integrations.telegram_client import TelegramClient, TelegramDeliveryError
from app.services.email_delivery import EmailDeliveryService
from app.services.telegram_approvals import TelegramApprovalService

logger = logging.getLogger("relay.telegram_poll")

_POLL_TIMEOUT_SECONDS = 25


def build_service(
    settings: Settings, *, poll_timeout: int = _POLL_TIMEOUT_SECONDS
) -> tuple[TelegramApprovalService, TelegramClient, RelayRepository]:
    if not settings.telegram_bot_token.strip():
        raise SystemExit("TELEGRAM_BOT_TOKEN is not configured.")
    if not settings.telegram_allowed_user_id_set:
        raise SystemExit("TELEGRAM_ALLOWED_USER_IDS is not configured.")

    telegram = TelegramClient(
        bot_token=settings.telegram_bot_token,
        api_base_url=settings.telegram_api_base_url,
        frontend_base_url=settings.frontend_base_url,
        timeout_seconds=poll_timeout + 15,
    )
    repo = build_repository(settings)
    resend = ResendClient(
        api_key=settings.resend_api_key,
        from_email=settings.resend_from_email,
    )
    service = TelegramApprovalService(
        repo=repo,
        telegram=telegram,
        settings=settings,
        email_service=EmailDeliveryService(repo, resend),
    )
    return service, telegram, repo


def poll_once(
    service: TelegramApprovalService,
    telegram: TelegramClient,
    *,
    offset: int | None,
    timeout: int = _POLL_TIMEOUT_SECONDS,
) -> tuple[int | None, int]:
    """Process one batch of updates and return (next_offset, handled_count)."""
    updates: list[dict[str, Any]] = telegram.get_updates(offset=offset, timeout=timeout)
    next_offset = offset
    handled = 0
    for update in updates:
        update_id = update.get("update_id")
        try:
            service.handle_update(update)
            handled += 1
        except Exception:  # noqa: BLE001 - one bad update must not stop the loop
            logger.exception("Failed handling Telegram update_id=%s", update_id)
        if isinstance(update_id, int):
            next_offset = update_id + 1
    return next_offset, handled


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Relay local Telegram polling worker.")
    parser.add_argument(
        "--takeover",
        action="store_true",
        help="Delete any configured webhook before polling (webhook and getUpdates conflict).",
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="Process one batch and exit instead of looping.",
    )
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    # Telegram embeds the bot token in every URL; never log httpx request lines.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    settings = get_settings()
    service, telegram, _ = build_service(settings)
    if args.takeover:
        telegram.delete_webhook()
        logger.info("Deleted the configured webhook so this worker can receive updates.")

    logger.info(
        "Polling for %s allowlisted Telegram user(s). Commands: /pending /digest /help",
        len(settings.telegram_allowed_user_id_set),
    )

    offset: int | None = None
    while True:
        try:
            offset, handled = poll_once(service, telegram, offset=offset)
            if handled:
                logger.info("Handled %s Telegram update(s).", handled)
            if args.once:
                return 0
        except KeyboardInterrupt:
            logger.info("Polling stopped.")
            return 0
        except TelegramDeliveryError as exc:
            logger.error("Telegram polling failed: %s", exc)
            if "409" in str(exc):
                logger.error(
                    "A webhook is active for this bot. Disable it, or rerun with --takeover."
                )
            time.sleep(5)


if __name__ == "__main__":
    raise SystemExit(main())
