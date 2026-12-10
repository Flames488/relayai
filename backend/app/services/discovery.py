from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from app.integrations.overpass import (
    CATEGORIES,
    CITY_BOUNDS,
    SOURCE_LABEL,
    SOURCE_NAME,
    SOURCE_URL,
    OverpassDiscoverySource,
    OverpassError,
)
from app.integrations.repository import (
    DuplicateLeadError,
    RelayRepository,
)
from app.services.system_control import ensure_not_paused


class DiscoveryService:
    """Turns permitted public-source results into deduplicated lead records."""

    def __init__(self, repo: RelayRepository, source: OverpassDiscoverySource) -> None:
        self._repo = repo
        self._source = source

    def search(
        self,
        *,
        city: str,
        category: str,
        limit: int,
        actor_id: str,
    ) -> dict[str, Any]:
        ensure_not_paused(self._repo)
        if city not in CITY_BOUNDS:
            raise OverpassError(f"Unsupported discovery city: {city}.")
        if category not in CATEGORIES:
            raise OverpassError(f"Unsupported discovery category: {category}.")

        candidates = self._source.search(city=city, category=category, limit=limit)
        created: list[dict[str, Any]] = []
        skipped_duplicates = 0

        for candidate in candidates:
            try:
                lead = self._repo.create_lead(candidate, actor_id=actor_id)
            except DuplicateLeadError:
                skipped_duplicates += 1
                continue
            created.append(
                {
                    "id": lead["id"],
                    "business_name": lead["business_name"],
                    "category": lead["category"],
                    "location": lead["location"],
                    "website_status": lead["website_status"],
                    "contact_email": lead.get("contact_email"),
                    "source_url": lead.get("source_url"),
                }
            )

        retrieved_at = datetime.now(UTC).isoformat()
        if not candidates:
            message = "No matching public listings were returned for this search."
        elif not created:
            message = (
                "All matching listings were already in the lead database. "
                "No duplicate records were created."
            )
        else:
            message = (
                f"Created {len(created)} new lead(s) from {SOURCE_LABEL}. "
                "Each lead still needs evidence review before outreach."
            )

        return {
            "source": SOURCE_NAME,
            "source_url": SOURCE_URL,
            "city": city,
            "category": str(CATEGORIES[category]["label"]),
            "retrieved_at": retrieved_at,
            "discovered_count": len(candidates),
            "created_count": len(created),
            "skipped_duplicate_count": skipped_duplicates,
            "leads": created,
            "message": message,
        }
