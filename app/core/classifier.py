"""Document classifier combining local RuleEngine, SensitiveDetector, and optional Groq gate."""

from __future__ import annotations

from dataclasses import dataclass

from app.ai.cloud_gate import CloudGate, CloudPolicy, build_excerpt, compute_excerpt_sha256
from app.ai.groq_client import CloudUnavailable, GroqClient
from app.ai.response_validator import ResponseValidator
from app.config import CONFIDENCE_REVIEW_THRESHOLD, DEFAULT_GROQ_MODEL, DEFAULT_LOCAL_ONLY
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


@dataclass(frozen=True)
class CloudAuditEvent:
    """Metadata describing a single Groq excerpt call (never holds the excerpt text)."""

    model: str
    excerpt_chars: int
    excerpt_hash: str
    category_hint: str


def _is_local_only_target(category: str, subcategory: str) -> bool:
    cat_norm = format_category_label(category).lower()
    sub_norm = format_category_label(subcategory).lower()
    return (
        category.lower() in DEFAULT_LOCAL_ONLY
        or subcategory.lower() in DEFAULT_LOCAL_ONLY
        or cat_norm in DEFAULT_LOCAL_ONLY
        or sub_norm in DEFAULT_LOCAL_ONLY
    )


def _append_reason_suffix(reason: str, suffix: str) -> str:
    base = (reason or "").strip()
    if not base:
        return suffix
    if not base.endswith("."):
        base += "."
    return f"{base} {suffix}"


