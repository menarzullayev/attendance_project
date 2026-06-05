# Arxitektura (Architecture Document)
## Sammu Attendance System (Attendance) v1.0

**Versiya:** 1.0
**Sana:** 2026-05-20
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
│           │ yuzini ko'rsatadi                      │ HTTPS        │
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

```
┌───────────────────────────────────────────────────────────────────────────┐
│  EDGE PC (Ubuntu 24.04, RTX 3060+, 32GB RAM, 1TB NVMe)                     │
│                                                                              │
│  ┌─────────────────────────────────────────────────────────────────────┐ │
│  │ NGINX (reverse proxy, TLS termination)                                 │ │
│  │   :80 → redirect to :443                                                │ │
│  │   :443 → app routing                                                    │ │
│  └────┬────────────┬─────────────────┬────────────────┬─────────────────┘ │
│       │            │                  │                 │                   │
│       ▼            ▼                  ▼                 ▼                   │
│   /api/v1/    /admin/            /ws/events        /  (frontend)            │
│       │            │                  │                 │                   │
│  ┌────▼─────┐ ┌────▼─────┐    ┌──────▼─────┐    ┌──────▼──────┐          │
│  │ FastAPI  │ │ Django   │    │ WebSocket  │    │  Next.js 15 │          │
│  │ :8000    │ │ Admin    │    │ /sse/      │    │  :3000      │          │
│  │          │ │ :8001    │    │ /poll/     │    │  (SSR/RSC)  │          │
│  └────┬─────┘ └────┬─────┘    └──────┬─────┘    └─────────────┘          │
│       │            │                  │                                      │
│       └────────────┼──────────────────┘                                      │
│                    │                                                          │
│       ┌────────────┼──────────────────┐                                      │
│       ▼            ▼                  ▼                                      │
│  ┌─────────┐ ┌────────────┐    ┌──────────────┐                            │
│  │ Redis 7 │ │ PostgreSQL │    │ Local FS     │                            │
│  │ :6379   │ │ 16 +       │    │ /var/storage │                            │
│  │ - cache │ │ pgvector   │    │  /attendance/       │                            │
│  │ - queue │ │ :5432      │    │              │                            │
│  │ - pubsub│ │            │    │              │                            │
│  └────┬────┘ └────┬───────┘    └──────────────┘                            │
│       │           │                                                          │
│       │           │  (workers subscribe Redis, read/write PG)                │
│       │           │                                                          │
│  ┌────▼───────────▼──────────────────────────────────────┐                │
│  │ Celery Workers (multi-queue)                            │                │
│  │  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐ │                │
│  │  │ worker-ai-gpu│  │ worker-sync  │  │ celery beat  │ │                │
│  │  │ concurrency=1│  │ concurrency  │  │ (cron)       │ │                │
│  │  │ uses GPU     │  │ =10 (I/O)    │  │              │ │                │
│  │  └──────┬───────┘  └──────┬───────┘  └──────────────┘ │                │
│  └─────────┼─────────────────┼───────────────────────────┘                │
│            │                 │                                              │
│            ▼                 ▼                                              │
│  ┌──────────────────┐   ┌─────────────────────────────────────┐           │
│  │ InsightFace      │   │ Yii2 HTTP Client                     │           │
│  │ + ONNX CUDA      │   │ + Outbound Sync Worker               │           │
│  │ + OpenCV NVDEC   │   │                                      │           │
│  └────────┬─────────┘   └──────────┬──────────────────────────┘           │
│           │                          │ HTTPS                                │
│           ▼                          │                                      │
│  ┌──────────────────┐                │                                      │
│  │ RTSP Camera      │                │                                      │
│  │ (1 ta hozircha)  │                │                                      │
│  └──────────────────┘                │                                      │
└──────────────────────────────────────┼──────────────────────────────────────┘
                                       │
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
│  │  FastAPI routers, WebSocket, middleware                    │ │
│  │  - DTOs (request/response Pydantic)                        │ │
│  │  - Auth middleware                                          │ │
│  │  - Rate limit middleware                                   │ │
│  │  - Logging middleware                                       │ │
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
│  │  - User, RecognitionEvent, Camera                          │ │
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
│  │  - IStorageBackend, INotificationChannel                    │ │
│  │  - IYii2Client, IMasterSyncClient                           │ │
│  └────────────────────────────────────────────────────────────┘ │
│                            ▲ implements (concrete)                  │
├──────────────────────────────────────────────────────────────────┤
│                    INFRASTRUCTURE LAYER                            │
│  ┌────────────────────────────────────────────────────────────┐ │
│  │  Concrete implementations:                                 │ │
│  │  - SQLAlchemyUserRepository (PG/MySQL)                     │ │
│  │  - PgVectorStore / FaissVectorStore                        │ │
│  │  - InsightFaceDetector                                     │ │
│  │  - LocalFSStorage / MinIOStorage                           │ │
│  │  - RedisCache, RedisPubSub                                 │ │
│  │  - Yii2HttpClient (httpx async)                            │ │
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
RTSP Stream (30 FPS, H.264)
        │
        ▼
┌───────────────────┐
│ OpenCV NVDEC      │ ← GPU decode
│ frame_grabber.py  │
└────────┬──────────┘
         │ numpy array (frame)
         ▼
┌───────────────────┐
│ InsightFace       │
│ RetinaFace        │ ← detect faces (~3ms GPU)
│ detection         │
└────────┬──────────┘
         │ List[FaceBoundingBox]
         ▼
┌───────────────────┐
│ Tracker (BYTETrack│ ← assign tracking IDs
│ or SORT)          │   skip already-known
└────────┬──────────┘
         │ List[(face, tracking_id)]
         ▼
┌───────────────────┐
│ ArcFace           │ ← embedding (~5ms GPU)
│ recognition       │   only for NEW tracking_ids
└────────┬──────────┘
         │ np.array[512] (float32)
         ▼
┌───────────────────┐
│ pgvector          │ ← cosine similarity
│ HNSW search       │   threshold > 0.5
│ top_k = 1         │
└────────┬──────────┘
         │ user_id + confidence
         ▼
┌───────────────────┐
│ Use Case:         │
│ RecognizeFace     │
│  - validate       │
│  - dedupe (10s)   │
│  - save snapshot  │
└────────┬──────────┘
         │
         ▼
┌───────────────────┐       ┌────────────────────┐
│ PostgreSQL        │       │ Redis Pub/Sub      │
│ INSERT event      │──────▶│ channel:           │
└───────────────────┘       │ attendance.events  │
                            └──────────┬─────────┘
                                       │
                            ┌──────────▼─────────┐
                            │ WebSocket          │
                            │ broadcast to dash  │
                            └────────────────────┘
```

