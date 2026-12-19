"""Read-only organization plan generation, state machine, and reassignment service (M4)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from loguru import logger
from sqlalchemy.orm import Session, sessionmaker

from app.core.filename import sanitize_filename
from app.core.organizer import OrganizerInput, PlanOrganizer
from app.db import repositories
from app.domain.categories import is_needs_review_category, is_valid_category
from app.domain.enums import ItemAction, PlanStatus
from app.safety.conflict_resolver import ConflictResolver
from app.safety.path_validator import PathValidator
from app.services.classification_service import ClassificationService


class PlanStateError(Exception):
    """Raised on an invalid plan status transition or missing plan/item."""


ALLOWED_PLAN_TRANSITIONS: dict[PlanStatus, frozenset[PlanStatus]] = {
    PlanStatus.DRAFT: frozenset({PlanStatus.AWAITING_APPROVAL, PlanStatus.CANCELLED}),
    PlanStatus.AWAITING_APPROVAL: frozenset(
        {PlanStatus.APPROVED, PlanStatus.CANCELLED, PlanStatus.DRAFT}
    ),
    PlanStatus.APPROVED: frozenset({PlanStatus.EXECUTING, PlanStatus.CANCELLED}),
    PlanStatus.EXECUTING: frozenset(
        {PlanStatus.COMPLETED, PlanStatus.PARTIALLY_COMPLETED, PlanStatus.FAILED}
    ),
    PlanStatus.COMPLETED: frozenset(),
    PlanStatus.PARTIALLY_COMPLETED: frozenset(),
    PlanStatus.FAILED: frozenset(),
    PlanStatus.CANCELLED: frozenset(),
}


@dataclass(frozen=True)
class PlanStatsDTO:
    """Aggregate counts for an organization plan."""

    total: int
    will_move: int
    needs_review: int
    skipped: int
    renamed_for_conflict: int
    overwritten: int = 0  # Invariant I5: always 0


@dataclass(frozen=True)
class PlanItemDTO:
    """Tree-friendly DTO representing one file's proposed move/skip inside a plan."""

    id: int
    plan_id: int
    file_id: int
    filename: str
    source_path: str
    source_rel_dir: str
    destination_path: str
    dest_rel_dir: str
    suggested_filename: str
    action: str
    status: str
    conflict_note: str | None
    category: str
    subcategory: str
    is_needs_review: bool
    sensitive: bool
    size_bytes: int


@dataclass(frozen=True)
class PlanDTO:
    """Full read-only organization plan payload exposed to the Drift view UI."""

    id: int
    scan_session_id: int
    root_path: str
    status: str
    created_at: datetime
    approved_at: datetime | None
    stats: PlanStatsDTO
    items: tuple[PlanItemDTO, ...]
    message: str | None = None


def _rel_parent(path_str: str, root: Path) -> str:
    parent = Path(path_str).parent
    try:
        rel = parent.relative_to(root)
        text = rel.as_posix()
        return "." if text == "." else text
    except ValueError:
        return parent.as_posix()


