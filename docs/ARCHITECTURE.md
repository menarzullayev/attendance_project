# Arxitektura (Architecture Document)
## Sammu Attendance System (Attendance) v2.0

> **UPDATED 2026-06-11:** Nginx, Prometheus/Grafana, WebSocket/MJPEG, rate limiting, manual override, faculties API removed.

**Versiya:** 2.0
**Sana:** 2026-06-08
**Status:** APPROVED

---

## 1. Konteks (C4 Model — Level 1)

```
┌─────────────────────────────────────────────────────────────────┐
│                        UNIVERSITY ECOSYSTEM                      │
│                                                                   │
│  ┌──────────────────┐                  ┌─────────────────────┐  │
│  │  TALABA          │                  │  ADMIN / DEAN       │  │
│  │  O'QITUVCHI      │                  │  (web browser)      │  │
│  │  (kamera oldida) │                  └──────────┬──────────┘  │
│  └────────┬─────────┘                              │             │
│           │ yuzini ko'rsatadi                      │ HTTP         │
│           ▼                                         ▼             │
│  ┌──────────────────────────────────────────────────────────┐ │
│  │                  SAMMU ATTENDANCE SYSTEM                   │ │
│  │                  (bizning loyiha — Edge PC)                │ │
│  └──────────────────────────────────────────────────────────┘ │
│           ▲                                         │              │
│           │ webhook (yangi user)                    │ batch sync   │
│           │                                         ▼              │
│  ┌──────────────────────────────────────────────────────────┐ │
│  │                  SAMMU.UZ (Yii2 PHP — mavjud)              │ │
│  │   - Users, Photos                                          │ │
│  │   - Faculties, Departments, Groups                         │ │
│  │   - Long-term attendance archive                           │ │
│  └──────────────────────────────────────────────────────────┘ │
└─────────────────────────────────────────────────────────────────┘
```

---

## 2. Containers (C4 Level 2)

**Hozirgi arxitektura: single-process FastAPI.**
No Celery. No Redis. No Django Admin. No Next.js. No Nginx.

```
┌───────────────────────────────────────────────────────────────────────┐
│  EDGE PC (Ubuntu 22.04+, RTX 3060+, 32GB RAM, 1TB NVMe)               │
│                                                                        │
│  ┌──────────────────────────────────────────────────────────────┐    │
│  │ FastAPI (single process, uvicorn, :8080)                      │    │
│  │                                                                │    │
│  │  HTTP endpoints:   /api/v1/*                                  │    │
│  │                                                                │    │
│  │  Asyncio background tasks (same process):                     │    │
│  │    ├─ camera_loop() × 2     ← RTSP/video frame grab          │    │
│  │    ├─ ai_worker_loop()      ← GPU inference (ThreadPool)      │    │
│  │    └─ enrollment_worker_loop() ← Yii2 user sync              │    │
│  │                                                                │    │
│  │  In-process event bus (workers/event_bus.py)                 │    │
│  │    camera_loop → frame_queue → ai_worker → event_bus         │    │
│  └──────────────────────────────┬─────────────────────────────┘    │
│                                  │                                     │
│               ┌──────────────────┼────────────────┐                   │
│               ▼                  ▼                 ▼                   │
│  ┌──────────────────┐  ┌──────────────────┐  ┌──────────────────┐   │
│  │  SQLite          │  │  InsightFace      │  │  Local FS        │   │
│  │  data/attendance │  │  + ONNX CUDA      │  │  /var/storage/   │   │
│  │  .db (aiosqlite) │  │  (GPU thread)     │  │  snapshots/      │   │
│  └──────────────────┘  └──────────────────┘  └──────────────────┘   │
│                                                                        │
│  ┌──────────────────────────────────────────────────────────────┐    │
│  │ RTSP Cameras (1-2 ta hozircha)                               │    │
│  │  Camera 1: kirish (entry)                                    │    │
│  │  Camera 2: chiqish (exit, optional)                          │    │
│  └──────────────────────────────────────────────────────────────┘    │
└────────────────────────────────────────────────────────────────────────┘
                                │
                                │ HTTPS (Yii2 HTTP Client)
                                ▼
                   ┌─────────────────────────┐
                   │  sammu.uz (Yii2 PHP)    │
                   │  - Users API            │
                   │  - Photos               │
                   │  - Attendance archive   │
                   │  - Webhook publisher    │
                   └─────────────────────────┘
```

---

## 3. Backend Clean Architecture Layers

