"""Strict Pydantic v2 schemas for structured Groq classification responses."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class AiClassificationResponse(BaseModel):
    """Strict schema rejecting unknown fields and out-of-range confidence values."""

    model_config = ConfigDict(extra="forbid")

    category: str
    subcategory: str
    document_type: str
    suggested_filename: str
    confidence: float = Field(ge=0.0, le=1.0)
    reason: str
