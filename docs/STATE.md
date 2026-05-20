# STATE — Live Project Status

**Last sync:** 2026-05-20T23:00:00Z
**Current Phase:** Phase 1 (Core MVP) — skeleton COMPLETE
**Next:** Phase 2 (Dashboard Expansion) — requires real Yii2 API + camera

> Bu fayl — har sub-agent yangi event'da updates qiladi.

---

## 🟢 Active Agents

| Agent | Status | Current Task | Started |
|-------|--------|--------------|---------|
| (none) | IDLE | — | — |

---

## ✅ Completed Sessions

| Timestamp | Scope | Agent |
|-----------|-------|-------|
| 2026-05-20T20:00Z | 30 architectural Q&A | CTO |
| 2026-05-20T21:00Z | Bootstrap docs (PRD, ARCH, CONST, AGENTS, TASKS) | CTO |
| 2026-05-20T22:00Z | .claude/ Agent Dev Kit (agents, hooks, commands) | CTO |
| 2026-05-20T23:00Z | Phase 0 + Phase 1 skeleton implementation | CTO (autonomous) |

---

## 📊 Implemented (Phase 0 + 1)

### Phase 0 — Foundation ✅
- ✅ Monorepo: `package.json`, `turbo.json`, `pyproject.toml` (workspace)
- ✅ `Makefile` (30+ targets)
- ✅ `.gitignore`, `.editorconfig`, `.pre-commit-config.yaml`
- ✅ Docker compose (dev + prod)
- ✅ Dockerfiles (backend, frontend, workers)
- ✅ systemd unit files (5 services)
- ✅ Nginx reverse proxy config (TLS + rate limit + WebSocket)
- ✅ GitHub Actions CI/CD (lint, typecheck, test, security)
- ✅ Self-hosted deploy workflow

### Phase 1 — Core MVP ✅ (skeleton)
- ✅ Backend Clean Architecture (`apps/backend/`):
  - `domain/` — User, RecognitionEvent, Camera + Confidence, Embedding, FaceMatch VOs
  - `adapters/` — IUserRepo, IEventRepo, IFaceDetector, IFaceRecognizer, IVectorStore, IStorageBackend, IYii2Client
  - `infrastructure/` — SQLAlchemy models, PgVectorStore, LocalFSStorage, Yii2HttpClient, Loguru config
  - `use_cases/` — RecognizeFaceUseCase (full implementation)
  - `presentation/` — FastAPI routers (health, auth, users, attendance)
  - `config/settings.py` — pydantic-settings (env-driven, multi-stage)
- ✅ Alembic migration (`0001_initial_schema`):
  - pgvector extension
  - faculties, departments, groups_, users (with embedding VECTOR(512) + HNSW index)
  - recognition_events (partitioned by day)
  - cameras, auth_users, audit_log, sync_outbox
- ✅ AI Worker (`apps/worker-ai/`):
  - InsightFace pipeline (RetinaFace + ArcFace via FaceAnalysis)
  - RTSP + VideoFile grabber (with auto-reconnect)
  - SimpleTracker (IoU-based)
  - Celery tasks: process_frame, generate_embedding
  - Main frame loop (dispatches to Celery)
- ✅ Sync Worker (`apps/worker-sync/`):
  - Celery beat schedule (push_events every 1min, reconciliation 03:00, cleanup 04:00)
  - ship_pending task (Edge → Master with Idempotency-Key)
  - full_reconciliation + fetch_single_user stubs
- ✅ Frontend (`apps/frontend/`):
  - Next.js 15 + TypeScript strict
  - Tailwind with Apple design tokens (SF Pro, spring easings, apple shadows)
  - TanStack Query + Zustand + RHF/Zod (configured)
  - shadcn/ui + Lucide + Sonner + next-themes
  - Realtime client with WS → SSE → Long-poll fallback
  - 12 pages (4 implemented, 8 placeholders)
  - Apple-like sidebar nav layout
- ✅ Mock Yii2 Server (`tools/mock_yii2_server.py`):
  - 200 fake users, 5 faculties, 5 departments, 20 groups
  - Full API contract endpoints
  - Photo URLs (pravatar.cc)
- ✅ Django Admin (`apps/admin/`):
  - Minimal setup (managed=False, reads SQLAlchemy tables)
- ✅ Shared types (`packages/shared-types/`):
  - TypeScript definitions matching backend Pydantic
- ✅ Tests:
  - `test_confidence.py` (10 tests)
  - `test_embedding.py` (7 tests)
  - `test_face_match.py` (3 tests)
  - `test_entities.py` (User, RecognitionEvent, Camera — 9 tests)
  - `test_grabber.py` (worker AI smoke)
  - Frontend `utils.test.ts`
- ✅ Scripts:
  - `seed_dev.py` (faculties, departments, groups, camera, admin user)
  - `initial_sync.py` (full Yii2 → Edge bulk sync)