```
┌──────────────────────────────────────────────────────────────────┐
│                    PRESENTATION LAYER                              │
│  ┌────────────────────────────────────────────────────────────┐ │
│  │  FastAPI routers, middleware                               │ │
│  │  - DTOs (request/response Pydantic)                        │ │
│  │  - Security headers middleware                             │ │
│  └────────────────────────────────────────────────────────────┘ │
│                            │ calls                                  │
│                            ▼                                        │
├──────────────────────────────────────────────────────────────────┤
│                    USE CASES (Application Layer)                   │
│  ┌────────────────────────────────────────────────────────────┐ │
│  │  Orchestration, business rules, transactions              │ │
│  │  - RecognizeFaceUseCase                                    │ │
│  │  - SyncUserFromYii2UseCase                                 │ │
│  │  - ShipEventsToMasterUseCase                               │ │
│  │  - GenerateReportUseCase                                   │ │
│  │                                                              │ │
│  │  Depends on: interfaces from adapters/                     │ │
│  └────────────────────────────────────────────────────────────┘ │
│                            │ depends                                │
│                            ▼                                        │
├──────────────────────────────────────────────────────────────────┤
│                    DOMAIN LAYER (Pure)                             │
│  ┌────────────────────────────────────────────────────────────┐ │
│  │  Entities + Value Objects + Domain Events                  │ │
│  │  - User, RecognitionEvent                                  │ │
│  │  - Embedding (VO), FaceMatch (VO), Confidence (VO)         │ │
│  │  - DomainException hierarchy                               │ │
│  │                                                              │ │
│  │  ⚠ NO I/O, NO frameworks, NO infrastructure imports        │ │
│  └────────────────────────────────────────────────────────────┘ │
│                            ▲ implements                             │
├──────────────────────────────────────────────────────────────────┤
│                    ADAPTERS (Ports / Interfaces)                   │
│  ┌────────────────────────────────────────────────────────────┐ │
│  │  Abstract interfaces (ABCs) — what use cases need          │ │
│  │  - IUserRepository, IEventRepository                        │ │
│  │  - IFaceDetector, IFaceRecognizer, IVectorStore             │ │
│  │  - IYii2Client                                              │ │
│  └────────────────────────────────────────────────────────────┘ │
│                            ▲ implements (concrete)                  │
├──────────────────────────────────────────────────────────────────┤
│                    INFRASTRUCTURE LAYER                            │
│  ┌────────────────────────────────────────────────────────────┐ │
│  │  Concrete implementations:                                 │ │
│  │  - ai_db.py (SQLite direct queries, aiosqlite)             │ │
│  │  - FaissVectorStore (in-process FAISS index)               │ │
│  │  - InsightFace pipeline (ONNX CUDA)                        │ │
│  │  - Yii2HttpClient (httpx sync)                             │ │
│  └────────────────────────────────────────────────────────────┘ │
└──────────────────────────────────────────────────────────────────┘

DEPENDENCY RULE (Robert C. Martin):
  Infrastructure → Adapters → Use Cases → Domain
  Domain HEČ QAČON tashqi qatlamlarni import qilmaydi
```

---

## 4. Data Flow Diagrammalari

### 4.1 Face Recognition Flow

```
RTSP Stream (yoki video fayl dev'da)
        │
        ▼
┌───────────────────┐
│ camera_loop()     │ ← asyncio task
│ grabber.py        │   OpenCV RTSP/file
└────────┬──────────┘
         │ numpy array → frame_queue (asyncio.Queue)
         ▼
┌───────────────────┐
│ ai_worker_loop()  │ ← asyncio task
│ ThreadPoolExecutor│   GPU ops in thread
│  (concurrency=1)  │
└────────┬──────────┘
         │ _process_frame()
         ▼
┌───────────────────┐
│ InsightFace       │ ← RetinaFace detect (~3ms GPU)
│ RetinaFace        │
└────────┬──────────┘
         │ List[FaceBoundingBox]
         ▼
┌───────────────────┐
│ BYTETracker       │ ← assign tracking IDs
│ (Kalman filter)   │   skip already-known tracks
└────────┬──────────┘
         │ List[(face, track_id)]
         ▼
┌───────────────────┐
│ ArcFace           │ ← embedding (~5ms GPU)
│ recognition       │   only for NEW track_ids
└────────┬──────────┘
         │ np.array[512] (float32)
         ▼
┌───────────────────┐
│ FAISS             │ ← cosine similarity
│ in-process index  │   threshold > 0.5
│ top_k = 1         │
└────────┬──────────┘
         │ user_id + confidence
         ▼
┌───────────────────┐
│ ai_db.py          │ ← dedupe (10s window)
│ INSERT event      │   snapshot save
│ outbox entry      │
└────────┬──────────┘
         │ event dict
         ▼
┌───────────────────┐
│ event_bus.publish │
│ (asyncio Queue)   │
└───────────────────┘
```