class PlanService:
    """Manages organization plan creation, conflict resolution, reassignment, and transitions."""

    def __init__(
        self,
        session_factory: sessionmaker[Session],
        classification_service: ClassificationService,
        organizer: PlanOrganizer | None = None,
    ) -> None:
        self._session_factory = session_factory
        self._classification_service = classification_service
        self._organizer = organizer or PlanOrganizer()

    def transition(self, plan_id: int, to_status: PlanStatus) -> None:
        """Validate and apply a plan status transition in one place."""
        with self._session_factory() as db:
            plan = repositories.get_organization_plan(db, plan_id)
            if plan is None:
                raise PlanStateError(f"Organization plan not found: {plan_id}")

            current = PlanStatus(plan.status)
            allowed = ALLOWED_PLAN_TRANSITIONS.get(current, frozenset())
            if to_status not in allowed:
                raise PlanStateError(
                    f"Illegal plan transition: {current.value} -> {to_status.value}"
                )

            plan.status = to_status.value
            if to_status == PlanStatus.APPROVED:
                plan.approved_at = datetime.now(timezone.utc)
            db.commit()
            logger.info("Plan {} transitioned {} -> {}", plan_id, current.value, to_status.value)

    def _compute_and_replace_items(
        self,
        db: Session,
        plan_id: int,
        root: Path,
        rows: list[tuple],
        excluded_file_ids: set[int],
    ) -> None:
        inputs: list[OrganizerInput] = []
        for file_row, cls_row in rows:
            if cls_row is None:
                category = "Other"
                subcategory = "Needs_Review"
                suggested = sanitize_filename(file_row.filename)
            else:
                category = cls_row.category
                subcategory = cls_row.subcategory
                suggested = cls_row.suggested_filename

            inputs.append(
                OrganizerInput(
                    file_id=file_row.id,
                    source_path=file_row.original_path,
                    category=category,
                    subcategory=subcategory,
                    suggested_filename=suggested,
                    excluded=file_row.id in excluded_file_ids,
                )
            )

        computed = self._organizer.build_plan(
            root,
            inputs,
            path_validator=PathValidator(root),
            conflict_resolver=ConflictResolver(),
        )
        by_file_id = {m.file_id: m for m in computed}

        existing_items = repositories.list_plan_items_joined(db, plan_id)
        if existing_items:
            for item_row, _file_row, _cls_row in existing_items:
                model = by_file_id[item_row.file_id]
                item_row.action = model.action
                item_row.destination_path = model.destination_path
                item_row.suggested_filename = model.suggested_filename
                item_row.conflict_note = model.conflict_note
                item_row.status = (
                    "excluded" if item_row.file_id in excluded_file_ids else "pending"
                )
            db.flush()
        else:
            repositories.insert_plan_items(db, plan_id, computed)

    def build_plan(self, session_id: int) -> PlanDTO:
        """Cancel older draft/awaiting plans and build a fresh plan in awaiting_approval."""
        with self._session_factory() as db:
            scan_session = repositories.get_scan_session(db, session_id)
            if scan_session is None:
                raise PlanStateError(f"Scan session not found: {session_id}")
            root = Path(os.path.abspath(scan_session.root_path))

            repositories.cancel_active_plans_for_session(db, session_id)
            rows = repositories.list_current_for_session(db, session_id)

            plan = repositories.create_organization_plan(db, session_id, total_items=len(rows))
            self._compute_and_replace_items(db, plan.id, root, rows, excluded_file_ids=set())
            db.commit()
            plan_id = plan.id

        self.transition(plan_id, PlanStatus.AWAITING_APPROVAL)
        logger.info("Built organization plan_id={} for session_id={}", plan_id, session_id)
        return self.get_plan(plan_id)

    def get_plan(self, plan_id: int, *, message: str | None = None) -> PlanDTO:
        """Return a tree-friendly PlanDTO with computed statistics."""
        with self._session_factory() as db:
            plan = repositories.get_organization_plan(db, plan_id)
            if plan is None:
                raise PlanStateError(f"Organization plan not found: {plan_id}")
            scan_session = repositories.get_scan_session(db, plan.scan_session_id)
            root = Path(os.path.abspath(scan_session.root_path)) if scan_session else Path(".")

            joined = repositories.list_plan_items_joined(db, plan_id)
            item_dtos: list[PlanItemDTO] = []

            will_move = 0
            needs_review = 0
            skipped = 0
            renamed_for_conflict = 0

            for plan_item, file_row, cls_row in joined:
                cat = cls_row.category if cls_row is not None else "Other"
                sub = cls_row.subcategory if cls_row is not None else "Needs_Review"
                sensitive = cls_row.sensitive if cls_row is not None else False
                is_nr = (
                    plan_item.action == ItemAction.NEEDS_REVIEW.value
                    or (
                        plan_item.action != ItemAction.SKIP.value
                        and is_needs_review_category(cat, sub)
                    )
                )

                if plan_item.action == ItemAction.SKIP.value:
                    skipped += 1
                elif is_nr:
                    needs_review += 1
                else:
                    will_move += 1

                if plan_item.conflict_note and plan_item.conflict_note.startswith("Renamed to "):
                    renamed_for_conflict += 1

                item_dtos.append(
                    PlanItemDTO(
                        id=plan_item.id,
                        plan_id=plan_item.plan_id,
                        file_id=plan_item.file_id,
                        filename=file_row.filename,
                        source_path=file_row.original_path,
                        source_rel_dir=_rel_parent(file_row.original_path, root),
                        destination_path=plan_item.destination_path,
                        dest_rel_dir=_rel_parent(plan_item.destination_path, root),
                        suggested_filename=plan_item.suggested_filename,
                        action=plan_item.action,
                        status=plan_item.status,
                        conflict_note=plan_item.conflict_note,
                        category=cat,
                        subcategory=sub,
                        is_needs_review=is_nr,
                        sensitive=sensitive,
                        size_bytes=file_row.size_bytes,
                    )
                )

            stats = PlanStatsDTO(
                total=len(item_dtos),
                will_move=will_move,
                needs_review=needs_review,
                skipped=skipped,
                renamed_for_conflict=renamed_for_conflict,
                overwritten=0,
            )
            return PlanDTO(
                id=plan.id,
                scan_session_id=plan.scan_session_id,
                root_path=str(root),
                status=plan.status,
                created_at=plan.created_at,
                approved_at=plan.approved_at,
                stats=stats,
                items=tuple(item_dtos),
                message=message,
            )

    def get_latest_plan_for_session(self, session_id: int) -> PlanDTO | None:
        """Return the latest non-cancelled PlanDTO for `session_id`, if any."""
        with self._session_factory() as db:
            plan = repositories.get_latest_active_plan_for_session(db, session_id)
            if plan is None:
                return None
            plan_id = plan.id
        return self.get_plan(plan_id)

    def _recompute_plan(self, plan_id: int, *, force_include_file_id: int | None = None) -> PlanDTO:
        with self._session_factory() as db:
            plan = repositories.get_organization_plan(db, plan_id)
            if plan is None:
                raise PlanStateError(f"Organization plan not found: {plan_id}")
            if plan.status not in {PlanStatus.DRAFT.value, PlanStatus.AWAITING_APPROVAL.value}:
                raise PlanStateError(f"Cannot modify plan in status '{plan.status}'")

            scan_session = repositories.get_scan_session(db, plan.scan_session_id)
            if scan_session is None:
                raise PlanStateError(f"Scan session not found: {plan.scan_session_id}")
            root = Path(os.path.abspath(scan_session.root_path))

            existing = repositories.list_plan_items_joined(db, plan_id)
            excluded_ids = {
                item_row.file_id
                for item_row, _f, _c in existing
                if item_row.status == "excluded" and item_row.file_id != force_include_file_id
            }
            rows = repositories.list_current_for_session(db, plan.scan_session_id)
            self._compute_and_replace_items(db, plan_id, root, rows, excluded_file_ids=excluded_ids)
            db.commit()

        return self.get_plan(plan_id)

    def reassign_item(self, plan_item_id: int, category: str, subcategory: str) -> PlanDTO:
        """Validate category, persist a manual classification row, and recompute plan destinations."""
        if not is_valid_category(category, subcategory):
            raise PlanStateError(f"Invalid category/subcategory: {category}/{subcategory}")

        with self._session_factory() as db:
            plan_item = repositories.get_plan_item(db, plan_item_id)
            if plan_item is None:
                raise PlanStateError(f"Plan item not found: {plan_item_id}")
            plan_id = plan_item.plan_id
            file_id = plan_item.file_id
            plan = repositories.get_organization_plan(db, plan_id)
            if plan is None or plan.status not in {
                PlanStatus.DRAFT.value,
                PlanStatus.AWAITING_APPROVAL.value,
            }:
                raise PlanStateError("Plan cannot be modified in its current state.")

        self._classification_service.set_category(file_id, category, subcategory)
        return self._recompute_plan(plan_id, force_include_file_id=file_id)

    def exclude_item(self, plan_item_id: int) -> PlanDTO:
        """Mark a plan item as skipped (`excluded`) and recompute conflicts for the plan."""
        with self._session_factory() as db:
            plan_item = repositories.get_plan_item(db, plan_item_id)
            if plan_item is None:
                raise PlanStateError(f"Plan item not found: {plan_item_id}")
            plan_id = plan_item.plan_id
            plan_item.status = "excluded"
            db.commit()

        return self._recompute_plan(plan_id)

    def include_item(self, plan_item_id: int) -> PlanDTO:
        """Restore a user-excluded plan item and recompute conflicts for the plan."""
        with self._session_factory() as db:
            plan_item = repositories.get_plan_item(db, plan_item_id)
            if plan_item is None:
                raise PlanStateError(f"Plan item not found: {plan_item_id}")
            plan_id = plan_item.plan_id
            file_id = plan_item.file_id
            plan_item.status = "pending"
            db.commit()

        return self._recompute_plan(plan_id, force_include_file_id=file_id)

    def cancel_plan(self, plan_id: int) -> PlanDTO:
        """Transition a draft/awaiting/approved plan to cancelled."""
        self.transition(plan_id, PlanStatus.CANCELLED)
        return self.get_plan(plan_id, message="Plan cancelled. No files were moved.")
