"""Add scan_sessions.skipped_projects, operations, and operation_items tables (Sprint 4).

Revision ID: 0005_operations_journal
Revises: 0004_plans_and_cloud_only
Create Date: 2026-12-19 15:45:00
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0005_operations_journal"
down_revision = "0004_plans_and_cloud_only"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    existing_scan_cols = {col["name"] for col in sa.inspect(bind).get_columns("scan_sessions")}
    if "skipped_projects" not in existing_scan_cols:
        op.add_column(
            "scan_sessions",
            sa.Column("skipped_projects", sa.Integer(), nullable=False, server_default="0"),
        )

    op.create_table(
        "operations",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("plan_id", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("app_version", sa.String(length=32), nullable=False),
        sa.Column("created_dirs_json", sa.Text(), nullable=False, server_default="[]"),
        sa.ForeignKeyConstraint(["plan_id"], ["organization_plans.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )

    op.create_table(
        "operation_items",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("operation_id", sa.Integer(), nullable=False),
        sa.Column("plan_item_id", sa.Integer(), nullable=False),
        sa.Column("source_path", sa.Text(), nullable=False),
        sa.Column("destination_path", sa.Text(), nullable=False),
        sa.Column("sha256_before", sa.String(length=64), nullable=True),
        sa.Column("size_bytes", sa.Integer(), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("reversal_status", sa.String(length=32), nullable=True),
        sa.Column("executed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reversed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["operation_id"], ["operations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["plan_item_id"], ["plan_items.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_operation_items_operation_id", "operation_items", ["operation_id"], unique=False)
    op.create_index("ix_operation_items_status", "operation_items", ["status"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_operation_items_status", table_name="operation_items")
    op.drop_index("ix_operation_items_operation_id", table_name="operation_items")
    op.drop_table("operation_items")
    op.drop_table("operations")
    with op.batch_alter_table("scan_sessions") as batch_op:
        batch_op.drop_column("skipped_projects")
