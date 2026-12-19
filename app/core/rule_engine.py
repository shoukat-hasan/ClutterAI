"""Stage A deterministic rule-based classification engine (no PySide6, read-only)."""

from __future__ import annotations

from dataclasses import dataclass
import re
import unicodedata

from app.core.rule_data import DOCUMENT_RULES, DocumentRule, SignalSpec

_MAX_RULE_SCORE = 0.97
_AMBIGUITY_MARGIN = 0.15
_AMBIGUITY_PENALTY = 0.15
_WHITESPACE_RE = re.compile(r"\s+")


@dataclass(frozen=True)
class RuleCandidate:
    """One scored candidate document type with matched signal names."""

    category: str
    subcategory: str
    document_type: str
    score: float
    matched_signals: tuple[str, ...]
    ambiguous: bool = False


def normalize_for_matching(raw: str) -> str:
    """NFKC-normalize, lowercase, and collapse whitespace for regex rule matching."""
    if not raw:
        return ""
    norm = unicodedata.normalize("NFKC", raw).lower()
    return _WHITESPACE_RE.sub(" ", norm).strip()


def _compile_signal_regex(phrase: str) -> re.Pattern[str]:
    escaped = re.escape(phrase.lower()).replace(r"\ ", r"\s+")
    return re.compile(rf"\b{escaped}\b")


@dataclass(frozen=True)
class _CompiledRule:
    rule: DocumentRule
    text_signals: tuple[tuple[SignalSpec, re.Pattern[str]], ...]
    filename_signals: tuple[tuple[SignalSpec, re.Pattern[str]], ...]


class RuleEngine:
    """Scores normalized document text and filename using precompiled weighted signals."""

    def __init__(self, rules: tuple[DocumentRule, ...] = DOCUMENT_RULES) -> None:
        compiled: list[_CompiledRule] = []
        for rule in rules:
            text_sigs: list[tuple[SignalSpec, re.Pattern[str]]] = []
            fn_sigs: list[tuple[SignalSpec, re.Pattern[str]]] = []
            for sig in rule.signals:
                pat = _compile_signal_regex(sig.phrase)
                if sig.is_filename:
                    fn_sigs.append((sig, pat))
                else:
                    text_sigs.append((sig, pat))
            compiled.append(
                _CompiledRule(
                    rule=rule,
                    text_signals=tuple(text_sigs),
                    filename_signals=tuple(fn_sigs),
                )
            )
        self._compiled_rules = tuple(compiled)

    @staticmethod
    def _combine_weights(weights: list[float]) -> float:
        product = 1.0
        for w in weights:
            product *= 1.0 - w
        return min(_MAX_RULE_SCORE, round(1.0 - product, 4))

    def score(self, text: str, filename: str) -> list[RuleCandidate]:
        """Return top 3 RuleCandidate matches sorted by score descending."""
        norm_text = normalize_for_matching(text)
        norm_filename = normalize_for_matching(filename.replace("_", " ").replace("-", " "))

        candidates: list[RuleCandidate] = []
        for item in self._compiled_rules:
            matched_names: list[str] = []
            matched_weights: list[float] = []
            seen_names: set[str] = set()

            for sig, pat in item.text_signals:
                if sig.name not in seen_names and norm_text and pat.search(norm_text):
                    seen_names.add(sig.name)
                    matched_names.append(sig.name)
                    matched_weights.append(sig.weight)

            for sig, pat in item.filename_signals:
                if sig.name not in seen_names and norm_filename and pat.search(norm_filename):
                    seen_names.add(sig.name)
                    matched_names.append(sig.name)
                    matched_weights.append(sig.weight)

            if not matched_weights:
                continue

            combined = self._combine_weights(matched_weights)
            candidates.append(
                RuleCandidate(
                    category=item.rule.category,
                    subcategory=item.rule.subcategory,
                    document_type=item.rule.document_type,
                    score=combined,
                    matched_signals=tuple(matched_names),
                )
            )

        candidates.sort(key=lambda c: (-c.score, -len(c.matched_signals), c.document_type))

        if len(candidates) >= 2:
            top = candidates[0]
            runner_up = candidates[1]
            if (top.score - runner_up.score) <= _AMBIGUITY_MARGIN:
                penalized = max(0.0, round(top.score - _AMBIGUITY_PENALTY, 4))
                candidates[0] = RuleCandidate(
                    category=top.category,
                    subcategory=top.subcategory,
                    document_type=top.document_type,
                    score=penalized,
                    matched_signals=top.matched_signals,
                    ambiguous=True,
                )

        return candidates[:3]
