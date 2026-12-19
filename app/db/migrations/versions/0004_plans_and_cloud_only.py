"""Add files.is_cloud_only, organization_plans, and plan_items tables (Sprint 3).

Revision ID: 0004_plans_and_cloud_only
Revises: 0003_classifications_table
Create Date: 2026-12-19 09:40:00
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0004_plans_and_cloud_only"
down_revision = "0003_classifications_table"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    existing_file_cols = {col["name"] for col in sa.inspect(bind).get_columns("files")}
    if "is_cloud_only" not in existing_file_cols:
        op.add_column(
            "files",
            sa.Column("is_cloud_only", sa.Boolean(), nullable=False, server_default=sa.false()),
        )

    op.create_table(
        "organization_plans",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("scan_session_id", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("total_items", sa.Integer(), nullable=False),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["scan_session_id"], ["scan_sessions.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )

    op.create_table(
        "plan_items",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("plan_id", sa.Integer(), nullable=False),
        sa.Column("file_id", sa.Integer(), nullable=False),
        sa.Column("action", sa.String(length=32), nullable=False),
        sa.Column("destination_path", sa.Text(), nullable=False),
        sa.Column("suggested_filename", sa.String(length=260), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("conflict_note", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(["file_id"], ["files.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["plan_id"], ["organization_plans.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("plan_id", "file_id", name="uq_plan_items_plan_file"),
    )
    op.create_index("ix_plan_items_plan_id", "plan_items", ["plan_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_plan_items_plan_id", table_name="plan_items")
    op.drop_table("plan_items")
    op.drop_table("organization_plans")
    with op.batch_alter_table("files") as batch_op:
        batch_op.drop_column("is_cloud_only")
