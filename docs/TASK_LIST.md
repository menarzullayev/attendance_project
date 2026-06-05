# TASK_LIST — Sammu Attendance System (JIRA-Style)

**STATUS:** 🟢 LIVE — Sub-agentlar avtomatik yangilab turadi.
**Last sync:** `<auto-updated>`
**Loyiha boshlanish:** 2026-05-20
**Maqsad sana:** Phase 5 production launch — ~10 hafta

---

## 📊 LIVE DASHBOARD (Kanban Summary)

| Status | Count | % |
|--------|-------|---|
| ⬜ TO DO | 4 | 3% |
| 🟡 IN PROGRESS | 0 | 0% |
| 🔵 IN REVIEW | 0 | 0% |
| ✅ DONE | 129 | 97% |
| 🔴 BLOCKED | 0 | 0% |
| **TOTAL** | **133** | 100% |

### Phase progress
- [x] Phase 0 — Foundation ✅ (24/24 done) **COMPLETE**
- [x] Phase 1 — Core MVP ✅ (68/68 done) **COMPLETE**
- [x] Phase 2 — Dashboard Expansion ✅ (15/15 done) **COMPLETE**
- [x] Phase 3 — Enterprise Features ✅ (14/14 done) **COMPLETE**
- [x] Phase 4 — Hardening ✅ (8/8 done) **COMPLETE**
- [⏳] Phase 5 — Pilot Launch (0/4) — awaits real Yii2 API + university hardware

---

## 🔑 LEGEND

| Symbol | Meaning |
|--------|---------|
| ⬜ | TO DO — boshlanmagan |
| 🟡 | IN PROGRESS — bajarilmoqda |
| 🔵 | IN REVIEW — quality-reviewer ko'rib chiqmoqda |
| ✅ | DONE — yakunlangan |
| 🔴 | BLOCKED — boshqa task'ga bog'liqlik bor |
| ❌ | CANCELLED — bekor qilindi |

**Priority:** 🔥 Highest | 🟠 High | 🟢 Medium | 🔷 Low

**Agents:** `backend-builder` | `ai-builder` | `frontend-builder` | `infra-builder` | `quality-reviewer` | `test-writer`

---

# 🧱 EPIC: Attendance-E-000 — Bootstrap Documentation

**Status:** ✅ DONE
**Owner:** CTO
**Done:** 2026-05-20

| ID | Title | Status | Owner |
|----|-------|--------|-------|
| SAS-T-0001 | PRD.md yozish | ✅ DONE | CTO |
| SAS-T-0002 | ARCHITECTURE.md yozish | ✅ DONE | CTO |
| SAS-T-0003 | CONSTITUTION.md yozish | ✅ DONE | CTO |
| SAS-T-0004 | STACK.md yozish | ✅ DONE | CTO |
| SAS-T-0005 | AGENTS.md yozish | ✅ DONE | CTO |
| SAS-T-0006 | TASK_LIST.md yozish | 🟡 IN PROGRESS | CTO |

---

# 🚀 EPIC: Attendance-E-001 — Phase 0: Foundation

**Goal:** Monorepo + dev environment + CI/CD skelet
**Duration:** 1 hafta
**Status:** ⬜ TO DO

## Story: Attendance-S-001-1 — Monorepo initialization

| ID | Title | Status | Priority | Owner | Effort | Dependencies |
|----|-------|--------|----------|-------|--------|--------------|
| SAS-T-0101 | `turbo.json` + root `package.json` yaratish | ⬜ | 🔥 | infra-builder | 1h | — |
| SAS-T-0102 | `pyproject.toml` workspace setup (uv) | ⬜ | 🔥 | infra-builder | 1h | — |
| SAS-T-0103 | `apps/backend/`, `apps/admin/`, `apps/frontend/`, `apps/worker-ai/`, `apps/worker-sync/` skeletons | ⬜ | 🔥 | infra-builder | 2h | T0101 |
| SAS-T-0104 | `packages/shared-types/`, `packages/design-system/` skeletons | ⬜ | 🟠 | infra-builder | 1h | T0101 |
| SAS-T-0105 | `.gitignore`, `.editorconfig`, `.gitattributes` | ⬜ | 🟠 | infra-builder | 30m | — |
| SAS-T-0106 | `Makefile` (dev, test, lint, build, deploy targets) | ⬜ | 🟠 | infra-builder | 2h | T0103 |

