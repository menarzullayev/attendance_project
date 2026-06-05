"""Initial schema — SQLite compatible.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-05-20
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0001_initial_schema"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "faculties",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name_uz", sa.String(255), nullable=False),
        sa.Column("name_ru", sa.String(255)),
        sa.Column("name_en", sa.String(255)),
        sa.Column("code", sa.String(32)),
        sa.Column("synced_at", sa.DateTime(), server_default=sa.func.now()),
    )

    op.create_table(
        "departments",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("faculty_id", sa.Integer(), sa.ForeignKey("faculties.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name_uz", sa.String(255), nullable=False),
        sa.Column("name_ru", sa.String(255)),
        sa.Column("code", sa.String(32)),
        sa.Column("synced_at", sa.DateTime(), server_default=sa.func.now()),
    )
    op.create_index("ix_departments_faculty_id", "departments", ["faculty_id"])

    op.create_table(
        "groups_",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("department_id", sa.Integer(), sa.ForeignKey("departments.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(64), nullable=False),
        sa.Column("year", sa.Integer()),
        sa.Column("academic_year", sa.String(16)),
        sa.Column("synced_at", sa.DateTime(), server_default=sa.func.now()),
    )
    op.create_index("ix_groups_department_id", "groups_", ["department_id"])

    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("full_name", sa.String(255), nullable=False),
        sa.Column("role", sa.String(32), nullable=False),
        sa.Column("group_id", sa.Integer(), sa.ForeignKey("groups_.id", ondelete="SET NULL")),
        sa.Column("department_id", sa.Integer(), sa.ForeignKey("departments.id", ondelete="SET NULL")),
        sa.Column("faculty_id", sa.Integer(), sa.ForeignKey("faculties.id", ondelete="SET NULL")),
        sa.Column("photo_url", sa.Text()),
        sa.Column("email", sa.String(255)),
        sa.Column("phone", sa.String(32)),
        sa.Column("pinfl", sa.String(14)),
        sa.Column("sammu_user_id", sa.Integer()),
        sa.Column("embedding", sa.LargeBinary()),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("synced_at", sa.DateTime(), server_default=sa.func.now()),
    )
    op.create_index("ix_users_full_name", "users", ["full_name"])
    op.create_index("ix_users_role", "users", ["role"])
    op.create_index("ix_users_group_id", "users", ["group_id"])
    op.create_index("ix_users_pinfl", "users", ["pinfl"], unique=True)
    op.create_index("ix_users_sammu_user_id", "users", ["sammu_user_id"], unique=True)

    op.create_table(
        "user_embeddings",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("embedding", sa.LargeBinary(), nullable=False),
        sa.Column("source_path", sa.Text()),
        sa.Column("source_filename", sa.String(255)),
        sa.Column("detection_score", sa.Float()),
        sa.Column("detection_model", sa.String(32)),
        sa.Column("recognition_model", sa.String(32)),
        sa.Column("notes", sa.Text()),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
    )
    op.create_index("ix_user_embeddings_user_id", "user_embeddings", ["user_id"])

    op.create_table(
        "cameras",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("location", sa.String(255), nullable=False),
        sa.Column("rtsp_url", sa.Text(), nullable=False),
        sa.Column("status", sa.String(32), server_default="active"),
        sa.Column("last_seen", sa.DateTime()),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
    )

    op.create_table(
        "recognition_events",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("full_name", sa.String(255), nullable=False),
        sa.Column("role", sa.String(32), nullable=False),
        sa.Column("seen_at", sa.DateTime(), nullable=False),
        sa.Column("camera_id", sa.Integer(), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("snapshot_url", sa.Text()),
        sa.Column("embedding_id", sa.String(36)),
        sa.Column("status", sa.String(16), nullable=False, server_default="pending"),
        sa.Column("synced_at", sa.DateTime()),
    )
    op.create_index("idx_re_user_seen", "recognition_events", ["user_id", "seen_at"])
    op.create_index("idx_re_seen", "recognition_events", ["seen_at"])
    op.create_index("idx_re_status_seen", "recognition_events", ["status", "seen_at"])

    op.create_table(
        "auth_users",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("email", sa.String(255), unique=True, nullable=False),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column("role", sa.String(32), nullable=False, server_default="admin"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("last_login_at", sa.DateTime()),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now()),
    )
    op.create_index("ix_auth_users_email", "auth_users", ["email"], unique=True)

    op.create_table(
        "audit_log",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("actor_id", sa.Integer()),
        sa.Column("actor_email", sa.String(255)),
        sa.Column("action", sa.String(64), nullable=False),
        sa.Column("resource", sa.String(128)),
        sa.Column("ip_address", sa.String(64)),
        sa.Column("user_agent", sa.Text()),
        sa.Column("payload", sa.Text()),
        sa.Column("timestamp", sa.DateTime(), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_audit_log_action", "audit_log", ["action"])
    op.create_index("ix_audit_log_actor_id", "audit_log", ["actor_id"])
    op.create_index("ix_audit_log_timestamp", "audit_log", ["timestamp"])

    op.create_table(
        "sync_outbox",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("event_id", sa.String(36), unique=True, nullable=False),
        sa.Column("payload", sa.Text(), nullable=False),
        sa.Column("status", sa.String(16), server_default="pending"),
        sa.Column("retry_count", sa.Integer(), server_default="0"),
        sa.Column("last_error", sa.Text()),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
        sa.Column("sent_at", sa.DateTime()),
    )
    op.create_index("ix_sync_outbox_status", "sync_outbox", ["status"])


def downgrade() -> None:
    op.drop_table("sync_outbox")
    op.drop_table("audit_log")
    op.drop_table("auth_users")
    op.drop_table("recognition_events")
    op.drop_table("cameras")
    op.drop_table("user_embeddings")
    op.drop_table("users")
    op.drop_table("groups_")
    op.drop_table("departments")
    op.drop_table("faculties")
