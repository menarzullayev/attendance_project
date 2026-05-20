# ADR-007: Event-Sourcing Davomat Modeli

**Status:** ACCEPTED
**Sana:** 2026-05-20
**Mas'ul:** CTO + Biznes-egasi

## Context

Davomat tizimida "kim, qachon, qayerda" ma'lumotlarini saqlashning bir necha yondashuvlari bor:
1. Aggregated daily status (PRESENT/ABSENT/LATE) — sodda lekin yo'qotuvchi
2. Entry/Exit pairing — murakkab, exit yo'q (1 kamera frontdan)
3. Raw event log (Event Sourcing) — har ko'rinish alohida event

Biznes talab:
> "Kamerada odam ko'rinsa bo'ldi, uni bazadagi odamlar bilan solishtirib kim ekanligini aniqlab kamerada qaysi vaqtda ko'ringanini bazaga yozib qo'ysa bo'ldi. Kuniga 10 marta ko'rinsa 10 tasini ham yozib qo'yaverish kerak."

Texnik konteks:
- 1 kamera, frontdan tomosha qiladi (chiqishni ko'rmaydi)
- Talaba 1-smena ertalab kiradi
- Late/absent qoidalari hozir kerak emas

## Decision

**Event Sourcing pattern** qabul qilindi. Har kamera tanish — alohida immutable event sifatida `recognition_events` jadvaliga yoziladi. Hech qanday derived state (PRESENT/ABSENT) saqlanmaydi.

### Schema

```sql
CREATE TABLE recognition_events (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id INT REFERENCES users(id),
    full_name TEXT,           -- snapshot (Yii2 sync drift'ga chidamli)
    role recognition_role,
    seen_at TIMESTAMP NOT NULL,
    camera_id INT REFERENCES cameras(id),
    confidence FLOAT NOT NULL CHECK (confidence BETWEEN 0 AND 1),
    snapshot_url TEXT,
    embedding_id UUID,
    status sync_status DEFAULT 'pending',
    synced_at TIMESTAMP
) PARTITION BY RANGE (seen_at);

-- Daily partitions (avto-yaratiladi)
CREATE TABLE recognition_events_2026_05_20 PARTITION OF recognition_events
    FOR VALUES FROM ('2026-05-20') TO ('2026-05-21');

CREATE INDEX idx_re_user_seen ON recognition_events (user_id, seen_at DESC);
```

### Derived queries

"Bugun kim keldi?":
```sql
SELECT user_id, MIN(seen_at) as first_seen
FROM recognition_events
WHERE seen_at >= CURRENT_DATE
GROUP BY user_id;
```

"X kishi shu hafta nechta kun keldi?":
```sql
SELECT COUNT(DISTINCT DATE(seen_at))
FROM recognition_events
WHERE user_id = $1
  AND seen_at >= DATE_TRUNC('week', NOW());
```

## Consequences

### Positive
- ✅ Sodda yozish (insert-only, no updates)
- ✅ To'liq audit trail (kim, qachon, qayerda, qancha aniq)
- ✅ Kelajakda istalgan rule (late/absent/duration) raw event'lar ustidan hisoblanadi
- ✅ Time-travel — istalgan kunga "qaytib" hisoblash mumkin
- ✅ Partitioning — yillarcha ma'lumot tezligi pasaymaydi
- ✅ Idempotency — duplicate detection oson (deduplication window 10s)

### Negative
- ⚠ DB hajmi tez o'sadi (kuniga ~500-5000 event × N kamera)
- ⚠ Aggregation query'lar uchun materialized view kerak
- ⚠ "Did X attend today?" — query (CACHE bilan yopiladi)

### Mitigations
- Daily partitioning + 30 kun keyin Edge PC'dan tozalash (sammu.uz arxiv'da qoladi)
- Materialized view `mv_daily_presence` (refresh every 5 min)
- Redis cache TTL 30s

## Alternatives Considered

### Aggregated daily status
- ❌ Har talaba uchun 1 row/kun
- ❌ Auditability past
- ❌ Kelajakda rule o'zgartirish — ma'lumot qayta hisoblanmaydi
- ❌ Biznes talab raw event'larni so'raydi

### Entry/Exit pairing
- ❌ 1 kamera frontdan tomosha qiladi
- ❌ Exit eventi yo'q
- ❌ Murakkab session state machine kerak bo'ladi

### Hybrid (raw + aggregate)
- ⚠ Ikki manba — sinxronlash murakkab
- ⚠ Hozircha keraksiz, kelajakda mat-view yetarli

## Implementation Notes

```python
# domain/entities/recognition_event.py
@dataclass(frozen=True)  # immutable!
class RecognitionEvent:
    id: UUID
    user_id: int
    seen_at: datetime
    camera_id: int
    confidence: Confidence  # VO
    snapshot_url: str
    embedding_id: UUID

    def is_low_confidence(self) -> bool:
        return self.confidence.value < 0.6
```

```python
# use_cases/recognize_face.py
class RecognizeFaceUseCase:
    async def execute(self, frame: np.ndarray, camera_id: int):
        faces = await self.detector.detect(frame)
        for face in faces:
            embedding = await self.recognizer.embed(face)
            match = await self.vector_store.search(embedding, top_k=1, threshold=0.5)
            if match is None:
                continue

            # Deduplication window — same user within 10 sec → skip
            if await self.event_repo.exists_recent(match.user_id, camera_id, seconds=10):
                continue

            event = RecognitionEvent(
                id=uuid4(),
                user_id=match.user_id,
                seen_at=datetime.utcnow(),
                camera_id=camera_id,
                confidence=Confidence(match.score),
                snapshot_url=await self.storage.save_snapshot(frame),
                embedding_id=match.embedding_id,
            )
            await self.event_repo.append(event)
            await self.pubsub.publish("attendance.events", event)
```

## References
- Martin Fowler, "Event Sourcing" pattern
- [PostgreSQL partitioning docs](https://www.postgresql.org/docs/current/ddl-partitioning.html)
- ADR-006 (Yii2 consumer)
- ADR-008 (Edge → Master sync)
