"""Pydantic schemas for structured Groq classification responses."""

from __future__ import annotations

from pydantic import BaseModel, Field


class AiClassificationResponse(BaseModel):
    category: str
    subcategory: str
    document_type: str
    suggested_filename: str
    confidence: float = Field(ge=0.0, le=1.0)
    reason: str
