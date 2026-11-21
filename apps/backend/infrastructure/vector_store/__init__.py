"""Vector store implementations — pgvector (PG) or Faiss (MySQL)."""

from __future__ import annotations

from collections.abc import Sequence

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from adapters.ai import IVectorStore
from domain.value_objects import Confidence, Embedding, FaceMatch


class PgVectorStore(IVectorStore):
    """pgvector-backed cosine similarity search (PostgreSQL primary)."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def search(
        self, embedding: Embedding, *, top_k: int = 1, threshold: float = 0.5
    ) -> Sequence[FaceMatch]:
        # pgvector <=> operator: cosine distance (1 - similarity)
        sql = text(
            """
            SELECT
                id AS user_id,
                1 - (embedding <=> CAST(:vec AS vector)) AS similarity
            FROM users
            WHERE embedding IS NOT NULL
              AND is_active = true
            ORDER BY embedding <=> CAST(:vec AS vector)
            LIMIT :k
            """
        )
        rows = (
            await self.session.execute(
                sql,
                {"vec": embedding.to_list(), "k": top_k},
            )
        ).all()

        return [
            FaceMatch(
                user_id=row.user_id,
                confidence=Confidence(float(row.similarity)),
            )
            for row in rows
            if row.similarity >= threshold
        ]

    async def upsert(self, user_id: int, embedding: Embedding) -> None:
        sql = text(
            "UPDATE users SET embedding = CAST(:vec AS vector) WHERE id = :uid"
        )
        await self.session.execute(
            sql, {"vec": embedding.to_list(), "uid": user_id}
        )

    async def delete(self, user_id: int) -> None:
        sql = text("UPDATE users SET embedding = NULL WHERE id = :uid")
        await self.session.execute(sql, {"uid": user_id})


__all__ = ["PgVectorStore"]
