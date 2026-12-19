"""Add classifications table for Sprint 2B.

Revision ID: 0003_classifications_table
Revises: 0002_extraction_columns
Create Date: 2026-12-19 09:20:00
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0003_classifications_table"
down_revision = "0002_extraction_columns"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "classifications",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("file_id", sa.Integer(), nullable=False),
        sa.Column("category", sa.String(length=64), nullable=False),
        sa.Column("subcategory", sa.String(length=64), nullable=False),
        sa.Column("document_type", sa.String(length=128), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("source", sa.String(length=16), nullable=False),
        sa.Column("suggested_filename", sa.String(length=260), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("sensitive", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("is_current", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("is_reviewed", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["file_id"], ["files.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_classifications_file_id", "classifications", ["file_id"], unique=False)
    op.create_index(
        "ix_classifications_file_id_is_current",
        "classifications",
        ["file_id", "is_current"],
        unique=False,
    )
    op.create_index(
        "uq_classifications_current_per_file",
        "classifications",
        ["file_id"],
        unique=True,
        sqlite_where=sa.text("is_current = 1"),
    )


def downgrade() -> None:
    op.drop_index("uq_classifications_current_per_file", table_name="classifications")
    op.drop_index("ix_classifications_file_id_is_current", table_name="classifications")
    op.drop_index("ix_classifications_file_id", table_name="classifications")
    op.drop_table("classifications")
