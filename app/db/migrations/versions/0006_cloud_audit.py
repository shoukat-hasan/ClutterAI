"""Add cloud_audit table for recording Groq excerpt hash/length metadata (Sprint 6).

Revision ID: 0006_cloud_audit
Revises: 0005_operations_journal
Create Date: 2026-12-20 10:25:00
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0006_cloud_audit"
down_revision = "0005_operations_journal"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    existing_tables = set(sa.inspect(bind).get_table_names())
    if "cloud_audit" not in existing_tables:
        op.create_table(
            "cloud_audit",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column(
                "file_id",
                sa.Integer(),
                sa.ForeignKey("files.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("sent_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("model", sa.String(length=128), nullable=False),
            sa.Column("excerpt_chars", sa.Integer(), nullable=False),
            sa.Column("excerpt_hash", sa.String(length=64), nullable=False),
            sa.Column("category_hint", sa.String(length=64), nullable=False, server_default=""),
        )
        op.create_index("ix_cloud_audit_file_id", "cloud_audit", ["file_id"])
        op.create_index("ix_cloud_audit_sent_at", "cloud_audit", ["sent_at"])


def downgrade() -> None:
    bind = op.get_bind()
    existing_tables = set(sa.inspect(bind).get_table_names())
    if "cloud_audit" in existing_tables:
        op.drop_index("ix_cloud_audit_sent_at", table_name="cloud_audit")
        op.drop_index("ix_cloud_audit_file_id", table_name="cloud_audit")
        op.drop_table("cloud_audit")