### 4.2 Outbound Sync Flow (Edge → Master)

```
recognition_events (outbox, status='pending')
        │
        │ polled every SYNC_INTERVAL_SECONDS
        ▼
┌────────────────────────────────┐
│ ai_worker → _push_to_sammu_now │
│  1. SELECT * WHERE             │
│     status='pending'           │
│  2. Build form payload          │
│     (via yii2/visit_sync.py)   │
│  3. POST to Yii2 API           │
│     visit-api endpoint         │
│     X-Idempotency-Key: uuid    │
│  4. On 2xx: DELETE event       │  ← local record removed after sync
│  5. On 5xx: status='failed'    │
└────────────────────────────────┘

Note: recognition_events are DELETED immediately after successful sync.
      /attendance/events only returns pending (not-yet-synced) events.
```

### 4.3 Webhook Sync (Master → Edge)

```
Yii2 admin creates/updates user
        │
        ▼
┌────────────────────┐
│ Yii2 webhook       │
│ POST /api/v1/      │
│    webhooks/yii2/  │
│    user            │
│ HMAC-SHA256 sig    │
└────────┬───────────┘
         │
         ▼
┌────────────────────┐
│ FastAPI handler    │
│  - verify HMAC     │
│  - asyncio task    │
│  - return 202      │
└────────┬───────────┘
         │
         ▼
┌────────────────────┐
│ enrollment_worker  │
│  SyncUserUseCase   │
│  1. fetch user     │
│  2. download photo │
│  3. detect face    │
│  4. ArcFace embed  │
│  5. UPSERT users   │
│  6. UPSERT FAISS   │
└────────────────────┘
```

---

## 5. Database ER Diagram (Simplified)

```
                         ┌──────────────────────────┐
                         │        users             │
                         │  (Yii2 mirror)            │
                         │  id PK (Yii2 ID)          │
                         │  group_id INT (nullable)  │
                         │  role ENUM                │
                         │  embedding VECTOR(512)    │ ← FAISS index
                         │  photo_url TEXT           │
                         │  synced_at TIMESTAMP      │
                         └──────────┬───────────────┘
                                    │1
                                    │∞
                         ┌──────────────────────────┐
                         │  recognition_events       │
                         │  id UUID PK               │
                         │  user_id FK               │
                         │  seen_at TIMESTAMP        │
                         │  camera_id INT            │
                         │  confidence FLOAT         │
                         │  snapshot_url TEXT        │
                         │  status ENUM              │
                         │  synced_at TIMESTAMP      │
                         └──────────────────────────┘

Boshqa jadvallar:
  - sync_outbox  (pending events to ship to Yii2)

Note: faculties/departments/groups jadvallar yo'q — bu ma'lumotlar
      faqat sammu.uz (Yii2) tomonida saqlanadi.
```

---

## 6. Deployment Topology

### 6.1 Bugun (1 PC, SystemD)

```
┌─────────────────────────────────────────────────┐
│  Edge PC                                          │
│   - Ubuntu 22.04 LTS (Docker orqali)             │
│   - RTX 3060 12GB + CUDA 12.4                     │
│   - 32GB RAM, 1TB NVMe                            │
│                                                    │
│   systemd services:                                │
│    ├─ attendance-api.service    (:8080 FastAPI)   │
│    └─ attendance-worker.service (:8081 workers)   │
└─────────────────────────────────────────────────┘

Deploy: make deploy MODE=systemd
Binary: dist/binary/ (PyInstaller → standalone)
Config: /etc/attendance/.env
Logs:   /var/log/attendance/
```

### 6.2 Kelajak (Scaled)

```
┌────────────────────────┐       ┌────────────────────────┐
│  Edge PC #1            │       │  Edge PC #N            │
│  (asosiy darvoza)       │  ...  │  (sport zal, kutubxona)│
│   - FastAPI + workers   │       │   - FastAPI + workers   │
│   - 2-5 kameralar each  │       │                         │
└──────────┬─────────────┘       └──────────┬─────────────┘
            │ HTTPS                           │ HTTPS
            └────────────────┬───────────────┘
                              ▼
                       sammu.uz (Yii2)
                       Central archive
```

---

## 7. Security Architecture

```
┌────────────────────────────────────────────────────────┐
│ LAYER 1: Network                                         │
│  - Firewall: portlar faqat ichki tarmoqqa ochiq          │
│  - Internal services not exposed externally              │
├────────────────────────────────────────────────────────┤
│ LAYER 2: Application                                      │
│  - HMAC-SHA256 webhook verification                      │
│  - CORS strict whitelist                                  │
│  - Security headers (X-Frame-Options, CSP, etc.)         │
│  - Input validation (Pydantic)                            │
├────────────────────────────────────────────────────────┤
│ LAYER 3: Data                                              │
│  - Encrypted SQLite volume (LUKS on /var/storage)        │
│  - AES-256-GCM face embeddings                           │
│  - PII anonymized in logs                                 │
├────────────────────────────────────────────────────────┤
│ LAYER 4: Audit                                             │
│  - Loguru JSON logs (90 days rotation)                   │
│  - Biometric consent records                              │
└────────────────────────────────────────────────────────┘
```

