"""Daily prospecting automation: discover, research, qualify, draft, queue approvals.

The job never sends outreach. Approved messages are delivered only through
EmailDeliveryService after the owner approves them in the dashboard or Telegram.
"""
from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime
from typing import Any

from app.core.config import Settings
from app.integrations.google_maps import GoogleMapsDiscoverySource, GoogleMapsError
from app.integrations.groq_client import AIResponseError, AIUnavailableError, GroqClient
from app.integrations.overpass import (
    CATEGORIES,
    CITY_BOUNDS,
    OverpassDiscoverySource,
    OverpassError,
)
from app.integrations.repository import DuplicateLeadError, RelayRepository
from app.integrations.telegram_client import (
    TelegramClient,
    TelegramDeliveryError,
    TelegramUnavailableError,
)
from app.services.discovery import DiscoveryService
from app.services.outreach import OutreachGenerationError, OutreachService
from app.services.research import ResearchService
from app.services.system_control import ensure_not_paused
from app.services.telegram_approvals import TelegramApprovalService

logger = logging.getLogger(__name__)

ACTOR_ID = "scheduler:daily-prospecting"


class AutomationService:
    """One bounded daily run. Safe to repeat: duplicates are skipped, sends never happen."""

    def __init__(
        self,
        *,
        repo: RelayRepository,
        settings: Settings,
        ai_client: GroqClient,
        telegram: TelegramClient,
        overpass_source: OverpassDiscoverySource,
        google_source: GoogleMapsDiscoverySource,
    ) -> None:
        self._repo = repo
        self._settings = settings
        self._ai = ai_client
        self._telegram = telegram
        self._overpass = overpass_source
        self._google = google_source
        self._errors: list[dict[str, str]] = []

    def run(self) -> dict[str, Any]:
        ensure_not_paused(self._repo)
        summary: dict[str, Any] = {
            "started_at": datetime.now(UTC).isoformat(),
            "finished_at": None,
            "status": "ok",
            "discovery": {"created": 0, "skipped_duplicates": 0, "sources": []},
            "research": {"processed": 0, "qualified": 0, "skipped": 0},
            "drafting": {"created": 0, "skipped": 0},
            "approvals": {"prepared": 0},
            "digest": {"sent": 0, "reason": None},
            "failure_notification": None,
            "errors": self._errors,
        }

        self._discover(summary)
        self._research_and_qualify(summary)
        self._draft(summary)
        self._queue_approvals(summary)
        self._send_digest(summary)

        summary["finished_at"] = datetime.now(UTC).isoformat()
        summary["status"] = "partial" if self._errors else "ok"
        self._record_run(summary)
        self._notify_failures(summary)
        logger.info(
            "automation.run.completed",
            extra={
                "event": "automation.run",
                "status": summary["status"],
                "created_leads": summary["discovery"]["created"],
                "researched": summary["research"]["processed"],
                "drafts": summary["drafting"]["created"],
                "approvals": summary["approvals"]["prepared"],
                "errors": len(self._errors),
            },
        )
        return summary

    # --- discovery -------------------------------------------------------

    def _discover(self, summary: dict[str, Any]) -> None:
        cities = [city for city in self._settings.automation_city_list if city in CITY_BOUNDS]
        categories = [
            category
            for category in self._settings.automation_category_list
            if category in CATEGORIES
        ]
        for city in self._settings.automation_city_list:
            if city not in CITY_BOUNDS:
                self._error("discovery", f"Unsupported city skipped: {city}")
        for category in self._settings.automation_category_list:
            if category not in CATEGORIES:
                self._error("discovery", f"Unsupported category skipped: {category}")
        if not cities or not categories:
            self._error("discovery", "No supported city/category pairs are configured.")
            return

        limit = self._settings.automation_discovery_limit
        discovery = DiscoveryService(self._repo, self._overpass)
        summary["discovery"]["sources"].append("openstreetmap_overpass")
        for city in cities:
            for category in categories:
                try:
                    result = discovery.search(
                        city=city,
                        category=category,
                        limit=limit,
                        actor_id=ACTOR_ID,
                    )
                except OverpassError as exc:
                    self._error("discovery", f"Overpass {city}/{category}: {exc}")
                    continue
                except Exception as exc:  # isolate one failing pair from the run
                    self._error("discovery", f"Overpass {city}/{category}: {type(exc).__name__}")
                    continue
                summary["discovery"]["created"] += int(result["created_count"])
                summary["discovery"]["skipped_duplicates"] += int(
                    result["skipped_duplicate_count"]
                )

        if not self._google.configured:
            summary["discovery"]["google_maps"] = "skipped (GOOGLE_MAPS_API_KEY not configured)"
            return
        summary["discovery"]["sources"].append("google_maps_places")
        for city in cities:
            for category in categories:
                try:
                    candidates = self._google.search(city=city, category=category, limit=limit)
                except GoogleMapsError as exc:
                    self._error("discovery", f"Google Maps {city}/{category}: {exc}")
                    continue
                created, skipped = self._import_candidates(candidates)
                summary["discovery"]["created"] += created
                summary["discovery"]["skipped_duplicates"] += skipped

    def _import_candidates(self, candidates: list[dict[str, Any]]) -> tuple[int, int]:
        created = 0
        skipped = 0
        for candidate in candidates:
            try:
                self._repo.create_lead(candidate, actor_id=ACTOR_ID)
                created += 1
            except DuplicateLeadError:
                skipped += 1
            except Exception as exc:
                self._error("discovery", f"Lead import failed: {type(exc).__name__}")
        return created, skipped

    # --- research and qualification -------------------------------------

    def _research_and_qualify(self, summary: dict[str, Any]) -> None:
        leads, _ = self._repo.list_leads(
            stage="discovered", limit=self._settings.automation_research_limit
        )
        service = ResearchService(self._repo, self._ai)
        for lead in leads:
            if self._repo.list_research_runs(lead_id=lead["id"], limit=1):
                summary["research"]["skipped"] += 1
                continue
            try:
                run = service.run(lead_id=lead["id"], actor_id=ACTOR_ID)
            except (AIUnavailableError, AIResponseError) as exc:
                self._error("research", f"{lead['business_name']}: {exc}")
                continue
            except Exception as exc:
                self._error("research", f"{lead['business_name']}: {type(exc).__name__}")
                continue
            summary["research"]["processed"] += 1
            score = run.get("score")
            if score is not None and float(score) >= self._settings.automation_qualify_min_score:
                self._repo.update_lead(lead["id"], {"stage": "qualified"}, actor_id=ACTOR_ID)
                summary["research"]["qualified"] += 1

    # --- drafting --------------------------------------------------------

    def _draft(self, summary: dict[str, Any]) -> None:
        leads, _ = self._repo.list_leads(stage="qualified", limit=100)
        service = OutreachService(self._repo, self._ai)
        created = 0
        for lead in leads:
            if created >= self._settings.automation_draft_limit:
                break
            if not (lead.get("contact_email") or "").strip():
                summary["drafting"]["skipped"] += 1
                continue
            if self._repo.has_sent_outbound(lead["id"]):
                summary["drafting"]["skipped"] += 1
                continue
            # One draft per lead: existing drafts (any status) are never duplicated,
            # so repeated daily runs cannot create repeat outreach.
            if self._repo.list_drafts(lead_id=lead["id"], limit=1):
                summary["drafting"]["skipped"] += 1
                continue
            try:
                service.generate(lead_id=lead["id"], actor_id=ACTOR_ID)
            except (OutreachGenerationError, AIUnavailableError, AIResponseError) as exc:
                self._error("drafting", f"{lead['business_name']}: {exc}")
                continue
            except Exception as exc:
                self._error("drafting", f"{lead['business_name']}: {type(exc).__name__}")
                continue
            self._repo.update_lead(lead["id"], {"stage": "draft_ready"}, actor_id=ACTOR_ID)
            summary["drafting"]["created"] += 1
            created += 1

    # --- approvals and digest -------------------------------------------

    def _approval_service(self) -> TelegramApprovalService:
        return TelegramApprovalService(
            repo=self._repo, telegram=self._telegram, settings=self._settings
        )

    def _queue_approvals(self, summary: dict[str, Any]) -> None:
        try:
            prepared = self._approval_service().prepare_pending_approvals(actor_id=ACTOR_ID)
            summary["approvals"]["prepared"] = prepared
        except Exception as exc:
            self._error("approvals", f"Could not queue approvals: {type(exc).__name__}")

    def _send_digest(self, summary: dict[str, Any]) -> None:
        if not self._telegram.configured or not self._settings.telegram_allowed_user_id_set:
            summary["digest"] = {"sent": 0, "reason": "telegram_not_configured"}
            return
        try:
            result = self._approval_service().send_pending_digest()
        except (TelegramUnavailableError, TelegramDeliveryError) as exc:
            self._error("digest", f"Telegram digest failed: {exc}")
            return
        except Exception as exc:
            self._error("digest", f"Telegram digest failed: {type(exc).__name__}")
            return
        summary["digest"] = {
            "sent": result.get("sent_summaries", 0),
            "reason": result.get("reason"),
        }

    # --- recording -------------------------------------------------------

    def _record_run(self, summary: dict[str, Any]) -> None:
        try:
            self._repo.write_audit_log(
                actor_type="owner",
                actor_id=ACTOR_ID,
                action="automation.run.completed",
                entity_type="automation_run",
                entity_id=str(uuid.uuid4()),
                metadata={
                    "status": summary["status"],
                    "started_at": summary["started_at"],
                    "finished_at": summary["finished_at"],
                    "leads_created": summary["discovery"]["created"],
                    "duplicates_skipped": summary["discovery"]["skipped_duplicates"],
                    "researched": summary["research"]["processed"],
                    "qualified": summary["research"]["qualified"],
                    "drafts_created": summary["drafting"]["created"],
                    "approvals_prepared": summary["approvals"]["prepared"],
                    "errors": len(self._errors),
                },
            )
        except Exception as exc:  # a failed audit write must not break the run summary
            logger.warning("Could not record automation run: %s", type(exc).__name__)

    # --- failure notification -------------------------------------------

    def _notify_failures(self, summary: dict[str, Any]) -> None:
        if not self._errors:
            return
        if not self._telegram.configured or not self._settings.telegram_allowed_user_id_set:
            summary["failure_notification"] = "skipped (Telegram not configured)"
            return
        lines = [f"- {item['stage']}: {item['message']}" for item in self._errors[:5]]
        text = (
            f"Relay automation finished with {len(self._errors)} issue(s):\n"
            + "\n".join(lines)
        )
        delivered = 0
        for chat_id in sorted(self._settings.telegram_allowed_user_id_set):
            try:
                self._telegram.send_message(chat_id=chat_id, text=text)
                delivered += 1
            except (TelegramUnavailableError, TelegramDeliveryError):
                continue
        summary["failure_notification"] = "sent" if delivered else "failed"

    def _error(self, stage: str, message: str) -> None:
        self._errors.append({"stage": stage, "message": message[:300]})
