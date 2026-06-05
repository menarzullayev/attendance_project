# Texnik Topshiriq (PRD)
## Sammu Attendance System (Attendance) v1.0

**Versiya:** 1.0
**Sana:** 2026-05-20
**Mualliflar:** CTO sessiyasi (saidmurodnarzullayev@gmail.com)
**Status:** APPROVED — Implementatsiya boshlanishi mumkin
**Repository:** `sammu/attendance_project` (monorepo)

---

## 1. Loyihaning Maqsadi

Samarqand Davlat Universiteti (sammu.uz) talabalari va o'qituvchilarining davomatini **kamera + AI yuzni tanish (Face Recognition)** texnologiyasi orqali **avtomatik nazorat qiluvchi** zamonaviy enterprise tizim qurish.

### 1.1 Biznes maqsadlar
- Manual qog'ozli davomat tizimini bekor qilish
- Real-time davomat ko'rinishi (admin/rektor uchun)
- Tarixiy ma'lumotlarni qonuniy doirada saqlash (sammu.uz markaziy serverda)
- Pilot loyihadan kelajakdagi 100+ kameragacha kengaytirilishi

### 1.2 Cheklovlar
- **Hardware (hozir):** 1 PC + RTX 3060+ GPU + 1 RTSP kamera
- **Joylashuv:** Asosiy kirish eshigi (1-smena, ertalab)
- **Talaba/o'qituvchilar:** ~1000-3000 odam (boshlang'ich hisob)
- **Network:** Universitet ichki tarmoq + Internet (sammu.uz API uchun)
- **Yuridik:** O'R "Shaxsiy ma'lumotlar to'g'risida" qonuni — biometric data toifasi

---

## 2. Qat'iy Texnik Standartlar

