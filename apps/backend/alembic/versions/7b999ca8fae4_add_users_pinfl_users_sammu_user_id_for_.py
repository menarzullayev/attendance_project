"""add users.pinfl + sammu_user_id mapping for visit-api

sammu.uz Yii2 API exposes two identifiers per worker:
  - `pinfl`         — 14-digit JSHSHIR (returned by batch-profile-photos)
  - `sammu_user_id` — server-side integer (required by visit-api POST body)

For the edge ↔ master sync to work we have to store BOTH so we can:
  1. UPSERT a worker on its pinfl (stable identity across reinstalls)
  2. POST visit events with the correct `user_id` (Yii2's integer key)

The local `users.id` stays an internal SERIAL; `sammu_user_id` is the
mapped Yii2 integer.

Revision ID: 7b999ca8fae4
Revises: 351a7f0ef054
Create Date: 2026-05-21
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op


revision: str = "7b999ca8fae4"
down_revision: str | Sequence[str] | None = "351a7f0ef054"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("users", sa.Column("pinfl", sa.String(14), nullable=True))
    op.add_column("users", sa.Column("sammu_user_id", sa.Integer(), nullable=True))
    op.create_index("ix_users_pinfl", "users", ["pinfl"], unique=True)
    op.create_index(
        "ix_users_sammu_user_id", "users", ["sammu_user_id"], unique=True
    )


def downgrade() -> None:
    op.drop_index("ix_users_sammu_user_id", table_name="users")
    op.drop_index("ix_users_pinfl", table_name="users")
    op.drop_column("users", "sammu_user_id")
    op.drop_column("users", "pinfl")
