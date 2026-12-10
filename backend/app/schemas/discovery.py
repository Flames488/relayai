from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

DiscoveryCity = Literal["Lagos", "Abuja", "Enugu", "Port Harcourt"]
DiscoveryCategory = Literal["restaurant", "hotel", "hospital_clinic", "school"]


class DiscoverySearchRequest(BaseModel):
    city: DiscoveryCity
    category: DiscoveryCategory
    limit: int = Field(default=10, ge=1, le=25)


class DiscoveryLeadOut(BaseModel):
    id: str
    business_name: str
    category: str
    location: str
    website_status: str
    contact_email: str | None
    source_url: str | None


class DiscoverySearchResponse(BaseModel):
    source: str
    source_url: str
    city: str
    category: str
    retrieved_at: str
    discovered_count: int
    created_count: int
    skipped_duplicate_count: int
    leads: list[DiscoveryLeadOut]
    message: str


class DiscoveryOptionOut(BaseModel):
    value: str
    label: str


class DiscoveryOptionsResponse(BaseModel):
    source: str
    source_label: str
    source_url: str
    terms_url: str
    cities: list[str]
    categories: list[DiscoveryOptionOut]
    max_results: int
