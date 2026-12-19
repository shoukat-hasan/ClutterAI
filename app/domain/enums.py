"""Domain enumerations for plan lifecycle, actions, operations, and confidence bands."""

from __future__ import annotations

from enum import StrEnum


class PlanStatus(StrEnum):
    DRAFT = "draft"
    AWAITING_APPROVAL = "awaiting_approval"
    APPROVED = "approved"
    EXECUTING = "executing"
    COMPLETED = "completed"
    PARTIALLY_COMPLETED = "partially_completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class ItemAction(StrEnum):
    MOVE = "move"
    NEEDS_REVIEW = "needs_review"
    SKIP = "skip"


class OpStatus(StrEnum):
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    DONE = "done"
    FAILED = "failed"
    NOT_STARTED = "not_started"


class OperationStatus(StrEnum):
    EXECUTING = "executing"
    COMPLETED = "completed"
    PARTIALLY_COMPLETED = "partially_completed"
    FAILED = "failed"


class ConfidenceBand(StrEnum):
    CONFIDENT = "confident"        # >= 0.90
    WORTH_A_LOOK = "worth_a_look"  # 0.70 .. 0.89
    NEEDS_REVIEW = "needs_review"  # < 0.70