---

## 8. Observability Architecture

```
┌──────────────────────────────────────────────────────────┐
│  FastAPI (single process)                                  │
│   - Loguru JSON → /var/log/attendance/                    │
│   - /health, /ready endpoints                             │
└──────────────────────────────────────────────────────────┘

Logs:
  Loguru → /var/log/attendance/app_YYYY-MM-DD.log (JSON, rotated)
         → /var/log/attendance/errors_YYYY-MM-DD.log (90 days)
```

---

## 9. Domain Model (DDD)

### 9.1 Aggregate Roots
- **User** (Aggregate Root)
  - has-many: RecognitionEvent
  - has-one: Embedding (FAISS vector)

### 9.2 Value Objects
- `Embedding(np.ndarray[512])` — immutable
- `Confidence(float 0..1)` — validated
- `FaceMatch(user_id, confidence)`
- `BoundingBox(x, y, w, h)`

### 9.3 Domain Events (in-process, via event_bus.py)
- `FaceRecognized(user_id, camera_id, timestamp, confidence)`
- `UserSyncedFromYii2(user_id, action)`
- `EventShippedToMaster(event_id)`

### 9.4 Background Workers
- `camera_loop()` — RTSP/video frame capture → frame_queue
- `ai_worker_loop()` — GPU inference (ThreadPoolExecutor) → event_bus
- `enrollment_worker_loop()` — Yii2 user/photo sync → FAISS update

---

## 10. API Endpoints

| Method | Path | Description |
|--------|------|-------------|
| GET | `/health` | Liveness probe |
| GET | `/ready` | Readiness probe (DB + FAISS) |
| GET | `/api/v1/users` | Ro'yxatdagi foydalanuvchilar |
| GET | `/api/v1/users/{id}` | Bitta foydalanuvchi |
| GET | `/api/v1/attendance/events` | Pending (not-yet-synced) recognition events |
| POST | `/api/v1/webhooks/yii2/user` | Yii2 webhook (HMAC verified) |

---

## 11. Failure Modes va Recovery

| Failure | Symptom | Detection | Recovery |
|---------|---------|-----------|----------|
| Kamera disconnect | RTSP timeout | Health check | systemd restart + Telegram alert |
| GPU OOM | CUDA error | Loguru ERROR | Worker auto-restart, fallback CPU |
| SQLite corrupted | DB error | Health check fails | restore from backup |
| sammu.uz API down | Sync 5xx | Log ERROR | Outbox accumulates, exp backoff |
| Disk full | Write errors | Log WARNING | Auto-cleanup + alert |
| OOM kernel | Service killed | journalctl | systemd auto-restart |
| Power outage | Total down | Heartbeat lost | UPS recommended; cold restart |

---

## 12. Capacity Planning

### Bugun (Pilot)
- 1-2 kamera × 30 FPS × 8 soat = 864,000 frame/day per cam
- ~500 unique recognitions/day (1-smena talabalari)
- ~50 snapshot/day × 200KB = 10MB/day → 300MB/oy
- SQLite DB: vaqtinchalik (sync qilingandan keyin o'chiriladi)
- RAM: 4-8GB (FastAPI + GPU model)

### Phase B (5 kamera)
- 5 × 864K = 4.3M frame/day
- ~5000 recognitions/day
- ~500MB snapshots/day → 15GB/oy
- RAM: ~16GB

### Phase C (50+ kamera)
- Markaziy serverga ko'chiriladi
- Edge PC'lar faqat capture + send
- K8s deployment

---

## 13. Performance Benchmarks (Maqsadli)

| Operation | Target | Stack |
|-----------|--------|-------|
| RTSP frame decode | < 5ms | OpenCV NVDEC |
| Face detection (RetinaFace) | < 10ms | ONNX CUDA |
| Face embedding (ArcFace) | < 10ms | ONNX CUDA |
| FAISS cosine search (10K vectors) | < 2ms | in-process |
| API endpoint /attendance/events | < 200ms (p95) | SQLite |
| Outbound sync batch | < 2s | HTTPS |

---

**Diagrammalar yangilanish chastotasi:** har major version (semantic versioning).
**Sxema source-of-truth:** ushbu hujjat + ADRs (Architecture Decision Records).
