"""Add next_retry_at to sync_outbox for exponential backoff.

Revision ID: 20260608_0006
Revises: 20260606_0005
Create Date: 2026-06-08
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "20260608_0006"
down_revision = "20260606_0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    cols = {c["name"] for c in sa.inspect(bind).get_columns("sync_outbox")}
    if "next_retry_at" in cols:
        return
    with op.batch_alter_table("sync_outbox") as batch_op:
        batch_op.add_column(
            sa.Column("next_retry_at", sa.Text(), nullable=True)
        )


def downgrade() -> None:
    with op.batch_alter_table("sync_outbox") as batch_op:
        batch_op.drop_column("next_retry_at")
