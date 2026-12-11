from __future__ import annotations

import httpx
import pytest
from fastapi.testclient import TestClient

from app.integrations.deps import get_discovery_source
from app.integrations.overpass import (
    CITY_BOUNDS,
    OverpassDiscoverySource,
    OverpassError,
    build_query,
)
from app.integrations.repository import SqliteDevRepository
from app.services.discovery import DiscoveryService
from tests.conftest import TEST_EMAIL, TEST_PASSWORD


def _mock_overpass() -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "POST"
        assert request.url.path == "/api/interpreter"
        body = request.content.decode("utf-8")
        assert "data=" in body
        assert "6.35" in body  # Lagos bounding box
        return httpx.Response(
            200,
            json={
                "elements": [
                    {
                        "type": "node",
                        "id": 101,
                        "tags": {
                            "name": "Lagos Grill",
                            "amenity": "restaurant",
                            "website": "https://lagosgrill.example",
                            "email": "hello@lagosgrill.example",
                        },
                    },
                    {
                        "type": "way",
                        "id": 202,
                        "tags": {"name": "Island Kitchen", "amenity": "restaurant"},
                    },
                    {
                        "type": "node",
                        "id": 303,
                        "tags": {"amenity": "restaurant"},
                    },
                ]
            },
        )

    return httpx.MockTransport(handler)


def _source() -> OverpassDiscoverySource:
    return OverpassDiscoverySource(
        client=httpx.Client(transport=_mock_overpass()),
        min_interval_seconds=0,
    )


def test_build_query_is_bounded_to_city_and_category() -> None:
    query = build_query("Lagos", "restaurant", limit=5)
    south, west, north, east = CITY_BOUNDS["Lagos"]
    assert f"({south},{west},{north},{east})" in query
    assert 'nwr["amenity"="restaurant"]' in query
    assert "out tags center" in query

    with pytest.raises(OverpassError):
        build_query("London", "restaurant", limit=5)


def test_discovery_creates_leads_and_skips_duplicates(tmp_path) -> None:
    repo = SqliteDevRepository(str(tmp_path / "discovery.db"))
    service = DiscoveryService(repo, _source())

    result = service.search(
        city="Lagos",
        category="restaurant",
        limit=10,
        actor_id=TEST_EMAIL,
    )

    assert result["discovered_count"] == 2
    assert result["created_count"] == 2
    assert result["skipped_duplicate_count"] == 0
    by_name = {lead["business_name"]: lead for lead in result["leads"]}

    with_website = by_name["Lagos Grill"]
    assert with_website["website_status"] == "has_website"
    assert with_website["contact_email"] == "hello@lagosgrill.example"
    assert with_website["source_url"] == "https://www.openstreetmap.org/node/101"

    without_website = by_name["Island Kitchen"]
    assert without_website["website_status"] == "unknown"

    duplicate_result = service.search(
        city="Lagos",
        category="restaurant",
        limit=10,
        actor_id=TEST_EMAIL,
    )
    assert duplicate_result["created_count"] == 0
    assert duplicate_result["skipped_duplicate_count"] == 2


def test_discovery_uses_fallback_endpoint_when_primary_is_at_capacity() -> None:
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.host)
        if request.url.host == "primary.example":
            return httpx.Response(502, text="at capacity")
        return httpx.Response(
            200,
            json={
                "elements": [
                    {
                        "type": "node",
                        "id": 501,
                        "tags": {"name": "Fallback Kitchen", "amenity": "restaurant"},
                    }
                ]
            },
        )

    source = OverpassDiscoverySource(
        api_url="https://primary.example/api/interpreter",
        fallback_api_urls=["https://fallback.example/api/interpreter"],
        client=httpx.Client(transport=httpx.MockTransport(handler)),
        min_interval_seconds=0,
    )
    results = source.search(city="Lagos", category="restaurant", limit=5)
    assert len(results) == 1
    assert results[0]["business_name"] == "Fallback Kitchen"
    assert calls[0] == "primary.example"
    assert "fallback.example" in calls


def test_discovery_source_rate_limit_error_is_reported() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, text="slow down")

    source = OverpassDiscoverySource(
        client=httpx.Client(transport=httpx.MockTransport(handler)),
        min_interval_seconds=0,
    )
    with pytest.raises(OverpassError, match="slow down"):
        source.search(city="Enugu", category="hotel", limit=5)


def _auth_headers(client: TestClient) -> dict[str, str]:
    csrf = client.get("/api/v1/auth/csrf").json()["csrf_token"]
    headers = {"X-CSRF-Token": csrf, "Origin": "http://localhost:5173"}
    response = client.post(
        "/api/v1/auth/login",
        json={"email": TEST_EMAIL, "password": TEST_PASSWORD},
        headers=headers,
    )
    assert response.status_code == 200
    return headers


def test_discovery_routes_require_authentication(client: TestClient) -> None:
    assert client.get("/api/v1/discovery/options").status_code == 401
    assert (
        client.post(
            "/api/v1/discovery/search",
            json={"city": "Lagos", "category": "restaurant", "limit": 5},
        ).status_code
        == 401
    )


def test_discovery_api_returns_real_created_leads(client: TestClient) -> None:
    client.app.dependency_overrides[get_discovery_source] = _source
    headers = _auth_headers(client)

    options = client.get("/api/v1/discovery/options")
    assert options.status_code == 200
    body = options.json()
    assert body["source"] == "openstreetmap_overpass"
    assert "Lagos" in body["cities"]
    assert {item["value"] for item in body["categories"]} >= {"restaurant", "hotel"}

    search = client.post(
        "/api/v1/discovery/search",
        headers=headers,
        json={"city": "Lagos", "category": "restaurant", "limit": 5},
    )
    assert search.status_code == 200
    result = search.json()
    assert result["created_count"] == 2
    assert result["leads"][0]["id"]

    leads = client.get("/api/v1/leads", params={"q": "Lagos Grill"})
    assert leads.status_code == 200
    assert leads.json()["total"] == 1

    activity = client.get("/api/v1/activity")
    assert any(item["action"] == "lead.created" for item in activity.json()["items"])
