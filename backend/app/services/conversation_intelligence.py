from __future__ import annotations

import json
from typing import Any

from pydantic import ValidationError

from app.integrations.groq_client import AIResponseError, GroqClient
from app.integrations.repository import RelayRepository
from app.schemas.analysis import ConversationAnalysisOutput


class ConversationAnalysisError(Exception):
    """Raised when a conversation cannot be analysed safely."""


_SYSTEM_PROMPT = """You are Relay's conversation-intelligence assistant.
Rules:
1. Summarise only the supplied thread and business context. Never invent facts.
2. Suggest a helpful next reply for the owner to review. It is never sent automatically.
3. Do not agree to pricing, discounts, contracts, deadlines, guarantees, scope or
   legal/clinical commitments. Refer those decisions to the owner.
4. Keep the summary concise and the suggested reply respectful and specific.
5. Return only JSON with summary and suggested_reply.
"""


class ConversationIntelligenceService:
    def __init__(self, repo: RelayRepository, ai_client: GroqClient) -> None:
        self._repo = repo
        self._ai = ai_client

    def analyze(self, *, lead_id: str, actor_id: str) -> dict[str, Any]:
        lead = self._repo.get_lead(lead_id)
        conversation = self._repo.get_conversation(lead_id)
        if not conversation:
            raise ConversationAnalysisError("No conversation exists for this lead yet.")
        messages = self._repo.list_inbound_messages(lead_id=lead_id, limit=20)
        if not messages:
            raise ConversationAnalysisError("No inbound replies are stored for this conversation.")

        drafts = self._repo.list_drafts(lead_id=lead_id, limit=1)
        thread = [
            {
                "intent": message.get("intent"),
                "subject": message.get("subject", ""),
                "body": message.get("body", ""),
                "received_at": message.get("received_at"),
            }
            for message in messages
        ]
        draft_body = drafts[0].get("body", "") if drafts else ""
        user_prompt = (
            "Return JSON with summary and suggested_reply.\n\n"
            f"Business: {lead['business_name']} "
            f"({lead.get('category', '')}, {lead.get('location', '')})\n"
            f"Latest sent draft: {json.dumps(draft_body, ensure_ascii=False)[:3000]}\n"
            f"Thread (newest first): {json.dumps(thread, ensure_ascii=False)[:6000]}\n"
        )

        raw = self._ai.complete_json(system_prompt=_SYSTEM_PROMPT, user_prompt=user_prompt)
        try:
            output = ConversationAnalysisOutput.model_validate(raw)
        except ValidationError as exc:
            raise AIResponseError(
                "The AI response did not match the analysis schema. Nothing was saved."
            ) from exc

        self._repo.update_conversation_analysis(
            conversation_id=conversation["id"],
            ai_summary=output.summary.strip(),
            suggested_reply=output.suggested_reply.strip(),
            actor_id=actor_id,
        )
        return {
            "summary": output.summary.strip(),
            "suggested_reply": output.suggested_reply.strip(),
        }
