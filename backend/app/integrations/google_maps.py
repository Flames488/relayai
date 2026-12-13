"""Bounded discovery adapter for the Google Maps Places API (New).

One bounded Text Search request per city/category pair. The API key stays
server-side (Render environment variable) and is never logged or returned.
"""
from __future__ import annotations

import time
from datetime import UTC, datetime
from typing import Any

import httpx

from app.integrations.overpass import CATEGORIES, CITY_BOUNDS

SOURCE_NAME = "google_maps_places"
SOURCE_LABEL = "Google Maps (Places API)"

_FIELD_MASK = (
    "places.id,places.displayName,places.formattedAddress,places.websiteUri,"
    "places.nationalPhoneNumber,places.googleMapsUri,places.types,places.businessStatus"
)


class GoogleMapsError(Exception):
    """Raised when Google Maps discovery cannot complete safely."""


class GoogleMapsUnavailableError(GoogleMapsError):
    """Raised when no Google Maps API key is configured."""


class GoogleMapsDiscoverySource:
    def __init__(
        self,
        *,
        api_key: str,
        api_url: str = "https://places.googleapis.com/v1/places:searchText",
        timeout_seconds: float = 20.0,
        max_retries: int = 1,
        client: httpx.Client | None = None,
    ) -> None:
        self._api_key = api_key.strip()
        self._api_url = api_url.strip()
        self._max_retries = max(0, max_retries)
        self._client = client or httpx.Client(timeout=timeout_seconds)

    @property
    def configured(self) -> bool:
        return bool(self._api_key and self._api_url)

    def search(self, *, city: str, category: str, limit: int) -> list[dict[str, Any]]:
        if not self.configured:
            raise GoogleMapsUnavailableError("GOOGLE_MAPS_API_KEY is not configured.")
        if city not in CITY_BOUNDS:
            raise GoogleMapsError(f"Unsupported discovery city: {city}.")
        if category not in CATEGORIES:
            raise GoogleMapsError(f"Unsupported discovery category: {category}.")

        category_label = str(CATEGORIES[category]["label"])
        payload = {
            "textQuery": f"{category_label} in {city}, Nigeria",
            "maxResultCount": max(1, min(limit, 20)),
            "regionCode": "NG",
            "languageCode": "en",
        }
        headers = {
            "Content-Type": "application/json",
            "X-Goog-Api-Key": self._api_key,
            "X-Goog-FieldMask": _FIELD_MASK,
        }

        response: httpx.Response | None = None
        for attempt in range(self._max_retries + 1):
            try:
                response = self._client.post(self._api_url, json=payload, headers=headers)
            except httpx.HTTPError as exc:
                if attempt < self._max_retries:
                    time.sleep(1.5**attempt)
                    continue
                raise GoogleMapsError(
                    "Google Maps could not be reached. No leads were imported from it."
                ) from exc
            if response.status_code in (429, 500, 502, 503, 504) and attempt < self._max_retries:
                time.sleep(1.5**attempt)
                continue
            break

        if response is None or response.status_code != 200:
            detail = ""
            if response is not None:
                try:
                    body = response.json()
                    if isinstance(body, dict):
                        detail = str((body.get("error") or {}).get("message", ""))[:200]
                except ValueError:
                    detail = ""
            suffix = f": {detail}" if detail else "."
            raise GoogleMapsError(f"Google Maps rejected the search{suffix}")

        try:
            body = response.json()
        except ValueError as exc:
            raise GoogleMapsError("Google Maps returned an unreadable response.") from exc
        places = body.get("places") if isinstance(body, dict) else None
        if not isinstance(places, list):
            return []

        retrieved_at = datetime.now(UTC).isoformat()
        candidates: list[dict[str, Any]] = []
        for place in places:
            if len(candidates) >= limit:
                break
            if not isinstance(place, dict):
                continue
            display_name = place.get("displayName")
            name = (
                str(display_name.get("text", "")).strip()
                if isinstance(display_name, dict)
                else ""
            )
            if not name:
                continue
            if place.get("businessStatus") == "CLOSED_PERMANENTLY":
                continue

            place_id = str(place.get("id") or "").strip()
            source_url = str(place.get("googleMapsUri") or "").strip()
            if not source_url and place_id:
                source_url = f"https://www.google.com/maps/place/?q=place_id:{place_id}"
            website = str(place.get("websiteUri") or "").strip()
            phone = str(place.get("nationalPhoneNumber") or "").strip()
            address = str(place.get("formattedAddress") or "").strip()
            types = place.get("types") if isinstance(place.get("types"), list) else []
            tags = {
                "address": address,
                "website": website,
                "phone": phone,
                "business_status": str(place.get("businessStatus") or ""),
                "types": ", ".join(str(item) for item in types[:10]),
            }

            candidates.append(
                {
                    "business_name": name,
                    "category": category_label,
                    "location": city,
                    "source_name": SOURCE_NAME,
                    "source_url": source_url or None,
                    "provider_id": place_id or None,
                    "contact_channel": "email",
                    # Places API does not expose email addresses; add one manually
                    # before outreach is allowed for this lead.
                    "contact_email": None,
                    "contact_phone": phone or None,
                    "website_url": website or None,
                    "website_status": "has_website" if website else "unknown",
                    "evidence": [
                        {
                            "source": SOURCE_LABEL,
                            "source_url": source_url or None,
                            "retrieved_at": retrieved_at,
                            "tags": {key: value for key, value in tags.items() if value},
                        }
                    ],
                    "score": None,
                    "stage": "discovered",
                    "notes": (
                        f"Discovered from {SOURCE_LABEL} in {city}. Public listing data "
                        "must be verified before outreach; no email was supplied by the source."
                    ),
                }
            )
        return candidates
