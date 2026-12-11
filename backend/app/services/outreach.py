from __future__ import annotations

import json
from typing import Any

from pydantic import ValidationError

from app.integrations.groq_client import AIResponseError, GroqClient
from app.integrations.repository import RelayRepository
from app.schemas.outreach import DraftGenerationOutput
from app.services.system_control import ensure_not_paused


class OutreachGenerationError(Exception):
    """Raised when a draft cannot be generated safely."""


_SYSTEM_PROMPT = """You are Relay's outreach drafting assistant.
Rules:
1. Write one short, respectful email in simple everyday English.
2. Use only the supplied verified evidence and recommended service. Never invent
   a visit, relationship, review, pain point, lost revenue, or promised result.
3. Sound like a helpful person who researched the business, not an agency.
4. Target 40-90 words. Prefer the shortest clear message.
5. State one relevant idea, its practical benefit, and a low-pressure question.
6. Do not use placeholders such as [Business Name]; use the real business name.
7. Return only JSON with subject, body and personalisation_basis.
"""


class OutreachService:
    def __init__(
        self,
        repo: RelayRepository,
        ai_client: GroqClient,
        sender_name: str = "Emmanuel",
    ) -> None:
        self._repo = repo
        self._ai = ai_client
        self._sender_name = sender_name.strip() or "Emmanuel"

    def generate(self, *, lead_id: str, actor_id: str) -> dict[str, Any]:
        ensure_not_paused(self._repo)
        lead = self._repo.get_lead(lead_id)
        recipient = (lead.get("contact_email") or "").strip()
        if not recipient:
            raise OutreachGenerationError(
                "This lead has no verified contact email. Add one before drafting outreach."
            )

        runs = self._repo.list_research_runs(lead_id=lead_id, limit=1)
        if not runs:
            raise OutreachGenerationError(
                "Run evidence-based research for this lead before generating a draft."
            )
        research = runs[0]

        verified_json = json.dumps(
            research.get("verified_facts", []), ensure_ascii=False
        )[:4000]
        hypotheses_json = json.dumps(
            research.get("hypotheses", []), ensure_ascii=False
        )[:2000]
        user_prompt = (
            "Return JSON with subject, body and personalisation_basis.\n\n"
            f"Sender name: {self._sender_name}\n"
            f"Business: {lead['business_name']} ({lead.get('category', '')}, {lead.get('location', '')})\n"
            f"Recommended service: {research.get('recommended_service', '')}\n"
            f"Opportunity: {research.get('opportunity_summary', '')}\n"
            f"Verified evidence: {verified_json}\n"
            f"Hypotheses (do not present as fact): {hypotheses_json}\n"
        )

        raw = self._ai.complete_json(system_prompt=_SYSTEM_PROMPT, user_prompt=user_prompt)
        try:
            output = DraftGenerationOutput.model_validate(raw)
        except ValidationError as exc:
            raise AIResponseError(
                "The AI response did not match the outreach schema. No draft was saved."
            ) from exc

        words = len(output.body.split())
        if words < 20 or words > 120:
            raise AIResponseError(
                f"The generated message was {words} words; Relay requires 20-120 words. No draft was saved."
            )
        lowered = output.body.lower()
        if "[business name]" in lowered or "{{" in lowered or "[your name]" in lowered:
            raise AIResponseError(
                "The generated message still contains placeholders. No draft was saved."
            )

        return self._repo.create_draft(
            {
                "lead_id": lead_id,
                "channel": "email",
                "recipient": recipient,
                "subject": output.subject.strip(),
                "body": output.body.strip(),
                "evidence_summary": output.personalisation_basis.strip(),
            },
            actor_id=actor_id,
        )
