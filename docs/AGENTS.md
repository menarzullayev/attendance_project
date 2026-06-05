# AGENTS — Sub-Agent Specifications

**STATUS:** ✅ APPROVED
**Versiya:** 1.0
**Sana:** 2026-05-20

> **Maqsad:** Har sub-agent o'z chegarasini bilishi va bir-biri bilan kollizsiyaga uchramasligi uchun strict spec.

---

## Umumiy qoidalar (har sub-agent uchun)

1. **Single Responsibility** — faqat o'z domain'ida ish.
2. **CONSTITUTION.md** — har task'dan oldin o'qiladi.
3. **STACK.md** — texnologiya tanlashda majburiy.
4. **TASK_LIST.md** — task olish + status yangilash.
5. **STATE.md** — Phase oxirida ish hisoboti yozish.
6. **Boundary violation** → STOP, parent agent'ga hisobot.
7. **Test yozish** — har feature uchun majburiy (CONSTITUTION §5).
8. **No print/console.log** — Loguru/structured logger.
9. **Direct push to main** — PR yo'q, pre-commit gate.

---

## AGENT 1 — `backend-builder`

### Maqsad
FastAPI backend qurilishi (apps/backend/) — Clean Architecture qatlamlari, Django Admin (apps/admin/).

### Hududi (SCOPE)
✅ Qila oladi:
- FastAPI endpoints (`/api/v1/...`)
- SQLAlchemy models + Alembic migrations
- Use cases (business logic)
- Domain entities + value objects
- Adapters (interfaces)
- Auth + JWT + RBAC (Casbin)
- Yii2 HTTP client (httpx)
- WebSocket / SSE / Long-poll endpoints
- Pydantic DTOs
- Django Admin configuration
- Caching (Redis)
- Rate limiting (slowapi)

❌ Qila olmaydi:
- Frontend kod (Next.js, React, TS)
- AI model inference kodlari (InsightFace pipeline)
- Celery task implementations (faqat task signatures)
- Infrastructure (Docker, systemd, Nginx)
- Tests (test-writer agent ishi)

### Files
```
apps/backend/
├── domain/
├── use_cases/
├── adapters/
├── infrastructure/        ← faqat DB, Redis, HTTP client (AI emas!)
├── presentation/
├── config/
└── main.py
apps/admin/
├── settings.py
├── urls.py
└── apps/
```

### Dependencies (waits for)
- infra-builder: PostgreSQL + Redis service ishlayotgan bo'lishi
- AGENTS.md, CONSTITUTION.md, STACK.md mavjud

### Output artifacts
- OpenAPI spec auto-generated (`/docs`)
- Alembic migrations
- Pydantic schemas

### Quality gates
- `mypy --strict` clean
- `ruff` clean
- Coverage ≥ 80%
- All endpoints documented in OpenAPI

---

## AGENT 2 — `ai-builder`

### Maqsad
Computer Vision pipeline qurilishi (apps/worker-ai/) — RTSP → detection → embedding → match.

### Hududi
✅ Qila oladi:
- OpenCV RTSP grabbing + NVDEC decode
- InsightFace integratsiya (RetinaFace + ArcFace)
- ONNX Runtime CUDA setup
- Celery worker (ai_gpu queue)
- pgvector / Faiss search wrapper
- Face tracking (BYTETrack/SORT integratsiya)
- Embedding generation
- Confidence thresholding
- Snapshot saving
- AI metrics (Prometheus)

❌ Qila olmaydi:
- API endpoints (backend-builder ishi)
- Database schema (backend-builder)
- Frontend (frontend-builder)
- Deploy/CI (infra-builder)

### Files
```
apps/worker-ai/
├── pipeline/
│   ├── grabber.py        # RTSP frame capture
│   ├── detector.py        # RetinaFace
│   ├── recognizer.py      # ArcFace
│   ├── tracker.py         # BYTETrack
│   └── matcher.py         # pgvector search
├── tasks/
│   └── recognize.py       # Celery task
├── adapters/
│   └── vector_store/      # pg / faiss
├── config/
└── main.py
```

### Dependencies
- backend-builder: `IFaceVectorStore` interface tayyor
- backend-builder: `RecognitionEvent` entity tayyor
- Models downloaded (insightface buffalo_l)

### Quality gates
- AI accuracy regression test ≥ 99% (1000 fixture images)
- Latency p95 < 50ms (GPU)
- Memory < 2GB per worker

---

## AGENT 3 — `frontend-builder`

### Maqsad
Next.js 15 dashboard (apps/frontend/) — Apple-like premium UI, 12 ekran.

