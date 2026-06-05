# SPRINT 1 — Hardening & Consolidation
**Tarix:** 2026-06-06 | **Qabul qilingan:** 30-savol audit (2026-06-05)

## Maqsad
Loyihaning real universitet muhitida ishonchli ishlashi uchun 30 ta audit savolidan kelib chiqqan
arxitekturaviy qarorlarni implement qilish. Auth layer olib tashlash, sync arxitekturasini
soddalashtirish, kamera lag-ni kamaytirish, DB ishonchliligini oshirish.

---

## Epic 1 — Security & Core Stability 🔴

| ID | Sarlavha | Fayllar | Effort | Status |
|----|----------|---------|--------|--------|
| SAS-01 | JWT va Casbin RBAC ni to'liq olib tashlash | `middleware/auth.py`, `api/v1/auth.py`, barcha route'lar | 2h | ✅ DONE |
| SAS-02 | HTTP 2xx = success (JSON parse'siz) | `ai_worker.py:_push_to_sammu_now`, `sync_worker.py:_ship_one` | 5m | ✅ DONE |
| SAS-03 | Snapshot path uchun `Path.resolve()` sanitization | `ai_worker.py:_save_snapshot` | 5m | ✅ DONE |
| SAS-04 | SQLite WAL uchun `PRAGMA busy_timeout=5000` | `ai_db.py:_get_ai_conn` | 2m | ✅ DONE |
| SAS-05 | `MASTER_SYNC_ENABLED=false` bo'lsa outbox skip | `ai_db.py:insert_recognition_event` | 15m | ✅ DONE |

**Qaror asosi:** Universitetda Zero Trust + VPN + Kerio Control tarmoq himoyasi bor.
JWT/Casbin ortiqcha murakkablik. HTTP 2xx = sammu.uz muvaffaqiyat belgisi.

---

## Epic 2 — Worker Architecture & Concurrency 🟠

| ID | Sarlavha | Fayllar | Effort | Status |
|----|----------|---------|--------|--------|
| SAS-06 | `sync_worker` ni `ai_worker` asyncio loop ichiga ko'chirish | `ai_worker.py`, `main.py` | 1h | ✅ DONE |
| SAS-07 | Outbox retry cap olib tashlash (max 1h interval) | `ai_db.py:mark_failed` | 20m | ✅ DONE |
| SAS-08 | POST da `outbox_id` = `X-Idempotency-Key` header | `ai_worker.py:_push_to_sammu_now` | 10m | ✅ DONE |
| SAS-09 | Outbox batch INSERT (event burst uchun) | `ai_db.py` | 30m | ✅ DONE |
| SAS-10 | `CAP_PROP_BUFFERSIZE=1` RTSP grabber uchun | `pipeline/grabber.py` | 15m | ✅ DONE |

**Qaror asosi:**
- sync + ai bir processda → birgalikda yashaydi/o'ladi (SAS-06)
- sammu.uz 2 soat qulasa eventlar yo'qolmasin, cheksiz retry (SAS-07)
- sammu.uz duplicate eventlardan himoya (SAS-08)
- Dars boshida 200 talaba burst → batch DB insert (SAS-09)
- RTSP buffer lag 150ms→50ms (SAS-10)

---

## Epic 3 — Database, Pipeline & UX 🟡

| ID | Sarlavha | Fayllar | Effort | Status |
|----|----------|---------|--------|--------|
| SAS-11 | `sammu_user_id` NULL → `local_only=True` fallback | `ai_db.py`, `ai_worker.py` | 20m | ✅ DONE |
| SAS-12 | `DETECTION_THRESHOLD` `.env` ga o'tkazish | `config/settings.py`, `pipeline/` | 15m | ✅ DONE |
| SAS-13 | FAISS dirty flag + 5-min TTL backup refresh | `ai_db.py` | 20m | ✅ DONE |
| SAS-14 | ai_worker ni bulk enrollment vaqtida pause qilish | `ai_db.py`, `ai_worker.py` | 30m | ✅ DONE |
| SAS-15 | `enrollment_status` field + 400 quality hint | `infrastructure/db/models.py`, enrollment API | 45m | ✅ DONE |

---

## Epic 4 — DevOps, Observability & Cleanup 🟢

| ID | Sarlavha | Fayllar | Effort | Status |
|----|----------|---------|--------|--------|
| SAS-16 | `/health` da worker status + outbox count | `presentation/api/v1/health.py` | 30m | ✅ DONE |
| SAS-17 | Loguru `rotation=100MB`, `retention=30 days` | `infrastructure/logging.py` | 5m | ✅ DONE |
| SAS-18 | Snapshot lifecycle: toggle + 7-day + 10k cap | `config/settings.py`, `ai_worker.py` | 45m | ✅ DONE |
| SAS-19 | Oylik event arxivlash systemd timer | `deploy/systemd/`, `scripts/` | 1h | ✅ DONE |
| SAS-20 | Frontend Dashboard health widget (Next.js) | `apps/frontend/` | 1h | 🔲 TODO |

---

## Audit qarorlari — O'ZGARMASLAR

| Savol | Qaror |
|-------|-------|
| S-1.1 RTSP reconnect | Eksponensial backoff qolsin (MVP) |
| S-1.2 Queue overflow | maxsize=10, eski drop qolsin |
| S-2.1 Track re-entry | exists_recent_event() dedup qolsin |
| S-2.3 Anti-spoofing | Pilot uchun yo'q (MVP tradeoff) |
| S-2.4 2-kamera events | Ikkala kamera ham event yozsin |
| S-6.3 FAISS rebuild | ~0.5s — hozirgi holat yetarli |

---

## Kalkulyatsiya

| Metrika | Qiymat |
|---------|--------|
| Jami implement | 19 / 20 task |
| Qolgan | SAS-20 (frontend) |
| Taxminiy effort | ~12h |
| Kameralar | Maksimum 2 ta (kirish + chiqish) |
| Auth | Olib tashlangan (Zero Trust tarmoq himoyasi) |
