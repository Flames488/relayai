from __future__ import annotations

from pydantic import BaseModel, Field


class DraftGenerationRequest(BaseModel):
    lead_id: str = Field(min_length=1, max_length=64)


class DraftGenerationOutput(BaseModel):
    subject: str = Field(min_length=2, max_length=200)
    body: str = Field(min_length=10, max_length=1200)
    personalisation_basis: str = Field(min_length=3, max_length=1000)