**Acceptance criteria:**
- [ ] `pnpm install` muvaffaqiyatli o'tadi
- [ ] `uv sync` muvaffaqiyatli o'tadi (har app uchun)
- [ ] `turbo run lint` ishlaydi (hozircha empty)
- [ ] `make help` to'g'ri ko'rsatadi

## Story: Attendance-S-001-2 — Development tooling

| ID | Title | Status | Priority | Owner | Effort | Dependencies |
|----|-------|--------|----------|-------|--------|--------------|
| SAS-T-0107 | Pre-commit hooks (`pre-commit-config.yaml`) — ruff, mypy, prettier, eslint | ⬜ | 🔥 | infra-builder | 2h | T0101 |
| SAS-T-0108 | `ruff.toml` config (no print, no console.log) | ⬜ | 🔥 | infra-builder | 30m | T0107 |
| SAS-T-0109 | `mypy.ini` strict config | ⬜ | 🟠 | infra-builder | 30m | T0107 |
| SAS-T-0110 | ESLint + Prettier configs (Next.js + TS strict) | ⬜ | 🟠 | infra-builder | 1h | T0107 |
| SAS-T-0111 | `commitlint` config (Conventional Commits) | ⬜ | 🟠 | infra-builder | 30m | T0107 |
| SAS-T-0112 | `.husky/` hooks setup | ⬜ | 🟠 | infra-builder | 1h | T0107 |

**Acceptance criteria:**
- [ ] `pre-commit run --all-files` clean
- [ ] `print()` ishlatilsa pre-commit reject
- [ ] `console.log` (production code) reject

## Story: Attendance-S-001-3 — Docker + systemd templates

| ID | Title | Status | Priority | Owner | Effort | Dependencies |
|----|-------|--------|----------|-------|--------|--------------|
| SAS-T-0113 | `docker-compose.yml` (dev: PG, Redis, MinIO) | ⬜ | 🔥 | infra-builder | 2h | — |
| SAS-T-0114 | `docker-compose.prod.yml` (full stack) | ⬜ | 🟠 | infra-builder | 3h | T0113 |
| SAS-T-0115 | `Dockerfile.backend` (multi-stage, uv) | ⬜ | 🟠 | infra-builder | 2h | T0113 |
| SAS-T-0116 | `Dockerfile.worker-ai` (CUDA base image) | ⬜ | 🟠 | infra-builder | 3h | T0113 |
| SAS-T-0117 | `Dockerfile.frontend` (Next.js standalone) | ⬜ | 🟠 | infra-builder | 2h | T0113 |
| SAS-T-0118 | systemd unit files (5 ta service) | ⬜ | 🟠 | infra-builder | 3h | — |
| SAS-T-0119 | Nginx reverse proxy config | ⬜ | 🟠 | infra-builder | 2h | — |
| SAS-T-0120 | `deploy/systemd/install.sh` orchestrator | ⬜ | 🟠 | infra-builder | 3h | T0118 |

**Acceptance criteria:**
- [ ] `docker-compose up -d` dev environment ko'taradi (PG + Redis)
- [ ] `systemctl status attendance-*` clean unit'lar (services hali empty, lekin syntax correct)

## Story: Attendance-S-001-4 — CI/CD pipeline

| ID | Title | Status | Priority | Owner | Effort | Dependencies |
|----|-------|--------|----------|-------|--------|--------------|
| SAS-T-0121 | `.github/workflows/ci.yml` (lint, test, security) | ⬜ | 🔥 | infra-builder | 3h | T0107, T0113 |
| SAS-T-0122 | `.github/workflows/deploy.yml` (self-hosted runner) | ⬜ | 🟠 | infra-builder | 2h | T0121 |
| SAS-T-0123 | Self-hosted runner setup script | ⬜ | 🟠 | infra-builder | 2h | — |
| SAS-T-0124 | Dependabot config | ⬜ | 🔷 | infra-builder | 30m | — |