| # | Standart | Ifoda |
|---|----------|-------|
| 1 | **Arxitektura** | Yagona Manba (Unified Source) + Clean Architecture |
| 2 | **Unumdorlik** | "Bir zumda javob" — heavy work async Celery'da |
| 3 | **Sifat nazorati** | `print()` taqiqlanadi (CI gate'da bloklanadi) — Loguru + JSON logs |
| 4 | **UI/UX** | Apple-like silliq animatsiyalar, premium hissi |
| 5 | **OPEX** | Operatsion xarajatlar minimal, self-hosted everything |

---

## 3. Tizim Arxitekturasi (High-Level)

```
┌─────────────────────────────────────────────────────────────────────┐
│  EDGE NODE (1 PC, RTX 3060+, Ubuntu 24.04 LTS)                       │
│                                                                       │
│  ┌─────────────────┐                                                 │
│  │  RTSP Kamera    │  (1 ta hozircha, 30 FPS, H.264)                 │
│  └────────┬────────┘                                                 │
│           │ RTSP/H.264                                                │
│           ▼                                                           │
│  ┌─────────────────────────────────────────────────────────────┐  │
│  │ AI Worker (Celery, GPU queue, concurrency=1)                  │  │
│  │  - OpenCV (NVDEC decode)                                       │  │
│  │  - InsightFace + RetinaFace (detection per frame)              │  │
│  │  - ArcFace (embedding 512-dim, only new tracking IDs)          │  │
│  │  - pgvector cosine search                                       │  │
│  └────────────────────────┬────────────────────────────────────┘  │
│                            │ Match!                                    │
│                            ▼                                            │
│  ┌─────────────────────────────────────────────────────────────┐  │
│  │ PostgreSQL 16 + pgvector (hot data, 30 days)                  │  │
│  │  - recognition_events (partitioned daily)                      │  │
│  │  - users (mirror of Yii2)                                      │  │
│  │  - faculties, departments, groups (mirror)                     │  │
│  │  - embeddings (vector(512) + HNSW index)                       │  │
│  └────────────────────────┬────────────────────────────────────┘  │
│                            │                                           │
│         ┌──────────────────┼──────────────────┐                      │
│         ▼                  ▼                  ▼                       │
│  ┌──────────┐      ┌──────────────┐    ┌─────────────┐             │
│  │ FastAPI  │      │ Django Admin │    │ Celery Beat │             │
│  │  /api/v1 │      │  (internal)  │    │ (scheduler) │             │
│  └────┬─────┘      └──────────────┘    └─────────────┘             │
│       │                                                                 │
│       │ WebSocket (Redis Pub/Sub)                                       │
│       ▼                                                                 │
│  ┌─────────────────────────────────────────────────────────────┐  │
│  │ Next.js 15 Frontend (Apple-like dashboard, 12 screens)        │  │
│  │  /live · /today · /person · /reports · /analytics · ...       │  │
│  └─────────────────────────────────────────────────────────────┘  │
│                                                                         │
│  ┌─────────────────────────────────────────────────────────────┐  │
│  │ Outbound Sync Worker (Celery, sync queue)                     │  │
│  │  Every 1 min: batch POST → sammu.uz                            │  │
│  │  Idempotency-Key headers, exponential retry                    │  │
│  └────────────────────────┬────────────────────────────────────┘  │
└─────────────────────────────┼─────────────────────────────────────┘
                              │ HTTPS
                              ▼
┌─────────────────────────────────────────────────────────────────────┐
│  SAMMU.UZ MASTER (Yii2 PHP, existing)                                │
│  - Users source of truth (students/teachers)                         │
│  - Faculties / Departments / Groups                                  │
│  - Long-term attendance archive (received from edge)                 │
│  - User photos (URL'lar bizga keladi)                                │
└─────────────────────────────────────────────────────────────────────┘
```

---

## 4. To'liq Texnologiyalar Stack

### 4.1 Backend
| Komponent | Texnologiya | Sabab |
|-----------|-------------|-------|
| API framework | **FastAPI 0.115+** | Async, type-safe, /docs auto |
| Admin panel | **Django 5 + DRF** | Tayyor admin UI |
| ORM | **SQLAlchemy 2.0 + Alembic** | DB-agnostic (PG/MySQL) |
| AI runtime | **InsightFace + ONNX Runtime CUDA** | 99.83% LFW, ~10ms/frame |
| Task queue | **Celery 5.3 + Redis 7** | Mature, sizning standart |
| Logging | **Loguru + JSON** | print() taqiqlanadi, rotation 30 kun |
| Validation | **Pydantic v2** | Type-safe, FastAPI native |

### 4.2 Database
| Komponent | Texnologiya |
|-----------|-------------|
| Primary | **PostgreSQL 16 + pgvector** |
| Dynamic alt | **MySQL 8 + Faiss (in-process)** |
| Cache + Broker | **Redis 7** |
| Vector search | pgvector HNSW index (PG) / Faiss (MySQL) |

### 4.3 Frontend
| Komponent | Texnologiya |
|-----------|-------------|
| Framework | **Next.js 15 (App Router) + TypeScript** |
| UI lib | **shadcn/ui (Radix + Tailwind)** |
| Animations | **Framer Motion** (Apple-spring easings) |
| Server state | **TanStack Query v5** |
| Client state | **Zustand** |
| Forms | **React Hook Form + Zod** |
| Icons | **Lucide React** |
| Charts | **Recharts / Tremor** |
| Toasts | **Sonner** |
| Fonts | **SF Pro Display / Inter** |

### 4.4 Realtime
| Layer | Texnologiya |
|-------|-------------|
| Primary | **WebSocket (FastAPI) + Redis Pub/Sub** |
| Fallback 1 | **Server-Sent Events (SSE)** |
| Fallback 2 | **Long Polling** |

### 4.5 Storage (Dynamic)
| Layer | Texnologiya |
|-------|-------------|
| Primary | **Local Filesystem (`/var/storage/attendance`)** |
| Dynamic alt | **MinIO (S3-compatible)** |
| Interface | `IStorageBackend` ABC |

### 4.6 Infrastructure
| Layer | Texnologiya |
|-------|-------------|
| Reverse Proxy | **Nginx + Let's Encrypt** |
| Deploy primary | **systemd units** |
| Deploy alt | **Docker Compose** |
| OS | **Ubuntu 24.04 LTS** |

### 4.7 DevOps
| Layer | Texnologiya |
|-------|-------------|
| CI/CD | **GitHub Actions + Self-hosted Runner** |
| Monitoring | **Prometheus + Grafana** |
| Alerts | **Telegram bot** (bepul) |
| Security | **bandit, trivy, dependabot** |

### 4.8 Authentication
| Layer | Texnologiya |
|-------|-------------|
| Type | **JWT + Refresh (Redis)** |
| Authz | **RBAC** (Casbin yoki custom) |
| Roles | super_admin, admin, dean, dept_head, teacher, student, viewer |
| Password | **bcrypt (passlib)** |

---

## 5. Asosiy Use-Case'lar

### UC-1: Yuz Tanish va Davomat Yozish
1. Kamera RTSP oqim beradi (30 FPS).
2. AI Worker har frame'da RetinaFace bilan yuzlarni aniqlaydi.
3. Yangi tracking ID uchun ArcFace embedding generatsiya qilinadi.
4. pgvector'da cosine similarity > 0.5 → eng yaqin user topiladi.
5. `recognition_events` jadvaliga yoziladi (timestamp + snapshot + confidence).
6. Redis Pub/Sub → WebSocket → dashboard real-time yangilanadi.
7. Outbound Worker 1 daqiqada batch qilib sammu.uz'ga yuboradi.

### UC-2: Yangi Talaba Yii2'da Qo'shildi
1. Yii2'da admin yangi talaba qo'shadi.
2. Yii2 webhook → bizning `/webhooks/yii2/user` endpoint'iga POST.
3. Signature verify.
4. Celery sync task: foto fetch, embedding generate, DB'ga insert.
5. Pgvector index avtomatik yangilanadi.

### UC-3: Dashboard'da Bugungi Davomat Ko'rish
1. Admin `/today` sahifaga kiradi.
2. TanStack Query → `GET /api/v1/attendance/today`.
3. Cache hit (30 sec TTL) yoki DB query (`MIN(seen_at) GROUP BY user_id`).
4. WebSocket subscribe → yangi event'lar avtomatik qo'shiladi (no refresh).
5. Filtrlar: fakultet, kafedra, guruh, rol.

### UC-4: PDF Report Generatsiya
1. Admin `/reports` sahifada filtrlarni belgilaydi.
2. `POST /api/v1/reports/generate` → Celery task.
3. Worker PDF (WeasyPrint) yoki Excel (openpyxl) yaratadi.
4. `/var/storage/attendance/reports/...` ga saqlaydi.
5. Tayyor bo'lganda WebSocket orqali bildirishnoma → download link.

### UC-5: Edge↔Master Sync (Network Failure Recovery)
1. Har 1 daqiqada batch `POST /api/v1/sync/batch` (sammu.uz).
2. Tarmoq uzilsa → events lokal queue'da yig'iladi (`status='pending'`).
3. Tarmoq tiklansa → exponential backoff retry.
4. Idempotency-Key → duplicate yozilmaydi.
5. Success'dan keyin `status='synced'`. 30 kundan keyin tozalanadi.

---

## 6. Loyiha Strukturasi (Monorepo)

```
sammu-attendance/
├── apps/
│   ├── backend/                  # FastAPI
│   │   ├── domain/               # Entities + VOs (pure)
│   │   ├── use_cases/            # Business rules
│   │   ├── adapters/             # Interfaces (ports)
│   │   ├── infrastructure/       # Concrete impl (DB, AI, Redis)
│   │   ├── presentation/         # API routers + WebSocket
│   │   ├── config/
│   │   └── main.py
│   ├── admin/                    # Django Admin
│   ├── frontend/                 # Next.js 15
│   ├── worker-ai/                # Celery GPU worker
│   └── worker-sync/              # Celery sync worker
├── packages/
│   ├── shared-types/             # OpenAPI codegen (TS + Python)
│   └── design-system/            # Tailwind tokens
├── deploy/
│   ├── systemd/                  # *.service units (PRIMARY)
│   ├── docker/                   # docker-compose (ALT)
│   └── nginx/
├── docs/
│   ├── PRD.md
│   ├── ARCHITECTURE.md
│   ├── ONBOARDING.md
│   ├── RUNBOOK.md
│   ├── API.md
│   └── ADR/                      # 9+ decision records
├── scripts/
│   ├── initial_sync.py
│   ├── seed_dev.py
│   └── benchmark.py
├── .github/workflows/
│   ├── ci.yml
│   └── deploy.yml
├── Makefile
├── pyproject.toml
├── turbo.json
└── README.md
```

---

## 7. Database Schema (Asosiy jadvallar)

### 7.1 Mirror tables (Yii2'dan sync)
- `faculties (id PK, name_uz, name_ru, name_en, synced_at)`
- `departments (id PK, faculty_id FK, name_uz, ..., synced_at)`
- `groups_ (id PK, department_id FK, year, name, synced_at)`
- `users (id PK, group_id FK?, role ENUM, full_name, photo_url, embedding VECTOR(512), synced_at)`

### 7.2 Native tables
- `recognition_events (id UUID, user_id FK, full_name, role, seen_at, camera_id, confidence, snapshot_url, embedding_id, status ENUM, synced_at)` — **partitioned by day**
- `cameras (id PK, name, rtsp_url, location, status, last_seen)`
- `audit_log (id, user_id, action, resource, timestamp, ip, user_agent)`
- `sync_outbox (id UUID, payload JSONB, status, retry_count, created_at, sent_at)`
- `auth_users (id, email, password_hash, role, refresh_token_hash, last_login)`

### 7.3 Indexes
- `recognition_events`: `(user_id, seen_at DESC)`, `(seen_at)` partition key
- `users`: HNSW index on `embedding` (vector_cosine_ops)
- `sync_outbox`: `(status, created_at)`

### 7.4 Materialized View
- `mv_daily_presence` — refresh every 5 min (CONCURRENTLY)

---

## 8. API Surface (REST v1)

### 8.1 Public API (`/api/v1/...`)
```
POST   /auth/login                 → JWT + refresh
POST   /auth/refresh
POST   /auth/logout

GET    /users/me                   → current user
GET    /users                      → paginated (RBAC filtered)
GET    /users/{id}
GET    /users/{id}/attendance      → history

GET    /attendance/today           → today's presence
GET    /attendance/events          → filterable, paginated
GET    /attendance/stats           → aggregations (cached)

POST   /reports/generate           → async, returns task_id
GET    /reports/{task_id}/status
GET    /reports/{id}/download

GET    /cameras                    → status, health
GET    /faculties / /departments / /groups

GET    /metrics                    → Prometheus (internal)
GET    /health, /ready             → healthchecks

WS     /ws/events                  → realtime stream (primary)
GET    /sse/events                 → SSE fallback
GET    /poll/events?since=...      → long poll fallback
```

### 8.2 Sync API (Edge → Master)
```
POST   /api/v1/sync/batch          (sammu.uz tomonda implement etadi)
       Headers: Idempotency-Key, X-Edge-Node-Id, Authorization
       Body: [{user_id, seen_at, camera_id, confidence, snapshot_url}, ...]
```

### 8.3 Webhook API (Master → Edge)
```
POST   /api/v1/webhooks/yii2/user
       Headers: X-Yii2-Signature (HMAC)
       Body: {action: created|updated|deleted, user: {...}}
```

---

## 9. Xavfsizlik (Production-grade)

### 9.1 Network
- TLS 1.3 (Nginx + Let's Encrypt)
- HSTS, HTTPS redirect
- Firewall: 80/443 ochiq, qolgani localhost
- WAF qoidalari (rate limit, IP block)

### 9.2 Application
- JWT 15min + Refresh 7d (Redis)
- Rate limiting: 100 req/min/IP (slowapi)
- CORS strict whitelist
- CSP headers
- Input validation: Pydantic strict
- SQL injection: ORM only, no raw SQL

### 9.3 Data
- PostgreSQL data dir: LUKS encrypted
- Embeddings: AES-256-GCM at rest
- Snapshots: encrypted
- Logs: PII anonymized (full_name → user_id only)

### 9.4 Code
- bandit (static analysis) — CI gate
- trivy (container scan)
- npm audit (frontend)
- dependabot (auto PR)

### 9.5 Compliance
- Biometric consent form (talaba imzolab beradi)
- Audit log (kim, qachon, nima)
- Right to deletion endpoint
- Retention policy: 30 kun edge, ∞ master

---

## 10. Testing Strategiyasi

### 10.1 Pyramid
- **Unit (70%):** pytest, vitest — domain & use_cases, components
- **Integration (20%):** pytest + testcontainers (PG + Redis) — adapters, API
- **E2E (10%):** Playwright — critical paths only

### 10.2 Coverage gates
- Backend: **≥80% line coverage** (pytest-cov)
- Frontend: **≥70% line coverage** (vitest)
- CI fails if below threshold

### 10.3 Special test areas
- Face recognition accuracy regression suite (1000 test images)
- Load test: 100 concurrent recognitions (locust)
- Chaos test: Yii2 API down → queue resilience

---

## 11. Performance SLO (Service Level Objectives)

| Metric | Target |
|--------|--------|
| API response time (p95) | < 200ms |
| Face recognition latency (frame → DB) | < 300ms |
| WebSocket event delivery | < 100ms |
| Dashboard initial load | < 1.5s |
| Uptime | 99.5% (during working hours) |
| Daily sync success rate | > 99.9% |

---

## 12. Roadmap (Implementatsiya Fazalari)

### Phase 0 — Foundation (1 hafta)
- Monorepo init, Clean Arch skelet
- CI/CD pipeline
- Docker + systemd templates
- PostgreSQL + Redis + Loguru setup

### Phase 1 — Core MVP (3 hafta)
- Yii2 client + Initial bulk sync script
- AI worker (RTSP → detection → embedding → match)
- recognition_events table + Event-Sourcing
- Outbound sync worker (Edge → Master)
- `/api/v1/users`, `/attendance/today`, `/health`
- Frontend: `/live`, `/today` (2 ekran)

### Phase 2 — Dashboard expansion (2 hafta)
- `/person/{id}`, `/reports`, `/analytics`
- Materialized views + aggregation queries
- WebSocket realtime + SSE fallback
- Auth (JWT + RBAC)

### Phase 3 — Enterprise (2 hafta)
- `/departments`, `/cameras`, `/users` (admin)
- `/audit-log`, `/settings`, `/notifications`
- Django Admin panel
- Webhook (Yii2 → us)
- Daily reconciliation cron

### Phase 4 — Hardening (1 hafta)
- Prometheus + Grafana
- Security audit (bandit, trivy, manual review)
- Load testing
- Documentation (ADRs, runbook)
- Biometric consent forms

### Phase 5 — Pilot launch (1 hafta)
- Shadow mode (logging only, no auto-decisions)
- Manual override UI
- Real-data testing
- Rollback playbook

**Jami:** ~10 hafta (2.5 oy) 1 developer uchun

---

## 13. OPEX Tahlili (Operatsion xarajatlar)

| Element | Hozir | Phase 1 yil oxiri |
|---------|-------|-------------------|
| Hardware | 1 PC + RTX 3060 (mavjud) | + ehtiyot disk |
| Cloud | $0 | $0 (faqat self-hosted) |
| Software | $0 (hammasi OSS) | $0 |
| Domain | $0 (sammu.uz subdomain) | $0 |
| GitHub | $0 (Actions free tier) | $0 |
| Monitoring | $0 (Prometheus self-hosted) | $0 |
| Backup | $0 (sammu.uz arxivi) | $0 |
| **Jami /oy** | **~0 so'm** | **~0 so'm** |

✅ Sizning OPEX standartingiz aynan amalga oshirildi.

---

## 14. Riskler va Mitigatsiya

| Risk | Ehtimollik | Ta'sir | Mitigatsiya |
|------|------------|--------|-------------|
| 1 kamera = SPOF | Yuqori | Yuqori | Kelajakda 2+ kamera; manual override UI |
| GPU yondi | Past | Yuqori | Ehtiyot GPU; fallback CPU mode (sekin) |
| sammu.uz API down | O'rta | O'rta | Lokal queue, exponential retry |
| Yuz tanilmadi (false negative) | O'rta | Past | Shadow mode + manual confirm |
| Begona kishi tanildi (false positive) | Past | O'rta | Confidence threshold > 0.6, manual review |
| Biometric consent yo'q | O'rta | Yuqori (yuridik) | Phase 0'da consent forms tayyor |
| Disk to'ldi (snapshot'lar) | O'rta | O'rta | Auto-cleanup 30 kun + Prometheus alert |

---

## 15. Aniqlovchi Qarorlar (Decision Log)

Quyidagi 30 ta qaror sessiyada qabul qilindi. Har biri uchun alohida ADR yoziladi:

| # | Qaror | Alternativa | Sabab |
|---|-------|-------------|-------|
| 1 | Camera-Only Production | MVP / Hybrid | Hardware tayyor, double-refactoring yo'q |
| 2 | Pilot → Scale | Bare metal / K8s | 1 PC bugun, scaling ertaga |
| 3 | Microservice + Yii2 consumer | Monolith | Unified Source standart |
| 4 | FastAPI + Django Admin | Pure Django | Async + ready admin |
| 5 | InsightFace + ArcFace | DeepFace / Cloud | 99.83%, MIT, ONNX |
| 6 | PG+pgvector (PRIMARY) + MySQL dynamic | Single DB | Fleksibillik |
| 7 | Hybrid Sync (Initial+Webhook+Daily) | Pull only | Real-time + reliable |
| 8 | Every frame + GPU | Motion-triggered | RTX 3060+ mavjud |
| 9 | Celery + Redis | Dramatiq / ARQ | Sizning standart |
| 10 | JWT + RBAC mustaqil | SSO Yii2 | Independence |
| 11 | Loguru + JSON only | + Sentry | SSH access yetarli |
| 12 | Next.js 15 + TypeScript | Nuxt / Svelte | Apple-like, mobile share |
| 13 | shadcn/ui + Tailwind + Framer | MUI / Mantine | Apple HIG yaqin |
| 14 | TanStack Query + Zustand + RHF/Zod | Redux Toolkit | Modern 2026 |
| 15 | WS + Redis PubSub (+SSE/LP fallback) | Socket.IO | Native, adaptive |
| 16 | Local FS (PRIMARY) + MinIO dynamic | Cloud S3 | OPEX + maxfiylik |
| 17 | Multi-Layer Redis Cache | No cache | "Bir zumda" standart |
| 18 | Event-Sourcing raw events | Late/Absent rules | Sodda + audit |
| 19 | Full Enterprise 12 screens | Minimal MVP | Premium ambition |
| 20 | In-App notifications only | + Telegram/SMS | Phase B'da qo'shamiz |
| 21 | systemd (PRIMARY) + Docker dynamic | Pure Docker | Pragmatic |
| 22 | GitHub Actions + Self-hosted | GitLab CI | Bepul + integration |
| 23 | No local backup, push to master | 3-2-1 | sammu.uz arxiv |
| 24 | Production-grade Security | Basic | Biometric qonunchilik |
| 25 | Pyramid Testing 70/20/10 | TDD / Manual | Sifat + tezlik |
| 26 | Monorepo + Clean Arch | Multi-repo | Unified Source |
| 27 | MD + ADR + OpenAPI + Storybook | Confluence | Kod bilan sinkron |
| 28 | Prometheus + Grafana | Uptime Kuma | Premium dashboards |
| 29 | Mirror Yii2 structure | Multi-tenant | Unified Source |
| 30 | REST v1 + idempotent batch | gRPC / MQTT | Sodda + reliable |

---

## 16. Acceptance Criteria

Loyiha tayyor hisoblanadi qachonki:
- [ ] Bitta talaba kamera oldidan o'tadi → 300ms ichida tanilib `recognition_events`'ga yoziladi
- [ ] Dashboard `/live` ekranida event real-time ko'rinadi (< 500ms)
- [ ] `/today` ekranida bugungi davomat ro'yxati ko'rinadi (filtrlash bilan)
- [ ] PDF report generatsiya qilinadi (har fakultet/sana bo'yicha)
- [ ] sammu.uz'ga sync ishlaydi (batch + idempotent + retry)
- [ ] Yangi talaba qo'shilganda Yii2 webhook → 10s ichida tanish mumkin
- [ ] Test coverage ≥ 80% backend, ≥ 70% frontend
- [ ] CI/CD oqim ishlaydi (lint → test → security → deploy)
- [ ] Prometheus + Grafana ishlaydi
- [ ] Documentation to'liq (PRD, ARCHITECTURE, ADRs, RUNBOOK)
- [ ] Biometric consent form chop etilgan va talabalar imzolagan
- [ ] Pilot 1 hafta xatosiz ishladi

---

## 17. Maintenance va Operations

### 17.1 Daily Operations
- Cron: 03:00 daily Yii2 reconciliation sync
- Cron: 03:30 partition prune (30 kun oldingi `recognition_events`)
- Cron: 04:00 storage cleanup (synced snapshots delete)

### 17.2 Incident Response
- `docs/RUNBOOK.md` — har incident uchun aniq qadam-baqadam
- Telegram alerts → CTO + DevOps
- Grafana dashboard → root-cause analysis

### 17.3 Updates
- `dependabot` haftalik PR'lar
- Security patches → 24 soat ichida
- Feature releases → 2-haftalik sprint

---

## 18. Imzolar

**CTO:** Architecture sessiyasi (saidmurodnarzullayev@gmail.com)
**Sana:** 2026-05-20
**Status:** ✅ APPROVED — Implementatsiya boshlansin

---

## Qo'shimcha hujjatlar
- [`ARCHITECTURE.md`](./ARCHITECTURE.md) — texnik arxitektura diagrammalari
- [`ONBOARDING.md`](./ONBOARDING.md) — yangi developer uchun qo'llanma
- [`RUNBOOK.md`](./RUNBOOK.md) — operations va incident response
- [`API.md`](./API.md) — endpoint katalogi (live Swagger: `/docs`)
- [`ADR/`](./ADR/) — 30 ta arxitektura qarori
