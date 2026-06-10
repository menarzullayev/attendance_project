# STATE — Live Project Status

**Last sync:** 2026-06-11T00:00:00Z
**Current Phase:** Phase 5 — **production delivery ready, architecture cleaned**
**Next:** University PC install + RTSP/Yii2 pilot

---

## ✅ Production delivery (2026-06-06 19:20)

### Artifacts (handoff)

| Artifact | Path | Size | Status |
|----------|------|------|--------|
| University ZIP | `dist/attendance-university-2026-06-06.zip` | 2.3 GB | ✅ 2026-06-06 22:05 |
| GPU binary | `dist/binary/attendance-server` | 2.1 GB | ✅ 2026-06-06 22:04 |
| Launcher | `./attendance` | — | ✅ |
| Config template | `config/university.env.example` | — | ✅ Relative paths |
| Guide | `README-DELIVERY.md` | — | ✅ |

### Universitetda o'rnatish

```bash
unzip attendance-university-2026-06-06.zip
cd attendance-university-2026-06-06
cp config/university.env.example .env
nano .env    # CAMERA_1_SOURCE + YII2_API_TOKEN
./attendance
curl http://localhost:8000/api/v1/health
```

### Production fixes included

| Fix | Status |
|-----|--------|
| Relative paths (`ATTENDANCE_HOME`) | ✅ PC + universitet |
| RTSP credential masking in logs | ✅ `admin:***@host` |
| FacePipeline thread-safe singleton | ✅ 1× GPU load |
| ONNX log noise suppressed | ✅ `ORT_LOGGING_LEVEL=3` |
| Enrollment progress logging | ✅ har 100 user |
| Yii2 batch sync | ✅ 2376 users fetched |
| CUDA self-contained binary | ✅ no pip at university |

### Local production smoke (2026-06-06)

```
health:           ok (production)
ai_worker:        alive
RTSP:             connected (masked logs)
CUDA:             CUDAExecutionProvider
enrollment:       1887 complete / 489 pending (batch davom etmoqda)
verify script:    OK (1887+ embeddings)
last_event_at:    2026-06-06T14:09:54Z (recognition ishlayapti)
```

---

## ✅ Phase 1 dead code removal (SAS-T-0510..0519)

- Olib tashlandi: auth/JWT stack, dead use_cases, adapters (ai/repo/storage), PgVectorStore, legacy tracker/detector, AuditMiddleware
- Deps: −7 (casbin, gunicorn, jose, bcrypt, weasyprint, openpyxl, tenacity)
- Backend prod LOC: **7,129** (−1,147)
- Tests: **61 passed**
- Archive: `scripts/archive/` (11 legacy script) — **2026-06-06 Phase 1 cleanup: butunlay o'chirildi**
- Batafsil: `docs/PHASE1_DEAD_CODE_TASKS.md`

## ✅ Repo cleanup Phase 1 (2026-06-06)

