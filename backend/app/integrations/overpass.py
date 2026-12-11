"""Permitted lead discovery from OpenStreetMap via the public Overpass API.

OpenStreetMap is open data (ODbL). This adapter makes one bounded query at a
time, identifies Relay in its User-Agent, respects a minimum interval between
requests, and never bypasses access controls.
"""
from __future__ import annotations

import time
from datetime import UTC, datetime
from threading import Lock
from typing import Any

import httpx

SOURCE_NAME = "openstreetmap_overpass"
SOURCE_LABEL = "OpenStreetMap (Overpass API)"
SOURCE_URL = "https://www.openstreetmap.org/"

# Supported first-release categories. These are configurable examples from the
# Master Prompt, not a locked business decision.
CATEGORIES: dict[str, dict[str, Any]] = {
    "restaurant": {
        "label": "Restaurant",
        "filters": ['nwr["amenity"="restaurant"]'],
    },
    "hotel": {
        "label": "Hotel",
        "filters": ['nwr["tourism"="hotel"]'],
    },
    "hospital_clinic": {
        "label": "Hospital or clinic",
        "filters": [
            'nwr["amenity"="hospital"]',
            'nwr["amenity"="clinic"]',
            'nwr["amenity"="doctors"]',
        ],
    },
    "school": {
        "label": "School",
        "filters": ['nwr["amenity"="school"]'],
    },
}

# Approximate city bounding boxes (south, west, north, east). Bounded on purpose:
# discovery starts with one Nigerian city at a time, never worldwide.
CITY_BOUNDS: dict[str, tuple[float, float, float, float]] = {
    "Lagos": (6.35, 3.05, 6.75, 3.75),
    "Abuja": (8.75, 7.20, 9.25, 7.65),
    "Enugu": (6.30, 7.40, 6.60, 7.65),
    "Port Harcourt": (4.70, 6.90, 4.95, 7.15),
}

_EVIDENCE_TAG_KEYS = {
    "name",
    "amenity",
    "tourism",
    "healthcare",
    "website",
    "contact:website",
    "email",
    "contact:email",
    "phone",
    "contact:phone",
    "addr:housenumber",
    "addr:street",
    "addr:city",
    "addr:state",
    "opening_hours",
}


class OverpassError(Exception):
    """Raised when the public discovery source cannot be used safely."""


def build_query(city: str, category: str, limit: int) -> str:
    if city not in CITY_BOUNDS:
        raise OverpassError(f"Unsupported discovery city: {city}.")
    if category not in CATEGORIES:
        raise OverpassError(f"Unsupported discovery category: {category}.")
    south, west, north, east = CITY_BOUNDS[city]
    filters = CATEGORIES[category]["filters"]
    parts = "".join(
        f"{selector}({south},{west},{north},{east});" for selector in filters
    )
    # Ask for a few extra rows because unnamed places are filtered out.
    return f"[out:json][timeout:25];({parts});out tags center {max(limit * 3, 10)};"


class OverpassDiscoverySource:
    """Small, testable client for the Overpass API."""

    def __init__(
        self,
        *,
        api_url: str = "https://overpass-api.de/api/interpreter",
        fallback_api_urls: list[str] | None = None,
        user_agent: str = "Relay/0.3 (private business-development assistant)",
        min_interval_seconds: int = 2,
        client: httpx.Client | None = None,
    ) -> None:
        self._endpoints = [api_url, *(fallback_api_urls or [])]
        self._user_agent = user_agent
        self._min_interval_seconds = min_interval_seconds
        self._client = client or httpx.Client(timeout=30.0, follow_redirects=True)
        self._lock = Lock()
        self._last_request_at = 0.0

    def _respect_minimum_interval(self) -> None:
        with self._lock:
            elapsed = time.monotonic() - self._last_request_at
            wait_for = self._min_interval_seconds - elapsed
            if wait_for > 0:
                time.sleep(wait_for)
            self._last_request_at = time.monotonic()

    def search(self, *, city: str, category: str, limit: int) -> list[dict[str, Any]]:
        query = build_query(city, category, limit)
        response: httpx.Response | None = None
        for endpoint in self._endpoints:
            for attempt in range(2):
                self._respect_minimum_interval()
                try:
                    response = self._client.post(
                        endpoint,
                        data={"data": query},
                        headers={
                            "User-Agent": self._user_agent,
                            "Accept": "application/json",
                        },
                    )
                except httpx.HTTPError:
                    response = None
                    if attempt == 0:
                        time.sleep(2)
                        continue
                    break

                if response.status_code in (502, 503, 504) and attempt == 0:
                    time.sleep(2)
                    continue
                break

            if response is None:
                continue
            if response.status_code == 429:
                raise OverpassError(
                    "The discovery source asked Relay to slow down. Try again shortly."
                )
            if response.status_code >= 500:
                response = None
                continue
            if response.status_code >= 400:
                raise OverpassError(
                    f"The discovery source returned an error ({response.status_code})."
                )
            break

        if response is None:
            raise OverpassError(
                "The public discovery endpoints could not be reached or are at capacity. "
                "No leads were created; try again later."
            )
        try:
            payload = response.json()
        except ValueError as exc:
            raise OverpassError(
                "The discovery source returned an unreadable response."
            ) from exc

        retrieved_at = datetime.now(UTC).isoformat()
        category_label = str(CATEGORIES[category]["label"])
        candidates: list[dict[str, Any]] = []
        for element in payload.get("elements", []):
            if not isinstance(element, dict):
                continue
            tags = element.get("tags") or {}
            if not isinstance(tags, dict):
                continue
            name = str(tags.get("name", "")).strip()
            osm_type = str(element.get("type", "")).strip()
            osm_id = element.get("id")
            if not name or not osm_type or osm_id is None:
                continue

            website = str(tags.get("website") or tags.get("contact:website") or "").strip()
            email = str(tags.get("email") or tags.get("contact:email") or "").strip()
            phone = str(tags.get("phone") or tags.get("contact:phone") or "").strip()
            source_url = f"https://www.openstreetmap.org/{osm_type}/{osm_id}"
            evidence_tags = {
                key: str(value)
                for key, value in tags.items()
                if key in _EVIDENCE_TAG_KEYS or key.startswith("addr:")
            }

            candidates.append(
                {
                    "business_name": name,
                    "category": category_label,
                    "location": city,
                    "source_name": SOURCE_NAME,
                    "source_url": source_url,
                    "provider_id": f"{osm_type}/{osm_id}",
                    "contact_channel": "email",
                    "contact_email": email or None,
                    "contact_phone": phone or None,
                    "website_url": website or None,
                    # A missing website tag is not proof that no website exists.
                    "website_status": "has_website" if website else "unknown",
                    "evidence": [
                        {
                            "source": SOURCE_LABEL,
                            "source_url": source_url,
                            "retrieved_at": retrieved_at,
                            "tags": evidence_tags,
                        }
                    ],
                    "score": None,
                    "stage": "discovered",
                    "notes": (
                        f"Discovered from {SOURCE_LABEL} in {city}. Public listing data "
                        "must be verified before outreach."
                    ),
                }
            )
            if len(candidates) >= limit:
                break
        return candidates
