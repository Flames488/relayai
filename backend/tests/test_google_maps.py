from __future__ import annotations

import httpx
import pytest

from app.integrations.google_maps import GoogleMapsDiscoverySource, GoogleMapsError


def _client(handler) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_search_parses_places_without_email() -> None:
    captured: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["key"] = request.headers.get("X-Goog-Api-Key")
        captured["field_mask"] = request.headers.get("X-Goog-FieldMask")
        return httpx.Response(
            200,
            json={
                "places": [
                    {
                        "id": "abc123",
                        "displayName": {"text": "Lagos Grill House"},
                        "formattedAddress": "12 Marina Rd, Lagos",
                        "websiteUri": "https://lagosgrill.example",
                        "nationalPhoneNumber": "+2348000000000",
                        "googleMapsUri": "https://maps.google.com/?cid=1",
                        "types": ["restaurant"],
                        "businessStatus": "OPERATIONAL",
                    },
                    {
                        "id": "closed1",
                        "displayName": {"text": "Closed Place"},
                        "businessStatus": "CLOSED_PERMANENTLY",
                    },
                ]
            },
        )

    source = GoogleMapsDiscoverySource(api_key="test-key", client=_client(handler))
    candidates = source.search(city="Lagos", category="restaurant", limit=5)

    assert captured["url"].endswith("/places:searchText")
    assert captured["key"] == "test-key"
    assert "places.displayName" in str(captured["field_mask"])
    assert len(candidates) == 1
    lead = candidates[0]
    assert lead["business_name"] == "Lagos Grill House"
    assert lead["source_name"] == "google_maps_places"
    assert lead["contact_email"] is None
    assert lead["website_status"] == "has_website"
    assert lead["stage"] == "discovered"
    assert lead["provider_id"] == "abc123"
    assert lead["source_url"] == "https://maps.google.com/?cid=1"


def test_search_error_does_not_leak_api_key() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            403,
            json={"error": {"message": "Places API (New) has not been used in project"}},
        )

    source = GoogleMapsDiscoverySource(api_key="super-secret-key", client=_client(handler))
    with pytest.raises(GoogleMapsError) as excinfo:
        source.search(city="Lagos", category="restaurant", limit=5)
    message = str(excinfo.value)
    assert "Places API" in message
    assert "super-secret-key" not in message


def test_search_rejects_unsupported_city() -> None:
    source = GoogleMapsDiscoverySource(api_key="test-key", client=_client(lambda r: httpx.Response(200)))
    with pytest.raises(GoogleMapsError):
        source.search(city="Atlantis", category="restaurant", limit=5)
