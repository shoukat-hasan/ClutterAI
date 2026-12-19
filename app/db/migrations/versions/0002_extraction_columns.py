"""Add extraction metadata columns to files table (Sprint 2A).

Revision ID: 0002_extraction_columns
Revises: 0001_initial_scan_tables
Create Date: 2026-12-19 09:00:00
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0002_extraction_columns"
down_revision = "0001_initial_scan_tables"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    existing = {col["name"] for col in sa.inspect(bind).get_columns("files")}

    if "extraction_error" not in existing:
        op.add_column("files", sa.Column("extraction_error", sa.Text(), nullable=True))
    if "page_count" not in existing:
        op.add_column("files", sa.Column("page_count", sa.Integer(), nullable=True))
    if "used_ocr" not in existing:
        op.add_column(
            "files",
            sa.Column("used_ocr", sa.Boolean(), nullable=False, server_default=sa.false()),
        )
    if "text_excerpt_hash" not in existing:
        op.add_column(
            "files", sa.Column("text_excerpt_hash", sa.String(length=64), nullable=True)
        )


def downgrade() -> None:
    bind = op.get_bind()
    existing = {col["name"] for col in sa.inspect(bind).get_columns("files")}
    with op.batch_alter_table("files") as batch_op:
        if "used_ocr" in existing:
            batch_op.drop_column("used_ocr")
        if "page_count" in existing:
            batch_op.drop_column("page_count")