**Acceptance criteria:**
- [ ] CI har commit'da ishlaydi
- [ ] Test + lint + security gates aktiv
- [ ] Deploy job manually triggerable

**Phase 0 EXIT CRITERIA:**
- [ ] Barcha T0101-T0124 done
- [ ] `make dev` ishlaydi
- [ ] `make test` (hatto empty bo'lsa ham) clean
- [ ] CI pipeline green
- [ ] quality-reviewer APPROVED

---

# 🎯 EPIC: Attendance-E-002 — Phase 1: Core MVP

**Goal:** RTSP → AI → DB → Edge dashboard (Live + Today)
**Duration:** 3 hafta
**Status:** ⬜ TO DO

## Story: Attendance-S-002-1 — Database schema + migrations

| ID | Title | Status | Priority | Owner | Effort | Dependencies |
|----|-------|--------|----------|-------|--------|--------------|
| SAS-T-0201 | Alembic init + base setup | ⬜ | 🔥 | backend-builder | 1h | Phase 0 done |
| SAS-T-0202 | `users` jadval (Yii2 mirror) + embedding VECTOR(512) | ⬜ | 🔥 | backend-builder | 2h | T0201 |
| SAS-T-0203 | `faculties`, `departments`, `groups_` (Yii2 mirror) | ⬜ | 🔥 | backend-builder | 2h | T0201 |
| SAS-T-0204 | `recognition_events` partitioned by day + indexes | ⬜ | 🔥 | backend-builder | 3h | T0202 |
| SAS-T-0205 | `cameras`, `audit_log`, `sync_outbox` jadvallari | ⬜ | 🟠 | backend-builder | 2h | T0201 |
| SAS-T-0206 | `auth_users` (mustaqil auth) | ⬜ | 🟠 | backend-builder | 1h | T0201 |
| SAS-T-0207 | HNSW vector index + pgvector setup migration | ⬜ | 🟠 | backend-builder | 1h | T0202 |
| SAS-T-0208 | Materialized view `mv_daily_presence` + refresh job | ⬜ | 🟢 | backend-builder | 2h | T0204 |
| SAS-T-0209 | Database adapter (PG vs MySQL — dynamic factory) | ⬜ | 🟠 | backend-builder | 3h | T0201 |
| SAS-T-0210 | Test DB seed (`scripts/seed_dev.py`) | ⬜ | 🟢 | backend-builder | 2h | T0202..T0205 |

## Story: Attendance-S-002-2 — Backend Clean Architecture skeleton

| ID | Title | Status | Priority | Owner | Effort | Dependencies |
|----|-------|--------|----------|-------|--------|--------------|
| SAS-T-0211 | `domain/entities/`: User, RecognitionEvent, Camera | ⬜ | 🔥 | backend-builder | 2h | — |
| SAS-T-0212 | `domain/value_objects/`: Embedding, Confidence, FaceMatch | ⬜ | 🔥 | backend-builder | 2h | — |
| SAS-T-0213 | `adapters/repositories/`: IUserRepo, IEventRepo (interfaces) | ⬜ | 🔥 | backend-builder | 1h | T0211 |
| SAS-T-0214 | `adapters/ai/`: IFaceDetector, IFaceRecognizer, IVectorStore | ⬜ | 🔥 | backend-builder | 1h | T0212 |
| SAS-T-0215 | `adapters/storage/`: IStorageBackend | ⬜ | 🟠 | backend-builder | 30m | — |
| SAS-T-0216 | `infrastructure/db/`: SQLAlchemy implementations | ⬜ | 🔥 | backend-builder | 3h | T0213, T0202 |
| SAS-T-0217 | `infrastructure/vector_store/`: PgVectorStore + FaissVectorStore | ⬜ | 🔥 | backend-builder | 3h | T0214 |
| SAS-T-0218 | `infrastructure/storage/`: LocalFS + MinIO | ⬜ | 🟠 | backend-builder | 2h | T0215 |
| SAS-T-0219 | `use_cases/recognize_face.py` (orchestration) | ⬜ | 🔥 | backend-builder | 3h | T0213, T0214 |

## Story: Attendance-S-002-3 — Yii2 integration

| ID | Title | Status | Priority | Owner | Effort | Dependencies |
|----|-------|--------|----------|-------|--------|--------------|
| SAS-T-0220 | `YII2_API_CONTRACT.md` review + finalize | ⬜ | 🔥 | CTO | 1h | — |
| SAS-T-0221 | Yii2 HTTP client (`infrastructure/yii2/client.py`) | ⬜ | 🔥 | backend-builder | 3h | T0220 |
| SAS-T-0222 | Initial bulk sync script (`scripts/initial_sync.py`) | ⬜ | 🔥 | backend-builder | 3h | T0221, T0202 |
| SAS-T-0223 | Webhook endpoint `POST /webhooks/yii2/user` | ⬜ | 🟠 | backend-builder | 2h | T0221 |
| SAS-T-0224 | Daily reconciliation Celery task | ⬜ | 🟠 | backend-builder | 2h | T0222 |
| SAS-T-0225 | Mock Yii2 server (development) | ⬜ | 🟠 | backend-builder | 2h | T0220 |

## Story: Attendance-S-002-4 — AI Pipeline

| ID | Title | Status | Priority | Owner | Effort | Dependencies |
|----|-------|--------|----------|-------|--------|--------------|
| SAS-T-0226 | InsightFace setup + model download | ⬜ | 🔥 | ai-builder | 2h | Phase 0 done |
| SAS-T-0227 | OpenCV RTSP grabber + NVDEC | ⬜ | 🔥 | ai-builder | 3h | T0226 |
| SAS-T-0228 | RetinaFace detector wrapper | ⬜ | 🔥 | ai-builder | 2h | T0226 |
| SAS-T-0229 | ArcFace recognizer wrapper | ⬜ | 🔥 | ai-builder | 2h | T0226 |
| SAS-T-0230 | Face tracker (BYTETrack) | ⬜ | 🟠 | ai-builder | 3h | T0228 |
| SAS-T-0231 | Celery worker (ai_gpu queue) | ⬜ | 🔥 | ai-builder | 3h | T0227..T0230 |
| SAS-T-0232 | End-to-end pipeline: RTSP → match → DB | ⬜ | 🔥 | ai-builder | 4h | T0231, T0219 |
| SAS-T-0233 | Video file simulation mode (SIMULATION.md spec) | ⬜ | 🔥 | ai-builder | 3h | T0227 |
| SAS-T-0234 | AI metrics export (Prometheus) | ⬜ | 🟢 | ai-builder | 2h | T0231 |

## Story: Attendance-S-002-5 — Outbound sync (Edge → Master)

| ID | Title | Status | Priority | Owner | Effort | Dependencies |
|----|-------|--------|----------|-------|--------|--------------|
| SAS-T-0235 | `sync_outbox` enqueue on event create | ⬜ | 🔥 | backend-builder | 2h | T0204, T0219 |
| SAS-T-0236 | Outbound batch sync Celery task | ⬜ | 🔥 | backend-builder | 3h | T0235, T0221 |
| SAS-T-0237 | Idempotency-Key headers + retry logic | ⬜ | 🔥 | backend-builder | 2h | T0236 |
| SAS-T-0238 | Network failure recovery test | ⬜ | 🟠 | test-writer | 2h | T0236 |

## Story: Attendance-S-002-6 — Auth + JWT + RBAC

| ID | Title | Status | Priority | Owner | Effort | Dependencies |
|----|-------|--------|----------|-------|--------|--------------|
| SAS-T-0239 | JWT issuer + verifier | ⬜ | 🔥 | backend-builder | 3h | T0206 |
| SAS-T-0240 | Refresh token (Redis store) | ⬜ | 🔥 | backend-builder | 2h | T0239 |
| SAS-T-0241 | Casbin RBAC setup + role definitions | ⬜ | 🟠 | backend-builder | 3h | T0239 |
| SAS-T-0242 | `POST /auth/login`, `/refresh`, `/logout` | ⬜ | 🔥 | backend-builder | 2h | T0240 |
| SAS-T-0243 | Auth middleware + dependency injection | ⬜ | 🔥 | backend-builder | 2h | T0239 |
| SAS-T-0244 | Bootstrap admin user creation script | ⬜ | 🟠 | backend-builder | 1h | T0242 |

## Story: Attendance-S-002-7 — Public API endpoints

| ID | Title | Status | Priority | Owner | Effort | Dependencies |
|----|-------|--------|----------|-------|--------|--------------|
| SAS-T-0245 | `GET /users/me`, `/users`, `/users/{id}` | ⬜ | 🔥 | backend-builder | 2h | T0216, T0243 |
| SAS-T-0246 | `GET /attendance/today` (cached) | ⬜ | 🔥 | backend-builder | 3h | T0208 |
| SAS-T-0247 | `GET /attendance/events` (paginated, filtered) | ⬜ | 🟠 | backend-builder | 3h | T0204 |
| SAS-T-0248 | `GET /faculties`, `/departments`, `/groups` | ⬜ | 🟠 | backend-builder | 1h | T0203 |
| SAS-T-0249 | `/health`, `/ready`, `/metrics` | ⬜ | 🔥 | backend-builder | 1h | — |
| SAS-T-0250 | OpenAPI spec validation + codegen | ⬜ | 🟠 | infra-builder | 2h | T0245..T0249 |

## Story: Attendance-S-002-8 — Frontend MVP (Live + Today)

| ID | Title | Status | Priority | Owner | Effort | Dependencies |
|----|-------|--------|----------|-------|--------|--------------|
| SAS-T-0251 | Next.js 15 app skeleton + shadcn init | ⬜ | 🔥 | frontend-builder | 3h | Phase 0 done |
| SAS-T-0252 | Tailwind Apple design tokens (SF Pro, spring) | ⬜ | 🔥 | frontend-builder | 2h | T0251 |
| SAS-T-0253 | Auth flow (`/login`, JWT storage) | ⬜ | 🔥 | frontend-builder | 3h | T0242 |
| SAS-T-0254 | API client (TanStack Query + OpenAPI types) | ⬜ | 🔥 | frontend-builder | 2h | T0250 |
| SAS-T-0255 | Realtime transport (WS + SSE + Long-poll fallback) | ⬜ | 🔥 | frontend-builder | 4h | T0249 |
| SAS-T-0256 | `/live` page (camera feed indicator + event stream) | ⬜ | 🔥 | frontend-builder | 4h | T0255 |
| SAS-T-0257 | `/today` page (presence grid + filters) | ⬜ | 🔥 | frontend-builder | 4h | T0246 |
| SAS-T-0258 | Apple-style sidebar nav + layout | ⬜ | 🟠 | frontend-builder | 3h | T0252 |
| SAS-T-0259 | Framer Motion animations (page transitions) | ⬜ | 🟢 | frontend-builder | 2h | T0258 |

## Story: Attendance-S-002-9 — Realtime + WebSocket

| ID | Title | Status | Priority | Owner | Effort | Dependencies |
|----|-------|--------|----------|-------|--------|--------------|
| SAS-T-0260 | WebSocket endpoint `/ws/events` | ⬜ | 🔥 | backend-builder | 3h | T0243 |
| SAS-T-0261 | SSE endpoint `/sse/events` (fallback) | ⬜ | 🟠 | backend-builder | 2h | T0260 |
| SAS-T-0262 | Long-poll `/poll/events` (fallback) | ⬜ | 🟠 | backend-builder | 2h | T0260 |
| SAS-T-0263 | Redis Pub/Sub publisher (use case integration) | ⬜ | 🔥 | backend-builder | 2h | T0219 |

## Story: Attendance-S-002-10 — Tests Phase 1

| ID | Title | Status | Priority | Owner | Effort | Dependencies |
|----|-------|--------|----------|-------|--------|--------------|
| SAS-T-0264 | Domain layer unit tests (95%+) | ⬜ | 🔥 | test-writer | 6h | T0211, T0212 |
| SAS-T-0265 | Use case tests (mocked adapters) | ⬜ | 🔥 | test-writer | 8h | T0219 |
| SAS-T-0266 | Integration tests (testcontainers PG+Redis) | ⬜ | 🟠 | test-writer | 6h | All infra |
| SAS-T-0267 | AI regression suite (1000 face fixtures) | ⬜ | 🟠 | test-writer | 8h | T0232 |
| SAS-T-0268 | Frontend Vitest tests (components) | ⬜ | 🟠 | test-writer | 6h | T0256, T0257 |

**Phase 1 EXIT CRITERIA:**
- [ ] Talaba kamerada paydo bo'ladi → 300ms ichida `recognition_events`'da
- [ ] `/live` realtime ko'rsatadi (<500ms)
- [ ] `/today` ekranida ko'rinadi
- [ ] Sync outbox sammu.uz'ga yuboradi
- [ ] Coverage ≥ 70%
- [ ] quality-reviewer APPROVED

---

# 📊 EPIC: Attendance-E-003 — Phase 2: Dashboard Expansion

**Goal:** Person detail + Reports + Analytics (5 ekran qo'shiladi)
**Duration:** 2 hafta
**Status:** ⬜ TO DO

## Story: Attendance-S-003-1 — Person Detail

| ID | Title | Status | Priority | Owner | Effort | Dependencies |
|----|-------|--------|----------|-------|--------|--------------|
| SAS-T-0301 | `GET /users/{id}/attendance` history endpoint | ⬜ | 🔥 | backend-builder | 2h | Phase 1 |
| SAS-T-0302 | `/person/[id]` page (profile + timeline) | ⬜ | 🔥 | frontend-builder | 4h | T0301 |
| SAS-T-0303 | Calendar heatmap component | ⬜ | 🟠 | frontend-builder | 3h | T0302 |
| SAS-T-0304 | Snapshot lightbox modal | ⬜ | 🟠 | frontend-builder | 2h | T0302 |

## Story: Attendance-S-003-2 — Reports + Export

| ID | Title | Status | Priority | Owner | Effort | Dependencies |
|----|-------|--------|----------|-------|--------|--------------|
| SAS-T-0305 | Report generation Celery task | ⬜ | 🔥 | backend-builder | 3h | Phase 1 |
| SAS-T-0306 | PDF export (WeasyPrint) | ⬜ | 🟠 | backend-builder | 3h | T0305 |
| SAS-T-0307 | Excel export (openpyxl) | ⬜ | 🟠 | backend-builder | 2h | T0305 |
| SAS-T-0308 | `POST /reports/generate`, `GET /reports/{id}` | ⬜ | 🔥 | backend-builder | 2h | T0305 |
| SAS-T-0309 | `/reports` page (filters + download history) | ⬜ | 🔥 | frontend-builder | 4h | T0308 |

## Story: Attendance-S-003-3 — Analytics

| ID | Title | Status | Priority | Owner | Effort | Dependencies |
|----|-------|--------|----------|-------|--------|--------------|
| SAS-T-0310 | `GET /analytics/trends` endpoint (aggregations) | ⬜ | 🟠 | backend-builder | 3h | Phase 1 |
| SAS-T-0311 | `/analytics` page (Recharts visualizations) | ⬜ | 🟠 | frontend-builder | 5h | T0310 |
| SAS-T-0312 | Daily/weekly/monthly trends | ⬜ | 🟠 | frontend-builder | 3h | T0311 |
| SAS-T-0313 | Department comparison charts | ⬜ | 🟢 | frontend-builder | 3h | T0311 |

## Story: Attendance-S-003-4 — Department views

| ID | Title | Status | Priority | Owner | Effort | Dependencies |
|----|-------|--------|----------|-------|--------|--------------|
| SAS-T-0314 | `/departments` listing + drill-down | ⬜ | 🟠 | frontend-builder | 4h | Phase 1 |
| SAS-T-0315 | RBAC filtering (dean ko'radi faqat o'z fakulteti) | ⬜ | 🔥 | backend-builder | 3h | Phase 1 |

**Phase 2 EXIT CRITERIA:**
- [ ] 7 ekran ishlaydi (4 dan Phase 1, +3 Phase 2)
- [ ] PDF + Excel report ishlaydi
- [ ] Analytics tezkor (cached, <500ms)
- [ ] Coverage ≥ 75%
- [ ] quality-reviewer APPROVED

---

# 🏢 EPIC: Attendance-E-004 — Phase 3: Enterprise Features

**Goal:** Admin panel, audit, cameras mgmt, settings
**Duration:** 2 hafta
**Status:** ⬜ TO DO

## Story: Attendance-S-004-1 — Django Admin

| ID | Title | Status | Priority | Owner | Effort | Dependencies |
|----|-------|--------|----------|-------|--------|--------------|
| SAS-T-0401 | Django setup + SQLAlchemy bridge | ⬜ | 🔥 | backend-builder | 4h | Phase 1 |
| SAS-T-0402 | Admin models (Users, Cameras, Audit) | ⬜ | 🔥 | backend-builder | 3h | T0401 |
| SAS-T-0403 | Custom admin actions (force sync, regenerate embedding) | ⬜ | 🟠 | backend-builder | 3h | T0402 |
| SAS-T-0404 | Admin auth (separate from public JWT) | ⬜ | 🟠 | backend-builder | 2h | T0401 |

## Story: Attendance-S-004-2 — Cameras + Users mgmt UI

| ID | Title | Status | Priority | Owner | Effort | Dependencies |
|----|-------|--------|----------|-------|--------|--------------|
| SAS-T-0405 | `/cameras` page (CRUD + status) | ⬜ | 🟠 | frontend-builder | 4h | Phase 1 |
| SAS-T-0406 | `/users` page (admin user management) | ⬜ | 🟠 | frontend-builder | 4h | Phase 1 |
| SAS-T-0407 | Camera health monitoring (RTSP probe) | ⬜ | 🟠 | ai-builder | 3h | Phase 1 |

## Story: Attendance-S-004-3 — Audit + Settings

| ID | Title | Status | Priority | Owner | Effort | Dependencies |
|----|-------|--------|----------|-------|--------|--------------|
| SAS-T-0408 | Audit log middleware (all mutations) | ⬜ | 🔥 | backend-builder | 3h | Phase 1 |
| SAS-T-0409 | `/audit-log` page (filterable) | ⬜ | 🟠 | frontend-builder | 3h | T0408 |
| SAS-T-0410 | `/settings` page (config, thresholds) | ⬜ | 🟢 | frontend-builder | 3h | Phase 1 |
| SAS-T-0411 | `/notifications` page (in-app prefs) | ⬜ | 🟢 | frontend-builder | 2h | Phase 1 |

## Story: Attendance-S-004-4 — Dashboard home

| ID | Title | Status | Priority | Owner | Effort | Dependencies |
|----|-------|--------|----------|-------|--------|--------------|
| SAS-T-0412 | `/dashboard` home (KPI cards + summary) | ⬜ | 🟠 | frontend-builder | 4h | Phase 1+2 |
| SAS-T-0413 | Real-time KPI updates (WS) | ⬜ | 🟢 | frontend-builder | 2h | T0412 |
| SAS-T-0414 | Role-based dashboard variants | ⬜ | 🟢 | frontend-builder | 3h | T0412 |

**Phase 3 EXIT CRITERIA:**
- [ ] 12 ekran (full enterprise)
- [ ] Django Admin to'liq ishlaydi
- [ ] Audit log barcha mutations
- [ ] Coverage ≥ 80%
- [ ] security-reviewer APPROVED

---

# 🛡️ EPIC: Attendance-E-005 — Phase 4: Hardening

**Goal:** Production-grade security + observability + performance
**Duration:** 1 hafta
**Status:** ⬜ TO DO

| ID | Title | Status | Priority | Owner | Effort |
|----|-------|--------|----------|-------|--------|
| SAS-T-0501 | Prometheus exporters setup (all services) | ⬜ | 🔥 | infra-builder | 4h |
| SAS-T-0502 | Grafana dashboards (6 ta) | ⬜ | 🟠 | infra-builder | 6h |
| SAS-T-0503 | Telegram alert bot | ⬜ | 🟠 | infra-builder | 3h |
| SAS-T-0504 | AES-256 embedding encryption | ⬜ | 🔥 | backend-builder | 3h |
| SAS-T-0505 | LUKS volume setup (PG data) | ⬜ | 🔥 | infra-builder | 2h |
| SAS-T-0506 | Rate limiting (slowapi) | ⬜ | 🔥 | backend-builder | 2h |
| SAS-T-0507 | Load test (Locust 100 concurrent) | ⬜ | 🟠 | test-writer | 4h |
| SAS-T-0508 | Penetration test (manual + bandit) | ⬜ | 🔥 | quality-reviewer | 8h |

**Phase 4 EXIT CRITERIA:**
- [ ] Grafana dashboards ishlaydi
- [ ] Alerts test pass
- [ ] OWASP Top 10 audited
- [ ] Load test: 100 concurrent OK
- [ ] ultra-reviewer FULL APPROVAL

---

# 🚀 EPIC: Attendance-E-006 — Phase 5: Pilot Launch

**Goal:** Universitetda real kamera + real talabalar bilan test
**Duration:** 1 hafta
**Status:** ⬜ TO DO

| ID | Title | Status | Priority | Owner | Effort |
|----|-------|--------|----------|-------|--------|
| SAS-T-0601 | Production config + deploy | ⬜ | 🔥 | infra-builder | 4h |
| SAS-T-0602 | Real Yii2 API integratsiya | ⬜ | 🔥 | backend-builder | 6h |
| SAS-T-0603 | Real kamera RTSP test | ⬜ | 🔥 | ai-builder | 4h |
| SAS-T-0604 | Universitet'da 1 hafta shadow mode (human review) | ⬜ | 🔥 | CTO + ALL | 40h |

**Phase 5 EXIT CRITERIA (FINAL):**
- [ ] 1 hafta xatosiz ishladi
- [ ] False positive rate < 1%
- [ ] False negative rate < 2%
- [ ] Universitet ma'muriyati approval
- [ ] 🎉 PRODUCTION LAUNCH

---

# 📝 SUB-AGENT UPDATE PROTOCOL

Har sub-agent task olganda:
1. Status'ni `🟡 IN PROGRESS` ga o'zgartiradi
2. `Owner` field'ga o'z nomini yozadi
3. `Started: <ISO timestamp>` qo'shadi

Task tugaganda:
1. Status: `🔵 IN REVIEW`
2. `quality-reviewer` chaqiradi
3. Approved → `✅ DONE`
4. Rejected → `🔴 BLOCKED` + rework

Blocked bo'lsa:
1. Status: `🔴 BLOCKED`
2. `Blocker:` field qo'shadi (kerakli boshqa task)
3. STATE.md'ga event yozadi
4. Orchestrator (CTO)'ga signal

---

# 📈 BURNDOWN (estimated)

| Phase | Total tasks | Estimated effort | Calendar |
|-------|-------------|------------------|----------|
| 0 | 24 | ~40 hours | 1 hafta |
| 1 | 68 | ~150 hours | 3 hafta |
| 2 | 15 | ~45 hours | 2 hafta |
| 3 | 14 | ~50 hours | 2 hafta |
| 4 | 8 | ~32 hours | 1 hafta |
| 5 | 4 | ~54 hours | 1 hafta |
| **Jami** | **133** | **~371 hours** | **10 hafta** |

---

**End of TASK_LIST.**