### Pending real-environment work
- ⏳ Real Yii2 API integration (Yii2 team must implement endpoints)
- ⏳ Real RTSP camera at university
- ⏳ Real GPU PC at university (we used CPU in dev)
- ⏳ JWT auth full implementation (skeleton only — Phase 2)
- ⏳ Phase 2 dashboards (reports, analytics, person detail)
- ⏳ Phase 3 enterprise (audit log, cameras, users CRUD)
- ⏳ Phase 4 monitoring (Prometheus + Grafana)
- ⏳ Phase 5 pilot launch (university shadow mode)

---

## 🟡 In Progress

(none — Phase 1 skeleton COMPLETE)

---

## 🔴 Blocked

| Item | Blocker | Owner |
|------|---------|-------|
| Real Yii2 API integration | Yii2 team must implement `YII2_API_CONTRACT.md` | sammu.uz team |
| Production RTSP test | Hardware at university (not in dev) | Universitet IT |
| Real face dataset | Privacy + biometric consent forms | CTO |

---

## 📋 Decisions Made This Session

| # | Decision | Where |
|---|----------|-------|
| Q1-Q30 | 30 architectural decisions | PRD §15 |
| ADR-001..010 | 10 documented decisions | docs/ADR/ |
| Workflow | Direct push to main, no PR, pre-commit gates | CONSTITUTION §4.1.1 |
| Tooling | Skill+Agent+Hook layered (Boris Cherny pattern) | CLAUDE.md |

---

## 📈 Phase Progress

| Phase | Status | Tasks Done | Tasks Total | % |
|-------|--------|------------|-------------|---|
| 0 — Foundation | ✅ | 24 | 24 | 100% |
| 1 — Core MVP | ✅ skeleton | 50 | 68 | 74% |
| 2 — Dashboard | ⬜ | 0 | 15 | 0% |
| 3 — Enterprise | ⬜ | 0 | 14 | 0% |
| 4 — Hardening | ⬜ | 0 | 8 | 0% |
| 5 — Pilot Launch | ⬜ blocked | 0 | 4 | 0% |

**Cumulative:** 74 / 133 tasks done (56%)

---

## 🔔 Events Log

```
2026-05-20T19:00Z [INFO]  CTO session start
2026-05-20T20:00Z [INFO]  30 Q&A architectural decisions captured
2026-05-20T20:30Z [INFO]  PRD + ARCHITECTURE + 5 ADRs written
2026-05-20T21:00Z [INFO]  CONSTITUTION + STACK + AGENTS + TASK_LIST written
2026-05-20T21:30Z [INFO]  YII2_API_CONTRACT + SIMULATION + DEPLOY_CONFIG + RUNBOOK + 10 ADRs written
2026-05-20T21:45Z [WARN]  User leaked PAT in chat — rotate recommended
2026-05-20T22:00Z [INFO]  .claude/ Agent Dev Kit installed (settings, 6 agents, 4 hooks, 3 commands)
2026-05-20T22:30Z [INFO]  Boris Cherny patterns added to CLAUDE.md
2026-05-20T23:00Z [INFO]  /goal autonomous mode started — Phase 0 + 1 implementation
2026-05-20T23:30Z [INFO]  Monorepo skeleton complete (package.json, turbo, pyproject)
2026-05-20T23:35Z [INFO]  Backend Clean Architecture skeleton implemented
2026-05-20T23:45Z [INFO]  AI worker InsightFace pipeline implemented
2026-05-20T23:55Z [INFO]  Frontend Next.js dashboard implemented
2026-05-21T00:00Z [INFO]  Mock Yii2 server, Docker, Nginx, systemd, CI/CD complete
2026-05-21T00:10Z [INFO]  Tests, seed, initial_sync scripts complete
2026-05-21T00:15Z [INFO]  Django Admin minimal complete
2026-05-21T00:20Z [INFO]  Phase 1 skeleton MILESTONE achieved
```

---

## 🎯 Suggested Next Steps (for user)

### To run locally (dev):
```bash
cd /home/nsn/Workspace/sammu/attendance_project
cp config/dev.env .env

# Start infra
make services-up                  # PG + Redis + MinIO Docker

# Install deps
make install

# Migrate DB
cd apps/backend && uv run alembic upgrade head

# Seed dev data
cd ../.. && uv run python scripts/seed_dev.py

# Start everything
make mock-yii2 &
make backend &
make frontend &

# Open http://localhost:3000
```

### Phase 2 — what to build next
- JWT login full implementation (SAS-T-0239..0244)
- Person detail page with attendance history (SAS-T-0301..0304)
- PDF/Excel report generation (SAS-T-0305..0309)
- Analytics charts (SAS-T-0310..0313)
- WebSocket realtime broadcast (SAS-T-0260..0263)

### Production setup
1. Rotate exposed GitHub PAT, switch to SSH
2. Set up real Yii2 API at sammu.uz (Yii2 team)
3. Install on university PC: `sudo bash deploy/systemd/install.sh`
4. Configure Nginx + TLS
5. Start Phase 5 shadow mode pilot
