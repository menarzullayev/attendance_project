# attendance_project — To'liq Audit Hisoboti

**Sana:** 2026-06-11  
**Manzil:** `/home/nsn/Workspace/sammu/attendance_project`  
**Hajm:** 7.4 GB  

---

## 1. Loyiha Maqsadi

**Samarqand davlat universiteti (sammu.uz) uchun yuzdanish orqali davomat tizimi.**

RTSP kamera lentasidan real vaqtda kadrlarni oladi → AI (InsightFace/ArcFace) orqali yuzlarni aniqlaydi va taniydi → davomat hodisasini yozib, sammu.uz Yii2 serveriga yuboradi. Qog'ozbazali qo'lda imzo qo'yishni avtomatik, kamerabazali tizim bilan almashtiradi.

**Muammo:** Universitetda 1000–3000 talaba/o'qituvchi qo'lda davomatga imzo qo'yadi — sekin, xatoga moyil, nazorat qilib bo'lmaydi.  
**Yechim:** 1 ta kamera → pilot → 100+ kamera kampus miqyosida.

---

## 2. Arxitektura — Umumiy Ko'rinish

```
[RTSP Kamera]
     │
     ▼
[Camera Worker] ──frames──► [AI Worker]
(ThreadPoolExecutor)         (ThreadPoolExecutor)
                              │  ONNX: detect → align → recognize
                              │  BYTETrack: multi-object tracking
                              ▼
                        [recognition_events DB (SQLite)]
                              │
                              ▼
                        [SyncOutbox] ──batch── ► [sammu.uz Yii2 API]
                              │
                        [FastAPI REST API]
                         /health  /users  /attendance
                         /faculties  /stream (MJPEG)
                         /metrics (Prometheus)
                         WebSocket /events (realtime)
                              │
                        [Nginx :443] ── sas.sammu.uz
                              │
                        [Prometheus + Grafana + AlertManager]
```

**Asosiy qoidalar:**
- `domain → use_cases → adapters → infrastructure` (Clean Architecture)
- Domain hech qachon infrastructure'ni import qilmaydi
- Yagona jarayon (`--workers 1`): event bus, frame store, tracker hammasi in-process
- `$0/oy` OPEX: self-hosted, SQLite, FAISS in-process, systemd

---

## 3. Texnologiyalar Stacki (Haqiqiy, Joriy)

