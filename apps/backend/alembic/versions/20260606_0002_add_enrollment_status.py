"""Add enrollment_status to users table.

SAS-15: track face embedding generation status per user.
'pending' = photo uploaded, embedding not yet generated.
'complete' = ArcFace embedding generated and stored.

Revision ID: 20260606_0002
Revises: 0001_initial_schema
Create Date: 2026-06-06
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "20260606_0002"
down_revision = "0001_initial_schema"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("users") as batch_op:
        batch_op.add_column(
            sa.Column(
                "enrollment_status",
                sa.String(16),
                nullable=False,
                server_default="pending",
            )
        )
        batch_op.create_index("idx_users_enrollment_status", ["enrollment_status"])

    # Backfill: users with embedding already → complete
    op.execute(
        "UPDATE users SET enrollment_status = 'complete' WHERE embedding IS NOT NULL"
    )


def downgrade() -> None:
    with op.batch_alter_table("users") as batch_op:
        batch_op.drop_index("idx_users_enrollment_status")
        batch_op.drop_column("enrollment_status")
