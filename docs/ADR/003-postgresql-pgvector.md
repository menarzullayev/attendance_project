# ADR-003: PostgreSQL + pgvector (PRIMARY) + MySQL/Faiss (Dynamic Alternative)

**Status:** SUPERSEDED (2026-06-11 — SQLite + FAISS bilan almashtirildi)
**Sana:** 2026-05-20
**Mas'ul:** CTO

> **2026-06-11 UPDATE:** PostgreSQL hech qachon ishga tushirilmadi. 2–10K user uchun SQLite yetarli,
> tarmoq overhead yo'q, $0 OPEX. pgvector o'rniga FAISS in-process. ADR-015 yozilishi kerak.

## Context

Face Recognition uchun 512-dim embedding'larni saqlash va cosine similarity bilan tezkor qidirish kerak. Shu bilan birga, biznes ma'lumotlar (users, events, faculties) ham saqlanishi shart.

Mumkin bo'lgan yondashuvlar:
1. Yagona DB (PostgreSQL + pgvector)
2. Hybrid (PG + dedicated vector DB — Qdrant/Milvus)
3. In-memory (Faiss + PG metadata)

Biznes talab:
> "PostgreSQL + pgvector ustuvor baza, ammo MySQL dan foydalanishimiz ham mumkin! Dinamik tanlov kerak bizga."

Bu degani — kod **DB-agnostic** bo'lishi kerak.

## Decision

**Primary:** PostgreSQL 16 + pgvector extension
**Dynamic alternative:** MySQL 8 + Faiss (in-process)
**Abstraction:** `IFaceVectorStore` interface + factory pattern

### PostgreSQL Setup

```sql
CREATE EXTENSION IF NOT EXISTS vector;

ALTER TABLE users
ADD COLUMN embedding VECTOR(512);

-- HNSW index (fast approximate nearest neighbor)
CREATE INDEX idx_users_embedding ON users
USING hnsw (embedding vector_cosine_ops)
WITH (m = 16, ef_construction = 64);
```

```python
# infrastructure/vector_store/pg_vector.py
class PgVectorStore(IFaceVectorStore):
    async def search(self, embedding: np.ndarray, top_k: int = 1, threshold: float = 0.5):
        sql = """
        SELECT id, full_name, 1 - (embedding <=> %s::vector) AS similarity
        FROM users
        WHERE embedding IS NOT NULL
        ORDER BY embedding <=> %s::vector
        LIMIT %s;
        """
        rows = await db.fetch(sql, embedding, embedding, top_k)
        return [r for r in rows if r['similarity'] >= threshold]
```

### MySQL Setup (Dynamic)

```python
# infrastructure/vector_store/faiss_store.py
class FaissVectorStore(IFaceVectorStore):
    """MySQL backend: metadata in MySQL, vectors in Faiss in-memory."""

    def __init__(self):
        self.index = faiss.IndexFlatIP(512)  # cosine via normalized vectors
        self.id_map: list[int] = []          # row position → user_id
        self._load_from_mysql()              # bootstrap on startup

    async def search(self, embedding: np.ndarray, top_k: int = 1, threshold: float = 0.5):
        embedding = embedding / np.linalg.norm(embedding)  # normalize
        scores, indices = self.index.search(embedding.reshape(1, -1), top_k)
        return [
            FaceMatch(user_id=self.id_map[idx], score=float(score))
            for idx, score in zip(indices[0], scores[0])
            if score >= threshold
        ]

    async def insert(self, user_id: int, embedding: np.ndarray):
        # 1. Save to MySQL (as BLOB or VARBINARY(2048))
        await db.execute("UPDATE users SET embedding_blob = %s WHERE id = %s",
                         embedding.tobytes(), user_id)
        # 2. Add to Faiss index
        self.index.add(embedding.reshape(1, -1))
        self.id_map.append(user_id)
```

### Factory

```python
# infrastructure/db/factory.py
def get_vector_store() -> IFaceVectorStore:
    engine = settings.DB_ENGINE  # "postgresql" | "mysql"
    if engine == "postgresql":
        return PgVectorStore()
    elif engine == "mysql":
        return FaissVectorStore()
    raise ConfigError(f"Unsupported DB_ENGINE: {engine}")
```

### Env Config

```bash
# .env
DB_ENGINE=postgresql          # primary
# DB_ENGINE=mysql             # fallback
DB_HOST=localhost
DB_NAME=attendance
DB_USER=sas_user
DB_PASSWORD=***
```

## Consequences

### Positive
- ✅ **PostgreSQL primary:** ACID, pgvector HNSW, native cosine
- ✅ **MySQL fallback:** Mavjud sammu.uz infra (MySQL) bilan ulashish mumkin
- ✅ Code DB-agnostic — `.env` o'zgartirish bilan tanlov
- ✅ SQLAlchemy + Alembic ikkala backend'da ham ishlaydi
- ✅ Domain layer DB qaysi ekanligini bilmaydi

### Negative
- ⚠ MySQL'da Faiss in-memory — RAM ko'p (512 × 4 byte × 100K user ≈ 200MB)
- ⚠ MySQL'da restart bo'lganda Faiss index qayta yuklash kerak (1-2 sek)
- ⚠ pgvector HNSW MySQL'da yo'q → MySQL'da Faiss IndexHNSWFlat ishlatamiz
- ⚠ Ikki implementation testing — sinov vaqti 2x

### Performance Comparison

| Operation | PG+pgvector | MySQL+Faiss |
|-----------|-------------|-------------|
| Insert | ~5ms | ~10ms (DB + index) |
| Search top_k=1 (10K vectors) | ~3ms (HNSW) | ~1ms (Faiss in-RAM) |
| Search top_k=10 | ~5ms | ~2ms |
| Restart load time | 0 (always indexed) | ~2s (load Faiss from DB) |
| Cluster scaling | Easy (PG replicas) | Hard (Faiss not distributed) |

**Conclusion:** Production'da PG+pgvector tavsiya etiladi. MySQL+Faiss — fallback yoki integratsiya holatlari uchun.

## Alternatives Considered

### Qdrant (dedicated vector DB)
- ❌ Qo'shimcha service
- ❌ OPEX yuqori
- ❌ Yagona DB standartiga zid

### Milvus
- ❌ 5+ servislardan iborat (Etcd, MinIO, Pulsar)
- ❌ 1 PC uchun overkill

### Faiss only (no DB)
- ❌ Metadata uchun baribir DB kerak
- ❌ Persistence murakkab
- ❌ Transactionality yo'q

## Migration Path

Agar pgvector keyinroq yetarli bo'lmasa (>1M embedding):
1. Application read path → Qdrant'ga shift (interface o'zgarmaydi)
2. PG dan eksport → Qdrant'ga import
3. Hybrid: PG biznes data + Qdrant vector

`IFaceVectorStore` interface ushbu migration'ni **trivial** qiladi.

## References
- [pgvector docs](https://github.com/pgvector/pgvector)
- [Faiss tutorial](https://github.com/facebookresearch/faiss/wiki/Getting-started)
- ADR-005 (InsightFace 512-dim embedding)
- ADR-001 (Clean Architecture — IFaceVectorStore in adapters/)