| Qatlam | Texnologiya | Izoh |
|--------|-------------|------|
| Framework | FastAPI 0.115.6 + uvicorn | async, OpenAPI avtomatik |
| ORM | SQLAlchemy 2.0 (async) + Alembic | migration management |
| DB | **SQLite** (aiosqlite 0.21.0) | PostgreSQL emas — 2–10K user uchun yetarli |
| Vector search | **FAISS** (in-process) | pgvector emas — tarmoq overhead yo'q |
| AI/CV | InsightFace 0.7.3 + ONNX Runtime GPU 1.20.1 | |
| Tracking | BYTETrack (to'liq implementatsiya) | supervision emas — custom kod |
| Logging | Loguru 0.7.3 (JSON) | print() TAQIQLANGAN |
| Monitoring | Prometheus 3.0 + Grafana 11.4 + AlertManager | Docker Compose |
| Deploy | systemd (asosiy) + Docker (alternativ) | |
| HTTP client | httpx 0.28.1 (async, HTTP/2) | Yii2 API uchun |
| Code quality | ruff + mypy + bandit | pre-commit hook orqali |
| Testing | pytest + factory-boy + pytest-cov | ≥80% coverage talab |
| Paketlash | PyInstaller (binary) | `dist/binary/attendance-server` (2.1GB) |

> **ADR va haqiqiy kod o'rtasidagi farq:**  
> ADR-003 PostgreSQL + pgvector tanlagan, ADR-004 FastAPI + Django Admin tanlagan, ADR-009 JWT + RBAC tanlagan.  
> Ammo scope reduction natijasida: SQLite → FAISS → Django Admin olib tashlangan → auth olib tashlangan (ADR-013, ADR-014).  
> Hujjatlar va real kod orasidagi bu farqni esda tutish kerak.

---

## 4. Kod Strukturasi

```
apps/backend/
├── config/settings.py          # Pydantic Settings (env-driven, 205 qator)
├── domain/
│   ├── entities/user.py        # User aggregate root + Role enum
│   └── exceptions/             # DomainError base
├── infrastructure/
│   ├── db/models.py            # 6 ta SQLAlchemy model (179 qator)
│   ├── ai_db.py                # SQLite3 sync + FAISS vector index (400+ qator)
│   ├── yii2/__init__.py        # Yii2 HTTP client: batch fetch + photo DL + visit POST
│   ├── yii2/visit_sync.py      # Visit form builder + HTTP push
│   ├── metrics.py              # Prometheus metrics
│   └── logging.py              # Loguru setup
├── pipeline/
│   ├── face_pipeline.py        # detect → align → recognize → 512-D embedding
│   ├── grabber.py              # RTSPGrabber, VideoFileGrabber
│   ├── bytetrack.py            # Kalman filter + IoU matching (400+ qator)
│   ├── detector_registry.py    # Dynamic: yolov11n-face / scrfd_34g_gnkps / buffalo_l
│   ├── recognition_registry.py # Dynamic: arcface_r50 / arcface_r100 / arcface_mbf
│   ├── detectors/              # YOLOv11, SCRFD implementatsiyalar
│   └── landmark_estimator.py   # 5-nuqtali yuz landmarki
├── workers/
│   ├── ai_worker.py            # Frame → detect → track → recognize → DB yozish
│   ├── camera.py               # RTSP/video olish, FPS throttle, auto-reconnect
│   ├── enrollment_worker.py    # Yii2'dan batch user sync + embedding yaratish
│   ├── event_bus.py            # In-process asyncio pub/sub
│   ├── frame_store.py          # Shared frame buffer (MJPEG stream uchun)
│   └── heartbeat.py            # AI worker health check
├── presentation/
│   ├── api/v1/                 # 8 ta router fayl
│   ├── middleware/             # SecurityHeaders + Prometheus
│   └── websocket/events.py     # WebSocket realtime stream
├── tests/
│   ├── unit/                   # 7 ta unit test fayl
│   └── integration/            # 4 ta integration test fayl
├── main.py                     # App factory + lifespan (159 qator)
└── pyproject.toml              # Dependencies
```

**Jami backend:** ~6,703 LOC (4 ta tozalash fazasidan keyin −1,573 LOC o'chirilgan)

---

## 5. Asosiy Domain Modellari

| Model | Tavsif |
|-------|--------|
| **User** | id, full_name, role (Role enum), group_id, faculty_id, photo_url, embedding (512×f32 bytes), enrollment_status |
| **RecognitionEvent** | UUID id, user_id, seen_at, camera_id, confidence, snapshot_url, status (pending→synced) |
| **SyncOutbox** | event_id, payload (JSON), status, retry_count, last_error, next_retry_at |
| **Camera** | id, name, location, rtsp_url, status, last_seen |
| **Faculty / Department / Group** | Yii2'dan ko'chirilgan tashkiliy struktura, ko'p tilli nomlar (uz/ru/en) |

**Role darajalari:** SUPER_ADMIN → ADMIN → DEAN → DEPT_HEAD → TEACHER → STUDENT → VIEWER

---

## 6. API Endpointlar

| Endpoint | Metod | Maqsad |
|----------|-------|--------|
| `/api/v1/health` | GET | Worker holati, outbox pending soni |
| `/api/v1/ready` | GET | DB accessibility |
| `/api/v1/metrics` | GET | Prometheus scrape (ichki tarmoq) |
| `/api/v1/users` | GET | Foydalanuvchilar (paginated, filter) |
| `/api/v1/users/{id}` | GET | Bitta user + enrollment holati |
| `/api/v1/users/{id}/attendance` | GET | Kunlik davomat tarixi |
| `/api/v1/attendance/today` | GET | Bugun kelganlar (distinct, first/last seen) |
| `/api/v1/attendance/events` | GET | Hodisalar logi (paginated) |
| `/api/v1/faculties` | GET | Fakultetlar |
| `/api/v1/departments` | GET | Bo'limlar |
| `/api/v1/groups` | GET | Guruhlar |
| `/api/v1/manual/presence` | POST | Qo'lda davomat belgilash |
| `/api/v1/manual/events/{id}` | DELETE | Noto'g'ri hodisani o'chirish |
| `/api/v1/internal/alerts` | POST | Alertmanager → Telegram (ichki) |
| `/stream/{camera_id}` | GET | MJPEG live stream |
| `/events` | WebSocket | Realtime recognition events |

---

## 7. Workerlar

| Worker | Texnologiya | Vazifa |
|--------|-------------|--------|
| **camera.py** | asyncio + ThreadPoolExecutor | RTSP/video'dan frame olish, FPS throttle, avtomatik qayta ulanish |
| **ai_worker.py** | asyncio + ThreadPoolExecutor | Frame → ONNX inference → BYTETrack → FAISS search → DB yozish |
| **enrollment_worker.py** | asyncio | Har 6 soatda Yii2'dan batch user sync, embedding yaratish, upsert |
| **heartbeat.py** | asyncio | AI worker muzlab qolishini aniqlash (monotonic timestamp) |

**Inter-worker aloqa:**
- `frame_queue (asyncio.Queue maxsize=50)` — Camera → AI Worker
- `event_bus (asyncio.Queue)` — AI Worker → WebSocket/SSE
- `frame_store` — AI Worker → MJPEG endpoint
- `threading.Event` — enrollment pausi/davomi

---

## 8. ADR Xulosasi (14 ta, barchasi ACCEPTED)

| # | Qaror | Holat |
|---|-------|-------|
| 001 | Monorepo + Clean Architecture | ✅ Aktiv |
| 002 | Kamerabazali production (MVP yo'q) | ✅ Aktiv |
| 003 | PostgreSQL + pgvector | ⚠️ Hujjatda bor, kod SQLite ishlatmoqda |
| 004 | FastAPI + Django Admin hybrid | ⚠️ Django Admin olib tashlangan |
| 005 | InsightFace + ArcFace (512-dim) | ✅ Aktiv |
| 006 | Yii2 microservice consumer | ✅ Aktiv |
| 007 | Event-sourcing davomat modeli | ✅ Aktiv |
| 008 | Edge PC + Master server | ✅ Aktiv |
| 009 | JWT + RBAC | ⚠️ Auth olib tashlangan (ADR-013) |
| 010 | systemd (asosiy) + Docker (alt) | ✅ Aktiv |
| 011 | Dynamic AI model selection | ✅ Aktiv |
| 012 | BYTETrack tracker | ✅ Aktiv (custom, supervision emas) |
| 013 | `auth_users` jadvalini o'chirish | ✅ Bajarildi |
| 014 | `audit_log` jadvalini o'chirish | ✅ Bajarildi |

---

## 9. Deploy Arxitekturasi

### Systemd Servislari

| Servis | Port | Maqsad |
|--------|------|--------|
| `attendance-in.service` | 8080 | Kirish eshigi (in.env) |
| `attendance-out.service` | 8081 | Chiqish eshigi (out.env) |
| `attendance-api.service` | 8080 | Umumiy API (CUDA) |
| `attendance-archive.timer` | — | Oylik arxivlash (30 kundan eski) |
| `attendance-snapshot-cleanup.timer` | — | Haftalik snapshot tozalash (7 kun) |

### Nginx (`sas.sammu.uz`)
- TLS 1.2/1.3, HSTS preload
- `/in/api/v1/*` → upstream :8080 (100 req/min)
- `/out/api/v1/*` → upstream :8081 (100 req/min)
- `/in/ws/*`, `/out/ws/*` → WebSocket (86400s timeout)
- `/metrics` → faqat ichki tarmoq (127.0.0.1 + 10.0.0.0/8)

### Monitoring
- Prometheus 3.0 (:9090) + Grafana 11.4 (:3001) + AlertManager (:9093)
- Node Exporter (sistem metrikalari)
- Telegram bot orqali ogohlantirish

### Database migratsiyalar (6 ta)
```
20260520_0001_initial_schema
20260606_0002_add_enrollment_status
20260606_0003_enrollment_failure_reason
20260606_0004_drop_auth_users
20260606_0005_drop_audit_log
20260608_0006_add_next_retry_at
```

---

## 10. Yii2 API Integratsiyasi

**Edge → Yii2 (master):**
- `GET /api/v1/users?limit=100&updated_after=...` — batch user sync
- `POST /api/v1/attendance/events/batch` — davomat hodisalarini yuborish (Idempotency-Key)

**Yii2 → Edge (webhook):**
- `user.created|updated|deleted|photo_changed` hodisalari
- HMAC-SHA256 imzo (`X-Yii2-Signature`)

**Mock server:** `localhost:9999` — 100 talaba, 10 o'qituvchi, 5 fakultet generatsiya qiladi

---

## 11. Holati va Progress

**Holat:** 🟢 PRODUCTION BINARY TAYYOR

| Faza | Vazifalar | Holat |
|------|-----------|-------|
| Phase 0 — Foundation | 24/24 | ✅ COMPLETE |
| Phase 1 — Core MVP | 68/68 | ✅ COMPLETE |
| Phase 2 — Dashboard | 15/15 | ✅ COMPLETE |
| Phase 3 — Enterprise | 14/14 | ✅ COMPLETE |
| Phase 4 — Hardening | 8/8 | ✅ COMPLETE |
| Phase 5 — Pilot Launch | 0/4 | ⏳ BLOKLANGAN |

**Jami:** 129/133 (97%) ✅

**Fasiliyat artifaktlari (2026-06-06):**
- `dist/binary/attendance-server` (2.1 GB, GPU binary)
- 1,887 foydalanuvchi ro'yxatdan o'tkazilgan + embedding yaratilgan

**Phase 5 blokeri (4 vazifa):**
1. Production config + deploy
2. Haqiqiy Yii2 API integratsiyasi
3. Haqiqiy RTSP kamera bilan test
4. 1 haftalik shadow mode (40 soat) universitetda

---

## 12. Asosiy Xavflar va Tavsiyalar

### 🔴 Yuqori priority

| Xavf | Tavsiya |
|------|---------|
| **Autentifikatsiya yo'q** — barcha endpoint ochiq | FastAPI Security (Bearer token yoki API key) qo'shish |
| **FAISS index disk'da saqlanmaydi** — har restart'da qayta quriladi | FAISS index'ni disk'ga seriallash (faiss.write_index) |
| **Yagona jarayon** — gorizontal scale qilish mumkin emas | Kelajakda Redis pub/sub + stateless workerlar |
| **SQLite bir vaqtda yozishda cheklangan** | Yuqori yuklanishda PostgreSQL ga o'tish |

### 🟡 O'rta priority

| Xavf | Tavsiya |
|------|---------|
| frame_queue to'lib ketishi — kadrlar yo'qoladi | queue depth gauge + ogohlantirish |
| Enrollment muvaffaqiyatsizligi — qayta urinishsiz | Avtomatik exponential retry |
| DB backup yo'q | Kunlik SQLite backup (rsync/S3) |
| ADR ↔ haqiqiy kod farqi | Amalga oshirilgan ADR'larni "superseded" bilan yangilash |

### 🟢 Past priority

| Kuzatish | Tavsiya |
|----------|---------|
| e2e/ papkasi bo'sh | httpx bilan e2e testlar yozish |
| Rate limiting sozlangan lekin endpoint'larga qo'llanilmagan | `@limiter.limit()` dekoratorlarini qo'shish |
| MJPEG quality/FPS hardcoded | `STREAM_QUALITY`, `STREAM_FPS` env var |

---

## 13. Muhim Konstantalar va Konfiguratsiya

```env
CAMERA_1_MODE=rtsp|file
CAMERA_1_SOURCE=rtsp://...
CAMERA_2_ENABLED=false
DETECTION_MODEL=yolov11n-face|scrfd_34g_gnkps|buffalo_l
RECOGNITION_MODEL=arcface_r50|arcface_r100|arcface_mbf
AI_DEVICE=cuda|cpu
YII2_API_BASE_URL=https://www.sammu.uz/uz/api
YII2_API_TOKEN=<SECRET>
ENROLLMENT_INTERVAL_SECONDS=21600      # 6 soat
SYNC_INTERVAL_SECONDS=60
SNAPSHOT_RETENTION_DAYS=7
DB_PATH=data/attendance.db
```

---

## 14. Loyiha Xulosa

**Bu loyiha nima?**  
Samarqand davlat universiteti uchun yuz tanish texnologiyasiga asoslangan avtomatik davomat tizimi. RTSP kamera → AI pipeline → SQLite event log → sammu.uz Yii2 API.

**Holat?**  
Production binary tayyor (2.1GB), 1887 user enrolled. Faqat haqiqiy universitetda real kamera va Yii2 integratsiyasi kutilmoqda (Phase 5).

**Kuchli tomonlari:**  
- Clean Architecture to'liq amal qilingan
- 14 ADR bilan asoslangan arxitektura qarorlari
- Keng hujjatlashtirish (PRD, CONSTITUTION, STACK, LESSONS, RUNBOOK)
- $0 OPEX — self-hosted, minimal dependencies
- Pre-commit hook'lar orqali kod sifati nazorati

**Zaif tomonlari:**  
- Autentifikatsiya yo'q (pilot uchun ataylab olib tashlangan)
- ADR hujjatlar va joriy kod orasida farq bor (PostgreSQL vs SQLite)
- Yagona jarayon — gorizontal scale qilish qiyin
- e2e testlar yo'q