### 4.2 Outbound Sync Flow (Edge → Master)

```
recognition_events table
        │
        │ trigger: status='pending'
        ▼
┌────────────────────┐
│ Celery beat        │
│ every 1 min        │
│ schedule           │
└────────┬───────────┘
         │
         ▼
┌────────────────────────────────┐
│ ShipEventsToMaster task        │
│  1. SELECT * WHERE             │
│     status='pending'           │
│     LIMIT 100                  │
│  2. Build batch payload         │
│  3. POST /api/v1/sync/batch     │
│     to sammu.uz                 │
│     Headers:                    │
│       Idempotency-Key: uuid     │
│       X-Edge-Node-Id: pc-001    │
│  4. On 2xx: status='synced'     │
│  5. On 5xx: retry (exp backoff) │
│  6. On 4xx: status='failed'     │
│             alert ops           │
└────────────────────────────────┘
```

### 4.3 Webhook Sync (Master → Edge)

```
Yii2 admin creates new user
        │
        ▼
┌────────────────────┐
│ Yii2 webhook       │
│ POST /webhooks/    │
│      yii2/user     │
│ Body: {            │
│   action: created, │
│   user: {...}      │
│ }                  │
│ HMAC sig in header │
└────────┬───────────┘
         │
         ▼
┌────────────────────┐
│ FastAPI handler    │
│  - verify HMAC     │
│  - enqueue Celery  │
│  - return 202      │
└────────┬───────────┘
         │
         ▼
┌────────────────────┐
│ Celery task        │
│  SyncUserUseCase   │
│  1. fetch user     │
│  2. download photo │
│  3. detect face    │
│  4. embedding      │
│  5. UPSERT users   │
│  6. UPSERT vector  │
└────────────────────┘
```

---

## 5. Database ER Diagram (Simplified)

```
┌──────────────┐         ┌───────────────┐         ┌──────────────┐
│  faculties   │1───────∞│ departments   │1───────∞│   groups_    │
│  (Yii2)      │         │  (Yii2)       │         │  (Yii2)      │
└──────────────┘         └───────────────┘         └──────┬───────┘
                                                            │
                                                            │1
                                                            │
                                                            │∞
                         ┌──────────────────────────┐      │
                         │        users             │──────┘
                         │  (Yii2 mirror)            │
                         │  id PK (Yii2 ID)          │
                         │  group_id FK (nullable)   │
                         │  role ENUM                │
                         │  embedding VECTOR(512)    │ ← HNSW index
                         │  photo_url TEXT           │
                         │  synced_at TIMESTAMP      │
                         └──────────┬───────────────┘
                                    │1
                                    │
                                    │∞
                         ┌──────────────────────────┐
                         │  recognition_events       │ ← partitioned daily
                         │  id UUID PK               │
                         │  user_id FK               │
                         │  seen_at TIMESTAMP        │
                         │  camera_id FK             │
                         │  confidence FLOAT         │
                         │  snapshot_url TEXT        │
                         │  status ENUM              │
                         │  synced_at TIMESTAMP      │
                         └──────────┬───────────────┘
                                    │
                                    │∞
                                    │
                                    │1
                         ┌──────────────────────────┐
                         │      cameras             │
                         │  id PK                   │
                         │  rtsp_url TEXT           │
                         │  status ENUM             │
                         └──────────────────────────┘

Boshqa jadvallar:
  - auth_users (alohida, Yii2'dan mustaqil)
  - audit_log
  - sync_outbox
  - failed_recognitions (audit)
```

