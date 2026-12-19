"""Read-only organization plan builder deriving destination paths strictly from categories."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path

from app.config import OUTPUT_DIR_NAME
from app.core.filename import sanitize_filename
from app.domain.categories import is_needs_review_category
from app.domain.enums import ItemAction
from app.domain.models import PlanItemModel
from app.safety.conflict_resolver import ConflictResolver
from app.safety.path_validator import PathValidator

_INVALID_DIR_CHARS_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f\x7f]')
_SPACES_RE = re.compile(r"\s+")


@dataclass(frozen=True)
class OrganizerInput:
    """Pure input record describing one file and its current classification."""

    file_id: int
    source_path: str
    category: str
    subcategory: str
    suggested_filename: str
    excluded: bool = False


def folder_name(label: str) -> str:
    """Normalize a category/subcategory label into a safe single folder name."""
    cleaned = _INVALID_DIR_CHARS_RE.sub("", (label or "").strip())
    cleaned = _SPACES_RE.sub("_", cleaned).strip(" ._")
    return cleaned or "Other"


def build_destination(
    root: Path,
    category: str,
    subcategory: str,
    suggested_filename: str,
) -> Path:
    """Derive destination strictly from (category, subcategory, sanitized filename)."""
    safe_name = sanitize_filename(suggested_filename)
    output_root = root / OUTPUT_DIR_NAME
    if is_needs_review_category(category, subcategory):
        return output_root / "Needs_Review" / safe_name
    return output_root / folder_name(category) / folder_name(subcategory) / safe_name


def _is_inside_output_dir(source: Path, output_root: Path) -> bool:
    s_norm = os.path.normcase(os.path.abspath(str(source)))
    o_norm = os.path.normcase(os.path.abspath(str(output_root)))
    try:
        return os.path.commonpath([s_norm, o_norm]) == o_norm
    except ValueError:
        return False


class PlanOrganizer:
    """Builds organization plan items inside <root>/ClutterAI_Organized/."""

    def build_plan(
        self,
        root: Path,
        items: list[OrganizerInput],
        *,
        path_validator: PathValidator | None = None,
        conflict_resolver: ConflictResolver | None = None,
    ) -> list[PlanItemModel]:
        """Compute deterministic, conflict-free, validated plan items without modifying files."""
        resolved_root = Path(os.path.abspath(str(root)))
        output_root = resolved_root / OUTPUT_DIR_NAME
        validator = path_validator or PathValidator(resolved_root)
        resolver = conflict_resolver or ConflictResolver()

        taken: set[str] = set()
        results: list[PlanItemModel] = []

        # Deterministic ordering by normalized source path
        ordered = sorted(items, key=lambda it: os.path.normcase(it.source_path))

        for item in ordered:
            src_path = Path(os.path.abspath(item.source_path))
            safe_name = sanitize_filename(item.suggested_filename)

            if item.excluded or _is_inside_output_dir(src_path, output_root):
                results.append(
                    PlanItemModel(
                        file_id=item.file_id,
                        action=ItemAction.SKIP.value,
                        destination_path=str(src_path),
                        suggested_filename=safe_name,
                        conflict_note="Excluded by user" if item.excluded else "Already organized",
                    )
                )
                continue

            raw_dest = build_destination(resolved_root, item.category, item.subcategory, safe_name)
            validator.validate_destination(raw_dest)

            if os.path.normcase(str(raw_dest)) == os.path.normcase(str(src_path)):
                results.append(
                    PlanItemModel(
                        file_id=item.file_id,
                        action=ItemAction.SKIP.value,
                        destination_path=str(src_path),
                        suggested_filename=safe_name,
                        conflict_note="Already at destination",
                    )
                )
                continue

            final_dest = resolver.resolve(raw_dest, taken)
            validator.validate_destination(final_dest)

            conflict_note: str | None = None
            if os.path.normcase(str(final_dest)) != os.path.normcase(str(raw_dest)):
                conflict_note = f"Renamed to {final_dest.name} to avoid overwriting"

            action = (
                ItemAction.NEEDS_REVIEW.value
                if is_needs_review_category(item.category, item.subcategory)
                else ItemAction.MOVE.value
            )
            results.append(
                PlanItemModel(
                    file_id=item.file_id,
                    action=action,
                    destination_path=str(final_dest),
                    suggested_filename=final_dest.name,
                    conflict_note=conflict_note,
                )
            )

        return results
