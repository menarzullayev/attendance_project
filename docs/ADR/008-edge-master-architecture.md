# ADR-008: Edge PC + Master Server Arxitekturasi

**Status:** ACCEPTED
**Sana:** 2026-05-20
**Mas'ul:** CTO + Biznes-egasi

## Context

1 PC pilot stsenariysida quyidagi tanlovlar mavjud:
1. Edge PC barcha ma'lumotlarni o'zida saqlaydi va lokal backup qiladi
2. Edge PC faqat "thin client" — har bir event sammu.uz markaziy serverga yuboriladi
3. Hybrid

Biznes ko'rsatma:
> "Backup ham Recovery ham kerakmas. Ma'lumotlar asosiy serverga uzatilib turiladi api orqali. U yerda hammasi nazoratda bo'ladi."

## Decision

**Edge PC + Master Server (sammu.uz)** arxitekturasi:
- Edge PC = **stateless capture node** (hot data only, last 30 days)
- sammu.uz Yii2 = **master archive** (long-term, authoritative)
- Asinxron **batch sync** (har 1 daqiqada)
- Idempotency-Key + retry — **0 ma'lumot yo'qotmaslik kafolati**

### Data Flow

```
[Camera] → [Edge AI] → [Edge PG (hot, 30d)] → [Sync Worker] → [sammu.uz (cold, ∞)]
                            │
                            │ (read)
                            ▼
                       [Edge Dashboard]
```

### Sync Protocol

```http
POST https://sammu.uz/api/v1/sync/batch
Authorization: Bearer <edge-jwt>
Idempotency-Key: <uuid-v4-batch-id>
X-Edge-Node-Id: pc-main-gate-001
Content-Type: application/json

[
  {
    "event_id": "550e8400-e29b-41d4-a716-446655440000",
    "user_id": 12345,
    "seen_at": "2026-05-20T09:15:23.456Z",
    "camera_id": 1,
    "confidence": 0.87,
    "snapshot_url": "https://edge.sammu.uz/snapshots/2026-05-20/abc.jpg"
  },
  ...
]

→ 200 OK
{
  "accepted": 100,
  "duplicate": 0,
  "rejected": 0
}
```

### Retry Strategy

```python
RETRY_SCHEDULE = [
    timedelta(seconds=10),    # 1st retry: 10s
    timedelta(seconds=30),
    timedelta(minutes=1),
    timedelta(minutes=5),
    timedelta(minutes=15),
    timedelta(hours=1),       # eventual delivery
]
MAX_QUEUE_SIZE = 100_000  # ~3 oy 1 PC pilot uchun yetarli
```

## Consequences

### Positive
- ✅ Single source of truth — sammu.uz (audit/compliance uchun ideal)
- ✅ Edge PC stateless — yong'in/o'g'irlik = 0 ma'lumot yo'qoladi (faqat 30 kun lokal cache)
- ✅ Edge backup keraksiz — OPEX past
- ✅ Network failure'da queue accumulates — qayta tiklangach yuboriladi
- ✅ Idempotent — duplicate'lar yo'q
- ✅ Multi-edge ready — kelajakda N ta Edge PC bir master'ga yuboradi

### Negative
- ⚠ sammu.uz API'da yangi endpoint kerak (Yii2 team uchun TODO)
- ⚠ Network haqida bog'liqlik (UPS + redundant ISP tavsiya)
- ⚠ Reports — markaziy serverdan kelishi mumkin (kechikish)

### Risks
- 🔴 Agar sammu.uz API stale/bug bo'lsa va `4xx` qaytarsa — event yo'qoladi.
  - **Mitigation:** `4xx` lar `status='failed'` ga belgilanadi va alert chiqadi (manual investigate).
- 🔴 Edge disk to'lib qolsa — queue blok bo'ladi.
  - **Mitigation:** Prometheus disk_used > 80% → alert; oldest synced events delete.

## Master API Contract (Yii2 team uchun)

### Required endpoints

```
POST /api/v1/sync/batch        — receive batch events
GET  /api/v1/users             — paginated user list (with photo URLs)
GET  /api/v1/users?since=X     — incremental sync
POST /webhooks/yii2/user (us)  — push user CRUD events
```

### Authentication
- Edge node has dedicated JWT (rotating monthly)
- HMAC signature header for webhooks (verify on edge side)

### Idempotency Spec
- `Idempotency-Key` UUID stored in master for 7 days
- Same key + same body → return cached response
- Same key + different body → 409 Conflict

## Alternatives Considered

### Streaming (gRPC bidi)
- ❌ Yii2 PHP gRPC integratsiya zaif
- ❌ Sodda HTTP retry — gRPC stream resume murakkab

### Webhook per-event
- ❌ 1000 req/min spike
- ❌ Network down → har event alohida fail
- ❌ Batch yo'q

### MQTT broker
- ❌ Qo'shimcha service (broker)
- ❌ Yii2 MQTT integratsiya kerak (kim qiladi?)
- ❌ Overkill kichik volume uchun

## Future Considerations

- **Phase C (50+ kameralar):** Markaziy serverga ko'chiriladi, edge'lar kapture-only bo'ladi
- **Multi-region:** Bir nechta universitet binosida edge'lar
- **Bulk export:** Yillik arxiv → S3 cold storage (sammu.uz tarafida)

## References
- ADR-003 (Yii2 microservice consumer)
- ADR-007 (Event sourcing)
- [Idempotency RFC draft](https://datatracker.ietf.org/doc/html/draft-ietf-httpapi-idempotency-key-header)
