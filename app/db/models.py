"""SQLAlchemy 2 ORM models matching Architecture.md section 6 (Sprint 1 + 2A + 2B + 3)."""

from __future__ import annotations

from datetime import datetime, timezone

import sqlalchemy as sa
from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    """Declarative base for all ClutterAI ORM tables."""


class ScanSession(Base):
    """Represents one folder scan session."""

    __tablename__ = "scan_sessions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    root_path: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="scanning")
    total_files: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    processed_files: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    skipped_files: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    skipped_projects: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    files: Mapped[list[FileRecord]] = relationship(
        back_populates="scan_session", cascade="all, delete-orphan"
    )
    plans: Mapped[list[OrganizationPlanRecord]] = relationship(
        back_populates="scan_session", cascade="all, delete-orphan"
    )


class FileRecord(Base):
    """Represents a discovered supported document belonging to a ScanSession."""

    __tablename__ = "files"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    scan_session_id: Mapped[int] = mapped_column(
        ForeignKey("scan_sessions.id", ondelete="CASCADE"), nullable=False
    )
    original_path: Mapped[str] = mapped_column(Text, nullable=False)
    filename: Mapped[str] = mapped_column(String(260), nullable=False)
    extension: Mapped[str] = mapped_column(String(32), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    modified_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    mime_type: Mapped[str | None] = mapped_column(String(128), nullable=True)
    is_cloud_only: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=sa.false()
    )
    extraction_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="discovered"
    )
    extraction_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    page_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    used_ocr: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=sa.false()
    )
    sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    text_excerpt_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)

    scan_session: Mapped[ScanSession] = relationship(back_populates="files")
    classifications: Mapped[list[ClassificationRecord]] = relationship(
        back_populates="file", cascade="all, delete-orphan"
    )

    __table_args__ = (
        Index("ix_files_scan_session_id", "scan_session_id"),
        Index("ix_files_original_path", "original_path"),
        Index("ix_files_sha256", "sha256"),
    )


class ClassificationRecord(Base):
    """Stores classification decisions for a file, preserving history via is_current."""

    __tablename__ = "classifications"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    file_id: Mapped[int] = mapped_column(
        ForeignKey("files.id", ondelete="CASCADE"), nullable=False
    )
    category: Mapped[str] = mapped_column(String(64), nullable=False)
    subcategory: Mapped[str] = mapped_column(String(64), nullable=False)
    document_type: Mapped[str] = mapped_column(String(128), nullable=False)
    confidence: Mapped[float] = mapped_column(Float, nullable=False)
    source: Mapped[str] = mapped_column(String(16), nullable=False)
    suggested_filename: Mapped[str] = mapped_column(String(260), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    sensitive: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=sa.false()
    )
    is_current: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=sa.true()
    )
    is_reviewed: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=sa.false()
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )

    file: Mapped[FileRecord] = relationship(back_populates="classifications")

    __table_args__ = (
        Index("ix_classifications_file_id", "file_id"),
        Index("ix_classifications_file_id_is_current", "file_id", "is_current"),
        Index(
            "uq_classifications_current_per_file",
            "file_id",
            unique=True,
            sqlite_where=sa.text("is_current = 1"),
        ),
    )


class OrganizationPlanRecord(Base):
    """Represents a proposed file organization plan for a scan session."""

    __tablename__ = "organization_plans"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    scan_session_id: Mapped[int] = mapped_column(
        ForeignKey("scan_sessions.id", ondelete="CASCADE"), nullable=False
    )
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="draft")
    total_items: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )

    scan_session: Mapped[ScanSession] = relationship(back_populates="plans")
    items: Mapped[list[PlanItemRecord]] = relationship(
        back_populates="plan", cascade="all, delete-orphan"
    )


class PlanItemRecord(Base):
    """Represents one file's planned destination and action inside an OrganizationPlan."""

    __tablename__ = "plan_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    plan_id: Mapped[int] = mapped_column(
        ForeignKey("organization_plans.id", ondelete="CASCADE"), nullable=False
    )
    file_id: Mapped[int] = mapped_column(
        ForeignKey("files.id", ondelete="CASCADE"), nullable=False
    )
    action: Mapped[str] = mapped_column(String(32), nullable=False)
    destination_path: Mapped[str] = mapped_column(Text, nullable=False)
    suggested_filename: Mapped[str] = mapped_column(String(260), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")
    conflict_note: Mapped[str | None] = mapped_column(Text, nullable=True)

    plan: Mapped[OrganizationPlanRecord] = relationship(back_populates="items")
    file: Mapped[FileRecord] = relationship()

    __table_args__ = (
        UniqueConstraint("plan_id", "file_id", name="uq_plan_items_plan_file"),
        Index("ix_plan_items_plan_id", "plan_id"),
    )


class OperationRecord(Base):
    """Represents one execution run of an approved organization plan."""

    __tablename__ = "operations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    plan_id: Mapped[int] = mapped_column(
        ForeignKey("organization_plans.id", ondelete="CASCADE"), nullable=False
    )
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="executing")
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    app_version: Mapped[str] = mapped_column(String(32), nullable=False)
    created_dirs_json: Mapped[str] = mapped_column(
        Text, nullable=False, default="[]", server_default="[]"
    )

    plan: Mapped[OrganizationPlanRecord] = relationship()
    items: Mapped[list[OperationItemRecord]] = relationship(
        back_populates="operation", cascade="all, delete-orphan"
    )


class OperationItemRecord(Base):
    """Journal row for a single file move inside an Operation."""

    __tablename__ = "operation_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    operation_id: Mapped[int] = mapped_column(
        ForeignKey("operations.id", ondelete="CASCADE"), nullable=False
    )
    plan_item_id: Mapped[int] = mapped_column(
        ForeignKey("plan_items.id", ondelete="CASCADE"), nullable=False
    )
    source_path: Mapped[str] = mapped_column(Text, nullable=False)
    destination_path: Mapped[str] = mapped_column(Text, nullable=False)
    sha256_before: Mapped[str | None] = mapped_column(String(64), nullable=True)
    size_bytes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    reversal_status: Mapped[str | None] = mapped_column(String(32), nullable=True)
    executed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reversed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    operation: Mapped[OperationRecord] = relationship(back_populates="items")
    plan_item: Mapped[PlanItemRecord] = relationship()

    __table_args__ = (
        Index("ix_operation_items_operation_id", "operation_id"),
        Index("ix_operation_items_status", "status"),
    )


class CloudAuditRecord(Base):
    """Audit row recording what excerpt metadata (hash + length, never text) was sent to Groq."""

    __tablename__ = "cloud_audit"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    file_id: Mapped[int] = mapped_column(
        ForeignKey("files.id", ondelete="CASCADE"), nullable=False
    )
    sent_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )
    model: Mapped[str] = mapped_column(String(128), nullable=False)
    excerpt_chars: Mapped[int] = mapped_column(Integer, nullable=False)
    excerpt_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    category_hint: Mapped[str] = mapped_column(String(64), nullable=False, default="")

    file: Mapped[FileRecord] = relationship()

    __table_args__ = (
        Index("ix_cloud_audit_file_id", "file_id"),
        Index("ix_cloud_audit_sent_at", "sent_at"),
    )
