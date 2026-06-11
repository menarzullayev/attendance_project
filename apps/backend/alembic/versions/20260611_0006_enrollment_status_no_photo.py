"""Reclassify photo-missing users from 'failed' to 'no_photo'.

'failed' was used for both genuine errors and users who simply have no photo
on Sammu. Split them: 'no_photo' for data-quality issues, 'failed' only for
actual processing errors.

Revision ID: 20260611_0006
Revises: 20260606_0005
Create Date: 2026-06-11
"""

from __future__ import annotations

from alembic import op

revision = "20260611_0006"
down_revision = "20260608_0006"
branch_labels = None
depends_on = None

_NO_PHOTO_REASONS = ("photo_404", "no_photo_url", "photo_placeholder", "photo_invalid")


def upgrade() -> None:
    placeholders = ",".join(f"'{r}'" for r in _NO_PHOTO_REASONS)
    op.execute(
        f"UPDATE users SET enrollment_status = 'no_photo'"
        f" WHERE enrollment_status = 'failed'"
        f" AND enrollment_failure_reason IN ({placeholders})"
    )


def downgrade() -> None:
    placeholders = ",".join(f"'{r}'" for r in _NO_PHOTO_REASONS)
    op.execute(
        f"UPDATE users SET enrollment_status = 'failed'"
        f" WHERE enrollment_status = 'no_photo'"
        f" AND enrollment_failure_reason IN ({placeholders})"
    )
