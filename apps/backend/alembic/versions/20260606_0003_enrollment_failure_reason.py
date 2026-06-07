"""Add enrollment_failure_reason for failed embedding attempts.

Revision ID: 20260606_0003
Revises: 20260606_0002
Create Date: 2026-06-06
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "20260606_0003"
down_revision = "20260606_0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    cols = {c["name"] for c in sa.inspect(bind).get_columns("users")}
    if "enrollment_failure_reason" in cols:
        return
    with op.batch_alter_table("users") as batch_op:
        batch_op.add_column(
            sa.Column("enrollment_failure_reason", sa.String(64), nullable=True)
        )


def downgrade() -> None:
    with op.batch_alter_table("users") as batch_op:
        batch_op.drop_column("enrollment_failure_reason")
