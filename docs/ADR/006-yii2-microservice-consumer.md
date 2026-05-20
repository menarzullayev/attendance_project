# ADR-006: sammu.uz Yii2 Microservice Consumer Pattern

**Status:** ACCEPTED
**Sana:** 2026-05-20

## Context

Universitet allaqachon `sammu.uz` Yii2 backend bilan ishlaydi. Davomat tizimi:
- Alohida microservice (Python/AI)
- Yagona auth/users — sammu.uz
- Yagona arxiv — sammu.uz

## Decision

**Microservice + API Consumer Pattern:**
- sammu.uz Yii2 = **Master** (source of truth)
- Bizning service = **Edge consumer + edge processor**
- Yo'nalish: `Yii2 → API → Attendance Service` (users), `Attendance → API → Yii2` (events)

### Sync strategiyasi (Hybrid)
1. **Initial bulk** (deploy paytida) — bir marta to'liq import
2. **Webhook real-time** — Yii2 user CRUD'da push
3. **Daily reconciliation** — har kun 03:00 to'liq sync (drift correction)

### Adapter Pattern
Yii2 API formati `yii2_mapper.yaml` orqali config'lanadi → kod o'zgarmaydi.

## Consequences

### Positive
- ✅ Unified Source standart bajariladi (PRD §2)
- ✅ Talaba/o'qituvchi ma'lumotlari bitta joyda (Yii2)
- ✅ Bizning service stateless (sammu.uz arxivda hammasi)
- ✅ Config-driven (Yii2 field nomi o'zgarsa, mapper edit)

### Negative
- ⚠ Yii2 API yozilishi bizning timing'ga bog'liq
- ⚠ Webhook integratsiya Yii2 team uchun ish (YII2_API_CONTRACT.md)
- ⚠ Network failure → degraded mode (cache'da ishlaymiz, queue'da yig'amiz)

### Network failure handling
- Read (Yii2'dan user fetch): Redis cache (24h TTL fallback)
- Write (events → Yii2): outbound queue (exp backoff retry)

## Alternatives Considered

### Standalone (mustaqil DB)
- ❌ Talaba ma'lumotlari ikki joyda
- ❌ Unified Source standartga zid
- ❌ Duplicate maintenance

### Monolith (Yii2 ichida)
- ❌ PHP'da AI zaif (Q4 qaroriga zid)
- ❌ Real-time WebSocket Yii2'da qiyin
- ❌ Celery PHP equivalent zaif

### Shared DB
- ❌ Anti-pattern (ikki sistem bir DB'ni buzishi mumkin)
- ❌ Schema migrations ziddiyatda

## References
- YII2_API_CONTRACT.md
- ADR-008 (Edge → Master)
- PRD §3
