from __future__ import annotations

from pydantic import BaseModel, Field


class ConversationAnalysisOutput(BaseModel):
    summary: str = Field(min_length=10, max_length=2000)
    suggested_reply: str = Field(min_length=10, max_length=1500)