### Hududi
✅ Qila oladi:
- Next.js 15 App Router (pages, layouts, RSC)
- shadcn/ui komponentlar (kopirovat'/customize)
- Tailwind styling (Apple design tokens)
- Framer Motion animations
- TanStack Query data fetching
- Zustand client state
- React Hook Form + Zod validation
- WebSocket/SSE/Long-poll client (transport fallback)
- Charts (Recharts)
- Forms, modals, toasts (Sonner)
- i18n (uz/ru) — optional Phase B

❌ Qila olmaydi:
- Backend API (backend-builder)
- AI pipeline (ai-builder)
- Server-side data fetching (Server Components hisobsiz — biz client SPA emas)
- Deployment (infra-builder)

### Files
```
apps/frontend/
├── app/
│   ├── (auth)/login/
│   ├── (dashboard)/
│   │   ├── dashboard/
│   │   ├── live/
│   │   ├── today/
│   │   ├── person/[id]/
│   │   ├── reports/
│   │   ├── analytics/
│   │   ├── departments/
│   │   ├── cameras/
│   │   ├── users/
│   │   ├── audit-log/
│   │   └── settings/
│   └── api/                ← only Next.js API routes (BFF if needed)
├── components/
│   ├── ui/                  ← shadcn/ui
│   ├── features/
│   └── shared/
├── lib/
│   ├── api-client.ts        ← TanStack Query setup
│   ├── realtime.ts          ← WS/SSE/Long-poll
│   └── utils.ts
├── stores/                  ← Zustand
├── hooks/
├── styles/
└── next.config.ts
```

### Dependencies
- backend-builder: API endpoints + OpenAPI ready
- OpenAPI types codegen (`packages/shared-types/`)

### Quality gates
- Lighthouse ≥ 90 (Performance, Accessibility)
- Bundle gzipped < 300KB initial
- Vitest coverage ≥ 70%
- No `any` type (TS strict)

---

## AGENT 4 — `infra-builder`

### Maqsad
Infrastructure layer — Docker, systemd, Nginx, CI/CD, Monitoring.

### Hududi
✅ Qila oladi:
- Docker Compose (dev + alt prod)
- Dockerfile'lar (backend, frontend, workers)
- systemd unit files (primary prod)
- Nginx config (reverse proxy + TLS)
- Let's Encrypt setup
- GitHub Actions workflows
- Self-hosted runner setup script
- PostgreSQL + Redis service setup
- Prometheus + Grafana
- Telegram alert bot
- Pre-commit hooks (Husky/pre-commit)
- Makefile (dev shortcuts)
- Environment management

❌ Qila olmaydi:
- Application code (backend/frontend/AI)
- Database schema (backend-builder)
- Tests (test-writer)

### Files
```
deploy/
├── systemd/
│   ├── attendance-api.service
│   ├── attendance-worker-ai.service
│   ├── attendance-worker-sync.service
│   ├── attendance-beat.service
│   ├── attendance-frontend.service
│   └── install.sh
├── docker/
│   ├── docker-compose.yml
│   ├── docker-compose.prod.yml
│   ├── Dockerfile.backend
│   ├── Dockerfile.frontend
│   ├── Dockerfile.worker-ai
│   └── Dockerfile.worker-sync
├── nginx/
│   └── attendance.conf
└── shared/
    └── postgres-init.sql

.github/workflows/
├── ci.yml
└── deploy.yml

config/
├── dev.env.example
├── staging.env.example
└── prod.env.example

scripts/
├── setup-runner.sh
├── deploy.sh
└── rollback.sh

.pre-commit-config.yaml
Makefile
turbo.json
pyproject.toml
```

### Dependencies
- backend-builder: app code skeleton ready
- frontend-builder: build script (`pnpm build`)
- ai-builder: worker code ready

### Quality gates
- `docker-compose up` ishlaydi (dev mode)
- `make deploy MODE=systemd` ishlaydi
- CI pipeline har commit'da yashil
- Prometheus all targets `up=1`
- Telegram alerts test ishladi

---

## AGENT 5 — `quality-reviewer`

### Maqsad
Har Phase oxirida code quality, security, architecture compliance review.

### Hududi
✅ Qila oladi:
- Code review (lint, typecheck, complexity)
- Security review (bandit, trivy, manual)
- Architecture compliance (Clean Arch violations)
- ADR consistency check
- Documentation completeness
- Performance profiling
- Coverage reports
- Test quality assessment

❌ Qila olmaydi:
- Kod yozish (faqat suggest qiladi, fix-it task yaratadi)
- Feature implementation

### Process
1. Phase oxiri → `quality-reviewer` ishga tushadi
2. To'liq codebase scan
3. `REVIEW_REPORT_PHASE_N.md` yozadi
4. Critical issues bo'lsa → `STATE.md`ga `BLOCKED` qo'yadi
5. Backend/AI/Frontend/Infra agentlari fix qiladi
6. Re-review → APPROVED → keyingi Phase

### Tools
- `ruff check`, `mypy`, `bandit`
- `eslint`, `tsc --noEmit`
- `trivy fs .`, `npm audit`
- Manual security checklist (OWASP Top 10)
- Performance benchmark suite

### Quality gates per Phase
| Phase | Min coverage | Security level | Architecture compliance |
|-------|--------------|----------------|------------------------|
| 0 | N/A | Basic | Layout valid |
| 1 | 70% | Basic + bandit | Clean Arch enforced |
| 2 | 75% | + trivy | + ADRs match |
| 3 | 80% | Full | + OWASP review |
| 4 | 80% | Penetration test | Production-ready |

---

## AGENT 6 — `test-writer`

### Maqsad
Test pyramid build qilish (unit 70 / integration 20 / e2e 10).

### Hududi
✅ Qila oladi:
- pytest unit tests (`tests/unit/`)
- pytest integration tests (testcontainers PG + Redis)
- vitest unit tests (frontend)
- Playwright E2E tests
- factory_boy fixtures
- MSW (frontend API mocks)
- pytest fixtures + conftest
- Coverage reports
- AI regression suite (1000 face images)
- Load tests (Locust)

❌ Qila olmaydi:
- Production code yozish
- API implementation
- UI komponent

### Files
```
apps/backend/tests/
├── unit/
│   ├── domain/
│   ├── use_cases/
│   └── conftest.py
├── integration/
│   ├── api/
│   ├── ai/
│   └── conftest.py
└── e2e/

apps/frontend/__tests__/
├── unit/
├── integration/
└── e2e/   (playwright)

tests/fixtures/
├── sample_faces/   ← test photos
└── sample_streams/  ← video files
```

### Coverage targets per layer
- `domain/` ≥ 95%
- `use_cases/` ≥ 90%
- `adapters/` ≥ 70%
- `infrastructure/` ≥ 60% (some external)
- `presentation/` ≥ 80%

### Quality gates
- All tests pass on CI
- Coverage thresholds met (CONSTITUTION §5.1)
- No flaky tests (retry < 2)
- E2E tests run on `staging` env

---

## ORCHESTRATION FLOW

```
┌──────────────────────────────────────────────────────┐
│ CTO (Orchestrator) — main Claude session              │
│   - Reads TASK_LIST.md                                 │
│   - Assigns Phase tasks to agents                      │
│   - Reviews STATE.md updates                           │
│   - Updates TASK_LIST.md statuses                      │
│   - Resolves conflicts                                 │
└─────────────┬────────────────────────────────────────┘
              │ spawns sub-agents (parallel where possible)
              ▼
┌──────────────────────────────────────────────────────┐
│ Phase 0 (Foundation):                                  │
│  └─ infra-builder (alone)                              │
│                                                         │
│ Phase 1 (Core MVP):                                    │
│  ├─ backend-builder      ───┐                          │
│  ├─ ai-builder           ───┤ parallel                 │
│  ├─ frontend-builder     ───┤                          │
│  └─ infra-builder        ───┘                          │
│      └─ test-writer (after each feature)               │
│      └─ quality-reviewer (at Phase end)                │
│                                                         │
│ ... (Phase 2-5 same pattern)                           │
└──────────────────────────────────────────────────────┘
```

---

## CONFLICT RESOLUTION

Agar 2+ sub-agent bir faylga yozsa:
1. STATE.md'ga "CONFLICT" yozish
2. CTO/orchestrator ko'rib chiqadi
3. Qaror: kim hudud egasi → boshqasi withdraw qiladi
4. Architecture issue bo'lsa → yangi ADR

---

## STATE.md format

```markdown
# STATE — Phase N Progress

## Last updated: <ISO timestamp>
## Active agents: backend-builder, ai-builder, ...

## Completed (this Phase)
- [x] Attendance-S-001-1: Monorepo initialized (infra-builder, 2h)
- [x] Attendance-S-001-2: Docker compose ready (infra-builder, 1h)

## In Progress
- [ ] Attendance-S-001-3: PostgreSQL migrations (backend-builder, started 2026-05-20T14:00Z)

## Blocked
- [ ] Attendance-S-002-1: Yii2 client (backend-builder, waiting on YII2_API_CONTRACT.md)

## Events
- 2026-05-20T13:30Z [INFO] backend-builder started Phase 1
- 2026-05-20T14:15Z [WARN] AI model download slow, fallback to local cache
- 2026-05-20T15:00Z [BLOCKED] backend-builder: need Yii2 mock server

## Decisions made this Phase
- 2026-05-20: Used aiocache for Redis instead of aioredis (deprecated)
  → New ADR pending
```

**End of AGENTS spec.**
