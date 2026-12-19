"""Extractor protocol contract."""

from __future__ import annotations

from typing import Protocol

from app.domain.models import ExtractionResult


class BaseExtractor(Protocol):
    """Protocol implemented by all file-type text extractors."""

    def extract(self, file_path: str) -> ExtractionResult: ...