---

## 6. Deployment Topology

### 6.1 Bugun (1 PC)

```
┌─────────────────────────────────────────────────┐
│  Edge PC                                          │
│   - Ubuntu 24.04 LTS                              │
│   - RTX 3060 12GB + CUDA 12.4                     │
│   - 32GB RAM, 1TB NVMe                            │
│                                                    │
│   systemd services:                                │
│    ├─ postgresql.service                          │
│    ├─ redis.service                                │
│    ├─ nginx.service                                │
│    ├─ attendance-api.service           (FastAPI)         │
│    ├─ attendance-admin.service          (Django)          │
│    ├─ attendance-frontend.service       (Next.js)         │
│    ├─ attendance-worker-ai.service      (Celery GPU)      │
│    ├─ attendance-worker-sync.service    (Celery I/O)      │
│    ├─ attendance-beat.service           (Celery beat)     │
│    ├─ prometheus.service                            │
│    └─ grafana.service                               │
└─────────────────────────────────────────────────┘
```

### 6.2 Ertaga (Scaled)

```
┌────────────────────────┐       ┌────────────────────────┐
│  Edge PC #1            │       │  Edge PC #N            │
│  (asosiy darvoza)       │       │  (sport zal, kutubxona)│
│   - AI Worker            │  ...  │   - AI Worker          │
│   - 2-5 kameralar each   │       │                         │
└──────────┬─────────────┘       └──────────┬─────────────┘
            │                                  │
            │ HTTP API                          │ HTTP API
            └────────────────┬─────────────────┘
                              │
                              ▼
                  ┌─────────────────────────┐
                  │  Central Server          │
                  │   - PostgreSQL primary   │
                  │   - Redis cluster        │
                  │   - FastAPI cluster      │
                  │   - Grafana              │
                  └─────────────────────────┘
                              │
                              ▼
                       sammu.uz (Yii2)
```

**Kelajakda K8s'ga ko'chish:** kod o'zgarmaydi, faqat `docker-compose` → `Helm chart` aylantiriladi.

---

## 7. Security Architecture

```
┌────────────────────────────────────────────────────────┐
│ LAYER 1: Network                                         │
│  - TLS 1.3 (HSTS, certbot)                                │
│  - Firewall: 443/80 only                                  │
│  - Internal network isolation                              │
├────────────────────────────────────────────────────────┤
│ LAYER 2: Edge                                             │
│  - Nginx WAF rules                                        │
│  - Rate limiting (slowapi)                                │
│  - DDoS protection                                        │
├────────────────────────────────────────────────────────┤
│ LAYER 3: Application                                      │
│  - JWT (RS256) + Refresh in Redis                         │
│  - RBAC (Casbin)                                          │
│  - CORS strict whitelist                                  │
│  - CSP headers                                            │
│  - Input validation (Pydantic)                            │
├────────────────────────────────────────────────────────┤
│ LAYER 4: Data                                              │
│  - LUKS encrypted PostgreSQL volume                       │
│  - AES-256-GCM embeddings                                 │
│  - Encrypted snapshots                                    │
│  - PII anonymized in logs                                 │
├────────────────────────────────────────────────────────┤
│ LAYER 5: Audit                                             │
│  - audit_log table (immutable)                            │
│  - Loguru JSON logs (90 days)                             │
│  - Biometric consent records                              │
│  - Right-to-deletion API                                  │
└────────────────────────────────────────────────────────┘
```

---

## 8. Observability Architecture