| O'chirildi | Sabab |
|------------|-------|
| `scripts/archive/` (11 fayl, ~2500 LOC) | 0 production/CI reference |
| `apps/backend/use_cases/` stub | 0 import; ADR-013 dan keyin bo'sh |
| Root `alembic/` (bo'sh papka) | Migratsiyalar `apps/backend/alembic/` da |
| `apps/backend/logs/*` | Runtime artifact source ichida |
| `dist/binary_build/`, stale deb tree, eski zip/tar | Build cache / duplicate (~2.2 GB) |
| `PROJECT_COMPLETE.md`, `PRODUCTION_READY.md`, `LOCAL_TESTING.md` | `docs/` bilan duplicate |

**Saqlangan:** `dist/binary/attendance-server`, `dist/attendance-university-2026-06-06.zip`, `data/enrollment_review/` (HR ma'lumot)
> ⚠️ Eslatma: Phase 3 da "Saqlangan: faculties API, stream (MJPEG debug), manual_override" deb yozilgan edi — bular 2026-06-11 da ham olib tashlandi.

## ✅ Repo cleanup Phase 2 (2026-06-06)

| O'zgarish | Sabab |
|-----------|-------|
| `scripts/yolo_*.py` → `pipeline/detectors/` | Production import `sys.path` hack olib tashlandi |
| `API_PREFIX`, `AI_DETECTION_SIZE` | Router va buffalo_l det_size ga ulandi |
| `pause_for_enrollment` | enrollment_worker batch/single da GPU gate |
| Domain exceptions | Faqat `DomainError` (6 ta dead subclass olib tashlandi) |
| `recommend_model`, registry `BENCHMARK_STATS` | `pipeline/model_benchmarks.py` ga ko'chirildi |
| `email-validator`, `pytest-mock`, `testcontainers` | 0 usage — pyproject dan olib tashlandi |
| `TELEGRAM_*` | `settings.py` + `internal.py` (os.getenv o'rniga) |
| `docs/ONBOARDING.md` | SQLite haqiqati (PG/Redis/Celery drift tuzatildi) |

## ✅ Repo cleanup Phase 3 (2026-06-06)

| O'zgarish | Sabab |
|-----------|-------|
| `domain/entities/camera.py`, `recognition_event.py` | Faqat unit test; runtime SQLAlchemy modellar ishlatiladi |
| `presentation/api/v1/analytics.py` | Frontend yo'q, 0 test, 0 consumer |
| `presentation/api/v1/cameras.py` | Kamera `.env` orqali; DB CRUD ishlatilmaydi |
| `pipeline/gst_grabber.py` → `scripts/gst_grabber.py` | Prod OpenCV RTSP; GStreamer faqat dev benchmark |
| `docs/STACK.md`, `docs/DEPLOY_CONFIG.md` | SQLite/binary haqiqati banner qo'shildi |

**Saqlangan:** `faculties` API (Yii2 mirror), `stream` (MJPEG debug), `manual_override`, `User` domain entity

## ✅ Phase 2 consolidation (SAS-T-0520..0529)

- Health → `ai_db` read helpers; runtime ALTER TABLE olib tashlandi
- Yii2 `visit_sync` moduli — `sync_worker` + `ai_worker` dedup
- Shadow API stub olib tashlandi; `IMasterSyncClient` olib tashlandi
- 7 stale script archive; `bootstrap_mansurbek --verify-only`
- Backend prod LOC: **7,025** (−104 Phase 2)
- Tests: **64 passed**
- Batafsil: `docs/PHASE2_DEAD_CODE_TASKS.md`

## ✅ Phase 3 schema & stub cleanup (SAS-T-0530..0539)

- `auth_users` dropped (ADR-013); `reports.py` stub olib tashlandi
- `face_byte_tracker`, `security/` stub, Yii2 org stubs olib tashlandi
- `infrastructure/metrics.py` + recognition/outbox wire
- `verify_enrollment_db` → `ai_db` helpers; `make seed` tuzatildi
- Backend prod LOC: **6,754** (−271 Phase 3)
- Tests: **64 passed**
- Batafsil: `docs/PHASE3_DEAD_CODE_TASKS.md`

## ✅ Phase 4 metrics & dead schema (SAS-T-0540..0549)

- `audit_log` dropped (ADR-014); redis noop stub olib tashlandi
- `PrometheusMiddleware` + `recognition_latency` + `active_cameras` wire
- Webhooks org event types trim; `internal.py` cleanup
- Backend prod LOC: **6,703** (−51 Phase 4, **−1,573 jami**)
- Tests: **65 passed**
- Batafsil: `docs/PHASE4_DEAD_CODE_TASKS.md`

---

## Architecture (production)

- **Single process:** FastAPI + camera + AI + sync + enrollment (asyncio)
- **2 alohida process:** kirish (:8080) + chiqish (:8081) — har biri o'z `.env` va DB bilan
- **Database:** SQLite `data/attendance.db` — yuborilgandan keyin hodisalar darhol o'chiriladi
- **Deploy:** Docker (Ubuntu 22.04 uchun) yoki systemd + binary
- **Config:** `.env` only — no rebuild on RTSP/token change
- **No Nginx, no Prometheus/Grafana, no WebSocket/MJPEG, no rate limiting**

---

## ⏳ University pilot (on-site)

- [ ] Copy ZIP to university PC (USB / internal network)
- [ ] Fill `.env` (RTSP + Yii2 token)
- [ ] First enrollment complete (~30–60 min, 2376 users)
- [ ] Real RTSP smoke test on campus network
- [ ] Visit sync to sammu.uz end-to-end
- [ ] 1-week shadow mode

---

## 🔔 Events Log

```
2026-06-11T01:00Z [INFO]  Dead code removed: infrastructure/metrics.py (prometheus), workers/frame_store.py (MJPEG buffer); mark_synced DELETE-after-sync; ADR-015 yozildi; stale tests tozalandi (110 passed)
2026-06-11T00:00Z [INFO]  Architecture cleanup: Nginx, Prometheus/Grafana, WebSocket/MJPEG, slowapi, manual_override, faculties API, internal alerts o'chirildi
2026-06-11T00:00Z [INFO]  DB cleanup logikasi o'zgartirildi: yuborilgandan keyin hodisalar darhol o'chiriladi
2026-06-11T00:00Z [INFO]  2-jarayon arxitekturasi: kirish(:8080) + chiqish(:8081) alohida process
2026-06-06T22:10Z [INFO]  Repo cleanup Phase 3 (domain entities, analytics/cameras API, gst→scripts)
2026-06-06T22:05Z [INFO]  Binary rebuilt (Phase 1+2 spec) + ZIP 2.3G for university handoff
2026-06-06T15:05Z [INFO]  Binary rebuilt (2.1G, slim spec) + ZIP 2.3G; migration 0005 applied
2026-06-06T16:00Z [INFO]  Phase 4 complete (SAS-T-0540..0549, audit_log drop, Prometheus middleware)
2026-06-06T15:30Z [INFO]  Phase 3 cleanup complete (SAS-T-0530..0539, auth_users drop, −271 LOC)
2026-06-06T15:00Z [INFO]  Phase 2 consolidation complete (SAS-T-0520..0529, visit_sync + health ai_db)
2026-06-06T14:45Z [INFO]  Phase 1 dead code removal complete (SAS-T-0510..0519, −1147 LOC)
2026-06-06T14:22Z [INFO]  Production package rebuilt (binary 19:20 + ZIP 2.4GB)
2026-06-06T14:22Z [INFO]  Relative paths hardened (ATTENDANCE_HOME auto-detect)
2026-06-06T14:22Z [INFO]  Enrollment verify OK: 1887+ embeddings, 2376 users
2026-06-06T13:58Z [INFO]  RTSP mask + FacePipeline singleton + progress logs
2026-06-06T17:47Z [INFO]  University delivery package initial build
2026-06-07T22:07:17Z [INFO]  Context compaction triggered — state preserved
2026-06-07T22:09:09Z [INFO]  Subagent 'unknown' returned: 
2026-06-07T22:12:46Z [INFO]  Subagent 'unknown' returned: 
2026-06-07T22:41:18Z [INFO]  Subagent 'unknown' returned: 
2026-06-07T22:58:21Z [INFO]  Context compaction triggered — state preserved
2026-06-07T23:00:21Z [INFO]  Subagent 'unknown' returned: 
2026-06-07T23:36:03Z [INFO]  Context compaction triggered — state preserved
2026-06-07T23:38:11Z [INFO]  Subagent 'unknown' returned: 
2026-06-08T00:06:52Z [INFO]  Context compaction triggered — state preserved
2026-06-08T00:09:07Z [INFO]  Subagent 'unknown' returned: 
```

---

## 🚀 Commands

```bash
./attendance              # start
./attendance restart      # apply .env changes
./attendance status       # health
make binary               # rebuild GPU binary (~5 min)
make package              # rebuild ZIP (~10 sec)
python scripts/verify_enrollment_db.py
```
