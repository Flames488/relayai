from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class EvidenceClaim(BaseModel):
    claim: str = Field(min_length=3, max_length=600)
    source_url: str | None = Field(default=None, max_length=500)
    confidence: Literal["low", "medium", "high"] = "low"


class ResearchOutput(BaseModel):
    opportunity_summary: str = Field(min_length=10, max_length=2000)
    recommended_service: str = Field(min_length=3, max_length=300)
    verified_facts: list[EvidenceClaim] = Field(default_factory=list)
    hypotheses: list[EvidenceClaim] = Field(default_factory=list)
    confidence: float = Field(ge=0, le=1)
    score: float = Field(ge=0, le=100)
    rubric_breakdown: dict[str, float] = Field(default_factory=dict)
    outreach_angle: str = Field(default="", max_length=1000)


class ResearchRunOut(BaseModel):
    id: str
    lead_id: str
    model: str
    prompt_version: str
    inputs: dict
    verified_facts: list[EvidenceClaim]
    hypotheses: list[EvidenceClaim]
    opportunity_summary: str
    recommended_service: str
    confidence: float | None
    rubric_breakdown: dict[str, float]
    score: float | None
    status: str
    created_at: str


class ResearchRunListResponse(BaseModel):
    items: list[ResearchRunOut]
