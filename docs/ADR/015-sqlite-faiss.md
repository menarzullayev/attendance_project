# ADR-015: SQLite + FAISS o'rniga PostgreSQL + pgvector

**Status:** APPROVED
**Sana:** 2026-06-11
**Mas'ul:** CTO
**Supersedes:** ADR-003 (PostgreSQL + pgvector)

## Context

ADR-003 da PostgreSQL + pgvector birlamchi DB sifatida tanlangan edi.
Amalda PostgreSQL hech qachon o'rnatilmadi — barcha ishlab chiqish va pilot uchun SQLite ishlatildi.

Talablar:
- 1 PC, 2 kamera, 2 alohida process
- 2,000–10,000 ishchi (sammu.uz)
- Tarmoq infratuzilmasi yo'q (university LAN)
- $0 OPEX maqsadi
- Embedding qidiruv: 512-dim float32, cosine similarity

## Decision

**SQLite** — barcha muhitlar uchun yagona DB.  
**FAISS in-process** — vector qidiruv uchun (pgvector o'rniga).  
**DB fayllar alohida:** kirish va chiqish processlari o'z `data/attendance.db` fayliga ega.

### Arxitektura

```
Process: kirish (:8080)          Process: chiqish (:8081)
  data/kirish/attendance.db        data/chiqish/attendance.db
  FAISS index (in-RAM)             FAISS index (in-RAM)
  → sammu.uz sync                  → sammu.uz sync
```

### Vector qidiruv

```python
# FAISSStore — IndexFlatIP, L2-normalized cosine similarity
index = faiss.IndexFlatIP(512)
# Numpy fallback (CI — faiss o'rnatilmagan)
sims = matrix @ query_norm
```

### DB tozalash logikasi

Hodisalar sammu.uz ga muvaffaqiyatli yuborilgandan keyin **darhol o'chiriladi**:
- `DELETE FROM sync_outbox WHERE id IN (?)`
- `DELETE FROM recognition_events WHERE id IN (event_ids)`

Maqsad: lokal DB faqat vaqtinchalik bufer, tarix emas.

## Consequences

### Positive
- ✅ $0 OPEX — qo'shimcha server yo'q
- ✅ Tarmoq overhead yo'q — faqat lokal fayl I/O
- ✅ Alembic migratsiyalar ishlaydi (SQLAlchemy agnostik)
- ✅ 2–10K user uchun FAISS <10ms qidiruv
- ✅ University PC da o'rnatish: faqat `unzip + .env + ./attendance`
- ✅ DB tozalash — disk to'lishi muammosi yo'q

### Negative
- ⚠ Horizontal scaling yo'q (1 PC uchun yetarli)
- ⚠ FAISS restart da qayta yuklash kerak (~1s, 10K user)
- ⚠ WAL mode — concurrent write limitatsiyasi (2 process yetarli)

### Performance (2,376 users, local smoke test)

| Operatsiya | Natija |
|-----------|--------|
| Enrollment (2,376 user) | ~30 min |
| FAISS search top_k=1 | <5ms |
| SQLite INSERT (recognition_event + outbox) | <2ms |
| SQLite DELETE after sync | <1ms |

## Alternatives Considered

### PostgreSQL + pgvector (ADR-003)
- ❌ Qo'shimcha server, tarmoq konfiguratsiyasi
- ❌ University IT da postgres o'rnatish talabi
- ❌ 2K user uchun overkill

### Qdrant / Milvus
- ❌ Alohida service (5+ container)
- ❌ 1 PC uchun RAM bo'lmaydi

## References

- ADR-003 (SUPERSEDED — bu ADR o'rnini oldi)
- `infrastructure/ai_db.py` — FAISSStore + SyncQueue implementatsiyasi
- `docs/STACK.md` §1.4 — FAISS, §2.1 — SQLite
