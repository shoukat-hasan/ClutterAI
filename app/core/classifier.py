"""Local-only document classifier combining RuleEngine, SensitiveDetector, and filename rules."""

from __future__ import annotations

from app.config import CONFIDENCE_REVIEW_THRESHOLD, DEFAULT_LOCAL_ONLY
from app.core.filename import sanitize_filename
from app.core.rule_engine import RuleEngine
from app.core.sensitive_detector import SensitiveDetector
from app.domain.categories import format_category_label
from app.domain.models import Classification, ExtractionResult, ScannedFile

_FAILURE_REASONS: dict[str, str] = {
    "password_protected": "Can't read this PDF because it is password protected.",
    "corrupt": "Couldn't read this file because it appears corrupted.",
    "ocr_unavailable": "Scanned document needs Tesseract OCR installed to read text.",
    "no_text": "No readable text found in this document.",
    "empty": "This file is empty.",
    "too_large": "This file is larger than the reading size limit.",
    "io_error": "Could not open this file on disk.",
}


def _is_local_only_target(category: str, subcategory: str) -> bool:
    cat_norm = format_category_label(category).lower()
    sub_norm = format_category_label(subcategory).lower()
    return (
        category.lower() in DEFAULT_LOCAL_ONLY
        or subcategory.lower() in DEFAULT_LOCAL_ONLY
        or cat_norm in DEFAULT_LOCAL_ONLY
        or sub_norm in DEFAULT_LOCAL_ONLY
    )


class DocumentClassifier:
    """Classifies documents strictly on-device using deterministic rules and sensitive flags."""

    def __init__(
        self,
        rule_engine: RuleEngine | None = None,
        sensitive_detector: SensitiveDetector | None = None,
    ) -> None:
        self._rule_engine = rule_engine or RuleEngine()
        self._sensitive_detector = sensitive_detector or SensitiveDetector()

    def classify_cloud_only(self, scanned_file: ScannedFile) -> Classification:
        """Classify a OneDrive placeholder from filename signals only without opening it."""
        safe_name = sanitize_filename(scanned_file.filename)
        candidates = self._rule_engine.score("", scanned_file.filename)
        doc_type = candidates[0].document_type if candidates else "Cloud-only file"
        return Classification(
            category="Other",
            subcategory="Needs_Review",
            document_type=doc_type,
            suggested_filename=safe_name,
            confidence=candidates[0].score if candidates else 0.0,
            source="rule",
            reason="Stored in OneDrive and not downloaded. ClutterAI did not open it.",
            sensitive=False,
        )

    def classify(
        self,
        scanned_file: ScannedFile,
        extraction_result: ExtractionResult,
    ) -> Classification:
        """Classify a document purely locally without storing or exposing document text."""
        if scanned_file.is_cloud_only or extraction_result.error_code == "cloud_only":
            return self.classify_cloud_only(scanned_file)

        safe_name = sanitize_filename(scanned_file.filename)

        if not extraction_result.success:
            reason = _FAILURE_REASONS.get(
                extraction_result.error_code or "",
                "Could not extract text from this document.",
            )
            return Classification(
                category="Other",
                subcategory="Needs_Review",
                document_type="Unreadable",
                suggested_filename=safe_name,
                confidence=0.0,
                source="rule",
                reason=reason,
                sensitive=False,
            )

        sensitive_flags = self._sensitive_detector.scan(extraction_result.text)
        candidates = self._rule_engine.score(extraction_result.text, scanned_file.filename)

        if not candidates:
            return Classification(
                category="Other",
                subcategory="Needs_Review",
                document_type="Unknown",
                suggested_filename=safe_name,
                confidence=0.0,
                source="rule",
                reason="No matching document signals found.",
                sensitive=sensitive_flags.count > 0,
            )

        top = candidates[0]
        is_sensitive = (
            sensitive_flags.count > 0
            or _is_local_only_target(top.category, top.subcategory)
        )
        signal_summary = ", ".join(top.matched_signals)

        if top.score < CONFIDENCE_REVIEW_THRESHOLD:
            reason = f"Might be: {top.document_type} (matched: {signal_summary})."
            if top.ambiguous:
                reason = (
                    f"Might be: {top.document_type} (ambiguous signals; matched: {signal_summary})."
                )
            return Classification(
                category="Other",
                subcategory="Needs_Review",
                document_type=top.document_type,
                suggested_filename=safe_name,
                confidence=top.score,
                source="rule",
                reason=reason,
                sensitive=is_sensitive,
            )

        return Classification(
            category=top.category,
            subcategory=top.subcategory,
            document_type=top.document_type,
            suggested_filename=safe_name,
            confidence=top.score,
            source="rule",
            reason=f"Matched {signal_summary}.",
            sensitive=is_sensitive,
        )
