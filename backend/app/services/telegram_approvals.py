from __future__ import annotations

from typing import Any

from app.core.config import Settings
from app.integrations.repository import ConflictError, NotFoundError, RelayRepository
from app.integrations.telegram_client import TelegramClient

_HELP_TEXT = (
    "Relay commands:\n"
    "/pending - messages awaiting approval\n"
    "/leads - recent leads\n"
    "/status - backend and integration status\n"
    "/stats - lead and approval counts\n"
    "/agents - durable task queue summary\n"
    "/pause - pause discovery/research/drafting/sending\n"
    "/resume - resume permitted processing\n"
    "/help - this command list"
)


class TelegramApprovalService:
    def __init__(
        self,
        *,
        repo: RelayRepository,
        telegram: TelegramClient,
        settings: Settings,
    ) -> None:
        self._repo = repo
        self._telegram = telegram
        self._settings = settings
        self._allowed_user_ids = settings.telegram_allowed_user_id_set

    def handle_update(self, update: dict[str, Any]) -> dict[str, Any]:
        message = update.get("message") if isinstance(update.get("message"), dict) else None
        callback = (
            update.get("callback_query")
            if isinstance(update.get("callback_query"), dict)
            else None
        )

        if callback is not None:
            sender = callback.get("from") if isinstance(callback.get("from"), dict) else {}
            user_id = str(sender.get("id", ""))
            chat = (
                callback.get("message", {}).get("chat", {})
                if isinstance(callback.get("message"), dict)
                else {}
            )
            chat_id = chat.get("id")
            if not self._is_allowed(user_id):
                return {"handled": False, "reason": "unauthorized"}
            return self._handle_callback(callback, user_id=user_id, chat_id=chat_id)

        if message is not None:
            sender = message.get("from") if isinstance(message.get("from"), dict) else {}
            user_id = str(sender.get("id", ""))
            chat_id = (message.get("chat") or {}).get("id")
            text = str(message.get("text") or "").strip()
            if not self._is_allowed(user_id):
                return {"handled": False, "reason": "unauthorized"}
            self._handle_command(text=text, user_id=user_id, chat_id=chat_id)
            return {"handled": True, "reason": "command"}

        return {"handled": False, "reason": "unsupported_update"}

    def _is_allowed(self, user_id: str) -> bool:
        return bool(user_id) and user_id in self._allowed_user_ids

    def _handle_callback(
        self, callback: dict[str, Any], *, user_id: str, chat_id: int | None
    ) -> dict[str, Any]:
        callback_id = str(callback.get("id", ""))
        data = str(callback.get("data", ""))
        action, _, approval_id = data.partition(":")
        if not action or not approval_id:
            self._telegram.answer_callback(
                callback_query_id=callback_id, text="Unsupported action."
            )
            return {"handled": False, "reason": "bad_callback"}

        if action == "edit":
            try:
                approval = self._repo.get_approval(approval_id)
            except NotFoundError:
                self._telegram.answer_callback(
                    callback_query_id=callback_id, text="Approval not found."
                )
                return {"handled": False, "reason": "not_found"}
            link = (
                f"{self._settings.frontend_base_url.rstrip('/')}/app/leads/"
                f"{approval['lead_id']}"
            )
            self._telegram.answer_callback(
                callback_query_id=callback_id,
                text="Editing requires the dashboard.",
            )
            if chat_id is not None:
                self._telegram.send_message(
                    chat_id=chat_id,
                    text=f"Edit the draft in the owner dashboard:\n{link}",
                )
            return {"handled": True, "reason": "edit_redirect"}

        if action not in {"approve", "reject"}:
            self._telegram.answer_callback(
                callback_query_id=callback_id, text="Unsupported action."
            )
            return {"handled": False, "reason": "bad_action"}

        try:
            self._repo.get_approval(approval_id)
        except NotFoundError:
            self._telegram.answer_callback(
                callback_query_id=callback_id, text="Approval not found."
            )
            return {"handled": False, "reason": "not_found"}

        decision = "approve" if action == "approve" else "reject"
        try:
            result = self._repo.decide_approval(
                approval_id=approval_id,
                decision=decision,
                approver_type="telegram",
                approver_id=user_id,
            )
        except ConflictError as exc:
            self._telegram.answer_callback(
                callback_query_id=callback_id, text=str(exc)[:150]
            )
            return {"handled": False, "reason": "conflict"}

        label = "Approved" if decision == "approve" else "Rejected"
        self._telegram.answer_callback(
            callback_query_id=callback_id,
            text=f"{label} version {result['approved_message_version']}.",
        )
        if chat_id is not None:
            self._telegram.send_message(
                chat_id=chat_id,
                text=(
                    f"{label} exact version {result['approved_message_version']} "
                    f"for {result['recipient']}. It is not sent automatically."
                ),
            )
        return {"handled": True, "reason": decision, "approval_id": approval_id}

    def _handle_command(self, *, text: str, user_id: str, chat_id: int | None) -> None:
        command = text.split()[0].split("@")[0].lower() if text else ""
        if command == "/start":
            reply = (
                "Relay private command centre.\n"
                f"Verified Telegram user ID: {user_id}.\n"
                "Use /help for available commands."
            )
        elif command == "/help":
            reply = _HELP_TEXT
        elif command == "/pending":
            reply = self._format_pending()
        elif command == "/leads":
            reply = self._format_leads()
        elif command == "/status":
            reply = self._format_status()
        elif command == "/stats":
            reply = self._format_stats()
        elif command == "/agents":
            reply = self._format_agents()
        elif command == "/pause":
            self._repo.set_system_paused(
                paused=True, reason="telegram", actor_id=user_id
            )
            reply = "Relay paused. Discovery, research, drafting and sending are blocked."
        elif command == "/resume":
            self._repo.set_system_paused(
                paused=False, reason="telegram", actor_id=user_id
            )
            reply = "Relay resumed for permitted processing."
        else:
            reply = "Unknown command. Use /help."
        if chat_id is not None:
            self._telegram.send_message(chat_id=chat_id, text=reply)

    def _format_pending(self) -> str:
        approvals = self._repo.list_approvals(status="pending", limit=10)
        if not approvals:
            return "No pending approvals."
        lines = ["Pending approvals:"]
        for approval in approvals:
            try:
                lead = self._repo.get_lead(approval["lead_id"])
                name = lead.get("business_name", "Unknown business")
            except NotFoundError:
                name = "Unknown business"
            lines.append(
                f"- {name} | v{approval['approved_message_version']} | "
                f"{approval['recipient']} | {approval['id'][:8]}"
            )
        return "\n".join(lines)

    def _format_leads(self) -> str:
        leads, total = self._repo.list_leads(limit=5)
        if not leads:
            return "No leads stored yet."
        lines = [f"Recent leads ({total} total):"]
        for lead in leads:
            lines.append(
                f"- {lead['business_name']} | {lead.get('category') or 'Uncategorized'} | "
                f"{lead.get('location') or 'No location'} | {lead.get('stage')}"
            )
        return "\n".join(lines)

    def _format_status(self) -> str:
        integrations = self._settings.integration_readiness
        return (
            "Relay status:\n"
            f"Environment: {self._settings.environment}\n"
            f"Storage: {self._settings.storage_backend}\n"
            f"Supabase: {'configured' if integrations['supabase_configured'] else 'not configured'}\n"
            f"Groq: {'configured' if integrations['groq_configured'] else 'not configured'}\n"
            f"Resend: {'configured' if integrations['resend_configured'] else 'not configured'}\n"
            f"Telegram: {'configured' if integrations['telegram_configured'] else 'not configured'}"
        )

    def _format_agents(self) -> str:
        summary = self._repo.agent_task_summary()
        return (
            "Task queue (worker disabled):\n"
            f"Total: {summary['total']}\n"
            f"Queued: {summary['queued']}\n"
            f"Processing: {summary['processing']}\n"
            f"Completed: {summary['completed']}\n"
            f"Retryable failed: {summary['retryable_failed']}\n"
            f"Permanently failed: {summary['permanently_failed']}\n"
            f"Cancelled: {summary['cancelled']}"
        )

    def _format_stats(self) -> str:
        _, lead_total = self._repo.list_leads(limit=1)
        pending = self._repo.list_approvals(status="pending", limit=200)
        approved = self._repo.list_approvals(status="approved", limit=200)
        return (
            "Relay counts:\n"
            f"Leads: {lead_total}\n"
            f"Pending approvals: {len(pending)}\n"
            f"Approved, not sent: {len(approved)}"
        )