class DocumentClassifier:
    """Classifies documents locally first, calling Groq only when CloudGate allows."""

    def __init__(
        self,
        rule_engine: RuleEngine | None = None,
        sensitive_detector: SensitiveDetector | None = None,
        cloud_gate: CloudGate | None = None,
        groq_client: GroqClient | None = None,
        response_validator: ResponseValidator | None = None,
    ) -> None:
        self._rule_engine = rule_engine or RuleEngine()
        self._sensitive_detector = sensitive_detector or SensitiveDetector()
        self._cloud_gate = cloud_gate or CloudGate()
        self._groq_client = groq_client
        self._response_validator = response_validator or ResponseValidator()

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

    def _classify_local(
        self,
        scanned_file: ScannedFile,
        extraction_result: ExtractionResult,
    ) -> tuple[Classification, str, str, float, bool]:
        """Run local rules + sensitive detection; return (cls, top_cat, top_sub, top_score, sens)."""
        safe_name = sanitize_filename(scanned_file.filename)

        if not extraction_result.success:
            reason = _FAILURE_REASONS.get(
                extraction_result.error_code or "",
                "Could not extract text from this document.",
            )
            return (
                Classification(
                    category="Other",
                    subcategory="Needs_Review",
                    document_type="Unreadable",
                    suggested_filename=safe_name,
                    confidence=0.0,
                    source="rule",
                    reason=reason,
                    sensitive=False,
                ),
                "Other",
                "Needs_Review",
                0.0,
                False,
            )

        sensitive_flags = self._sensitive_detector.scan(extraction_result.text)
        candidates = self._rule_engine.score(extraction_result.text, scanned_file.filename)

        if not candidates:
            is_sens = sensitive_flags.count > 0
            return (
                Classification(
                    category="Other",
                    subcategory="Needs_Review",
                    document_type="Unknown",
                    suggested_filename=safe_name,
                    confidence=0.0,
                    source="rule",
                    reason="No matching document signals found.",
                    sensitive=is_sens,
                ),
                "Other",
                "Needs_Review",
                0.0,
                is_sens,
            )

        top = candidates[0]
        is_sensitive = sensitive_flags.count > 0 or _is_local_only_target(
            top.category, top.subcategory
        )
        signal_summary = ", ".join(top.matched_signals)

        if top.score < CONFIDENCE_REVIEW_THRESHOLD:
            reason = f"Might be: {top.document_type} (matched: {signal_summary})."
            if top.ambiguous:
                reason = (
                    f"Might be: {top.document_type} (ambiguous signals; matched: {signal_summary})."
                )
            return (
                Classification(
                    category="Other",
                    subcategory="Needs_Review",
                    document_type=top.document_type,
                    suggested_filename=safe_name,
                    confidence=top.score,
                    source="rule",
                    reason=reason,
                    sensitive=is_sensitive,
                ),
                top.category,
                top.subcategory,
                top.score,
                is_sensitive,
            )

        return (
            Classification(
                category=top.category,
                subcategory=top.subcategory,
                document_type=top.document_type,
                suggested_filename=safe_name,
                confidence=top.score,
                source="rule",
                reason=f"Matched {signal_summary}.",
                sensitive=is_sensitive,
            ),
            top.category,
            top.subcategory,
            top.score,
            is_sensitive,
        )

    def classify_with_audit(
        self,
        scanned_file: ScannedFile,
        extraction_result: ExtractionResult,
        policy: CloudPolicy | None = None,
        *,
        groq_model: str = DEFAULT_GROQ_MODEL,
    ) -> tuple[Classification, CloudAuditEvent | None, bool]:
        """Classify locally first, then optionally consult Groq if CloudGate allows.

        Returns `(classification, audit_event_or_none, cloud_unreachable)`.
        """
        if scanned_file.is_cloud_only or extraction_result.error_code == "cloud_only":
            return self.classify_cloud_only(scanned_file), None, False

        local_cls, top_cat, top_sub, top_score, is_sensitive = self._classify_local(
            scanned_file, extraction_result
        )

        allowed = self._cloud_gate.allows(
            policy,
            sensitive=is_sensitive,
            local_category=top_cat,
            local_subcategory=top_sub,
            local_score=top_score,
            extraction_success=extraction_result.success,
            text=extraction_result.text,
            is_cloud_only=scanned_file.is_cloud_only,
        )
        if not allowed or policy is None:
            return local_cls, None, False

        excerpt = build_excerpt(extraction_result.text, max_chars=policy.excerpt_chars)
        if not excerpt.strip():
            return local_cls, None, False

        audit_event = CloudAuditEvent(
            model=groq_model,
            excerpt_chars=len(excerpt),
            excerpt_hash=compute_excerpt_sha256(excerpt),
            category_hint=f"{top_cat}/{top_sub}",
        )

        client = self._groq_client or GroqClient(model=groq_model)
        try:
            raw_content = client.classify_excerpt(excerpt, model=groq_model)
        except CloudUnavailable:
            fallback = Classification(
                category=local_cls.category,
                subcategory=local_cls.subcategory,
                document_type=local_cls.document_type,
                suggested_filename=local_cls.suggested_filename,
                confidence=local_cls.confidence,
                source="rule",
                reason=_append_reason_suffix(
                    local_cls.reason, "Groq was not reachable. Used local result."
                ),
                sensitive=is_sensitive,
            )
            return fallback, audit_event, True

        validated = self._response_validator.validate(
            raw_content,
            original_filename=scanned_file.filename,
            local_sensitive=is_sensitive,
        )
        if validated is None:
            fallback = Classification(
                category=local_cls.category,
                subcategory=local_cls.subcategory,
                document_type=local_cls.document_type,
                suggested_filename=local_cls.suggested_filename,
                confidence=local_cls.confidence,
                source="rule",
                reason=_append_reason_suffix(
                    local_cls.reason, "Groq response was invalid. Used local result."
                ),
                sensitive=is_sensitive,
            )
            return fallback, audit_event, False

        return validated, audit_event, False

    def classify(
        self,
        scanned_file: ScannedFile,
        extraction_result: ExtractionResult,
        policy: CloudPolicy | None = None,
    ) -> Classification:
        """Backwards-compatible entry point returning only the Classification."""
        cls, _audit, _unreachable = self.classify_with_audit(
            scanned_file, extraction_result, policy=policy
        )
        return cls
