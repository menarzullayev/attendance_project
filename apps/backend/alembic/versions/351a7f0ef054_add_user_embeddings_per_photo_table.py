"""add user_embeddings per-photo table

Supports the design where a single worker has multiple reference photos
(frontal, profile, with/without glasses, different lighting, etc.) and
each photo is stored as its OWN 512-D vector — never averaged. The earlier
recognition benchmark on the Saidakbar query set showed per-photo storage
gives the best rank-1 / margin tradeoff.

The legacy `users.embedding` column is left in place (now optional) so
existing code paths that read it keep working; new enrolment writes go
through `user_embeddings`, and the ANN search will be updated to query
this table and group-by user_id (taking the best per-photo similarity).

Revision ID: 351a7f0ef054
Revises: 0001_initial_schema
Create Date: 2026-05-21
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects import postgresql

from alembic import op


revision: str = "351a7f0ef054"
down_revision: str | Sequence[str] | None = "0001_initial_schema"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "user_embeddings",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("embedding", Vector(512), nullable=False),
        # Provenance — which photo this embedding came from
        sa.Column("source_path", sa.Text()),
        sa.Column("source_filename", sa.String(255)),
        # Optional quality / metadata for future filtering
        sa.Column("detection_score", sa.Float()),
        sa.Column("detection_model", sa.String(32)),
        sa.Column("recognition_model", sa.String(32)),
        sa.Column("notes", sa.Text()),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
    )
    op.create_index("ix_user_embeddings_user_id", "user_embeddings", ["user_id"])

    # HNSW index for fast cosine ANN search. Same parameters as the legacy
    # idx_users_embedding_hnsw for parity.
    op.execute(
        "CREATE INDEX idx_user_embeddings_hnsw ON user_embeddings "
        "USING hnsw (embedding vector_cosine_ops) WITH (m = 16, ef_construction = 64)"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS idx_user_embeddings_hnsw")
    op.drop_index("ix_user_embeddings_user_id", table_name="user_embeddings")
    op.drop_table("user_embeddings")
