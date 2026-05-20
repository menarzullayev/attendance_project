"""Initial schema — Yii2 mirror + native tables + pgvector.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-05-20
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from pgvector.sqlalchemy import Vector

from alembic import op

revision: str = "0001_initial_schema"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # pgvector extension
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    # ─── Yii2 mirror tables ───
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
        sa.Column(
            "faculty_id",
            sa.Integer(),
            sa.ForeignKey("faculties.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name_uz", sa.String(255), nullable=False),
        sa.Column("name_ru", sa.String(255)),
        sa.Column("code", sa.String(32)),
        sa.Column("synced_at", sa.DateTime(), server_default=sa.func.now()),
    )
    op.create_index("ix_departments_faculty_id", "departments", ["faculty_id"])

    op.create_table(
        "groups_",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "department_id",
            sa.Integer(),
            sa.ForeignKey("departments.id", ondelete="CASCADE"),
            nullable=False,
        ),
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
        sa.Column(
            "group_id",
            sa.Integer(),
            sa.ForeignKey("groups_.id", ondelete="SET NULL"),
        ),
        sa.Column(
            "department_id",
            sa.Integer(),
            sa.ForeignKey("departments.id", ondelete="SET NULL"),
        ),
        sa.Column(
            "faculty_id",
            sa.Integer(),
            sa.ForeignKey("faculties.id", ondelete="SET NULL"),
        ),
        sa.Column("photo_url", sa.Text()),
        sa.Column("email", sa.String(255)),
        sa.Column("phone", sa.String(32)),
        sa.Column("embedding", Vector(512)),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("synced_at", sa.DateTime(), server_default=sa.func.now()),
    )
    op.create_index("ix_users_full_name", "users", ["full_name"])
    op.create_index("ix_users_role", "users", ["role"])
    op.create_index("ix_users_group_id", "users", ["group_id"])
    op.create_index("ix_users_department_id", "users", ["department_id"])
    op.create_index("ix_users_faculty_id", "users", ["faculty_id"])

    # HNSW index on embedding
    op.execute(
        "CREATE INDEX idx_users_embedding_hnsw ON users "
        "USING hnsw (embedding vector_cosine_ops) WITH (m = 16, ef_construction = 64)"
    )

    # ─── Native tables ───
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

    # recognition_events — partitioned by day
    op.execute(
        """
        CREATE TABLE recognition_events (
            id UUID NOT NULL DEFAULT gen_random_uuid(),
            user_id INTEGER NOT NULL,
            full_name VARCHAR(255) NOT NULL,
            role VARCHAR(32) NOT NULL,
            seen_at TIMESTAMP NOT NULL,
            camera_id INTEGER NOT NULL,
            confidence FLOAT NOT NULL,
            snapshot_url TEXT,
            embedding_id UUID,
            status VARCHAR(16) NOT NULL DEFAULT 'pending',
            synced_at TIMESTAMP,
            PRIMARY KEY (id, seen_at)
        ) PARTITION BY RANGE (seen_at);
        """
    )

    op.execute(
        "CREATE INDEX idx_re_user_seen ON recognition_events (user_id, seen_at DESC)"
    )
    op.execute("CREATE INDEX idx_re_seen ON recognition_events (seen_at)")
    op.execute(
        "CREATE INDEX idx_re_status_seen ON recognition_events (status, seen_at) "
        "WHERE status = 'pending'"
    )

    # Default partition for testing/dev (catches all dates)
    op.execute(
        "CREATE TABLE recognition_events_default PARTITION OF recognition_events DEFAULT"
    )

    op.create_table(
        "auth_users",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("email", sa.String(255), unique=True, nullable=False),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column("role", sa.String(32), nullable=False, server_default="admin"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("last_login_at", sa.DateTime()),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
        sa.Column(
            "updated_at",
            sa.DateTime(),
            server_default=sa.func.now(),
            onupdate=sa.func.now(),
        ),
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
        sa.Column(
            "timestamp",
            sa.DateTime(),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index("ix_audit_log_action", "audit_log", ["action"])
    op.create_index("ix_audit_log_actor_id", "audit_log", ["actor_id"])
    op.create_index("ix_audit_log_timestamp", "audit_log", ["timestamp"])

    op.create_table(
        "sync_outbox",
        sa.Column(
            "id",
            sa.dialects.postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column(
            "event_id",
            sa.dialects.postgresql.UUID(as_uuid=True),
            unique=True,
            nullable=False,
        ),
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
    op.execute("DROP TABLE IF EXISTS recognition_events_default")
    op.execute("DROP TABLE IF EXISTS recognition_events")
    op.drop_table("cameras")
    op.drop_table("users")
    op.drop_table("groups_")
    op.drop_table("departments")
    op.drop_table("faculties")
    op.execute("DROP EXTENSION IF EXISTS vector")