```
┌──────────────────────────────────────────────────────────┐
│  Application Services                                      │
│  ┌─────────┐ ┌──────────┐ ┌─────────┐ ┌─────────┐       │
│  │ FastAPI │ │ Workers  │ │ Django  │ │ Frontend│       │
│  │ /metrics│ │ /metrics │ │ /metrics│ │  (RUM)  │       │
│  └────┬────┘ └────┬─────┘ └────┬────┘ └────┬────┘       │
│       │           │             │            │             │
│       └───────────┴─────────────┴────────────┘             │
│                         │                                   │
│                         ▼                                   │
│              ┌────────────────────┐                         │
│              │ Prometheus          │ ← scrape every 15s     │
│              │ (15 days retention) │                         │
│              └─────────┬──────────┘                         │
│                         │                                   │
│                         ▼                                   │
│              ┌────────────────────┐                         │
│              │ Grafana             │ ← dashboards           │
│              │  - System            │                         │
│              │  - AI pipeline       │                         │
│              │  - Sync queue        │                         │
│              │  - Recognition rate  │                         │
│              └─────────┬──────────┘                         │
│                         │ alerts                            │
│                         ▼                                   │
│              ┌────────────────────┐                         │
│              │ Telegram bot        │                         │
│              │ (free, instant)     │                         │
│              └────────────────────┘                         │
└──────────────────────────────────────────────────────────┘

Logs:
  Loguru → /var/log/attendance/app_YYYY-MM-DD.log (JSON, rotated)
         → /var/log/attendance/errors_YYYY-MM-DD.log (90 days)
  SSH access for incident investigation
```

---

## 9. Domain Model (DDD)

### 9.1 Aggregate Roots
- **User** (Aggregate Root)
  - has-many: RecognitionEvent
  - has-one: Embedding
- **Camera** (Aggregate Root)
  - has-many: RecognitionEvent
- **Faculty** (Aggregate Root)
  - has-many: Department
  - Department has-many: Group
  - Group has-many: User

### 9.2 Value Objects
- `Embedding(np.ndarray[512])` — immutable
- `Confidence(float 0..1)` — validated
- `FaceMatch(user_id, confidence, embedding_id)`
- `BoundingBox(x, y, w, h)`
- `Snapshot(url, timestamp, hash)`

### 9.3 Domain Events
- `FaceRecognized(user_id, camera_id, timestamp, confidence)`
- `UserSyncedFromYii2(user_id, action)`
- `EventShippedToMaster(event_id)`
- `CameraDisconnected(camera_id, reason)`
- `LowConfidenceMatch(user_id, confidence)` → manual review

### 9.4 Use Cases (Application Services)
- `RecognizeFaceUseCase`
- `SyncUserFromYii2UseCase`
- `BulkInitialSyncUseCase`
- `ShipEventsToMasterUseCase`
- `GenerateReportUseCase`
- `ListTodaysAttendanceUseCase`
- `GetUserAttendanceHistoryUseCase`

---

## 10. Failure Modes va Recovery

| Failure | Symptom | Detection | Recovery |
|---------|---------|-----------|----------|
| Kamera disconnect | RTSP timeout | Health check | systemd restart + Telegram alert |
| GPU OOM | CUDA error | Loguru ERROR | Worker auto-restart, fallback CPU |
| PostgreSQL down | DB connection refused | Health check fails | systemd restart, alert |
| Redis down | Celery hang | Sentinel/health | systemd restart |
| sammu.uz API down | Sync 5xx | Outbound metrics | Queue accumulates, exp backoff |
| Disk full | Write errors | Prometheus disk_used | Auto-cleanup + alert |
| OOM kernel | Service killed | journalctl | systemd auto-restart |
| Power outage | Total down | Heartbeat lost | UPS recommended; cold restart |

---

## 11. Capacity Planning

### Bugun (Pilot)
- 1 kamera × 30 FPS × 8 hours = 864,000 frames/day
- ~500 unique recognitions/day (1-smena talabalari)
- ~50 snapshot/day × 200KB = 10MB/day → 300MB/oy
- PostgreSQL DB: ~1GB/oy oshish
- RAM: 8-12GB (PG + Redis + workers + frontend)

### Phase B (5 kamera)
- 5 × 864K = 4.3M frame/day
- ~5000 recognitions/day
- ~500MB snapshots/day → 15GB/oy
- DB: ~5GB/oy
- RAM: ~24GB (1 PC limit)

### Phase C (50+ kamera)
- Markaziy serverga ko'chiriladi
- Edge PC'lar faqat capture + send
- PG'ni cluster'ga aylantirish
- K8s deployment

---

## 12. Performance Benchmarks (Maqsadli)

| Operation | Target | Stack |
|-----------|--------|-------|
| RTSP frame decode | < 5ms | NVDEC |
| Face detection (RetinaFace) | < 10ms | ONNX CUDA |
| Face embedding (ArcFace) | < 10ms | ONNX CUDA |
| pgvector cosine search (10K vectors) | < 5ms | HNSW |
| API endpoint /today | < 200ms (p95) | Cache hit |
| WebSocket broadcast | < 100ms | Redis pub/sub |
| Dashboard initial render | < 1.5s | RSC + Tailwind |
| Outbound sync batch (100 events) | < 2s | HTTPS |

---

**Diagrammalar yangilanish chastotasi:** har major version (semantic versioning).
**Sxema source-of-truth:** ushbu hujjat + ADRs (Architecture Decision Records).
