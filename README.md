# Sammu Attendance System (SAS)

> 🎓 Samarqand Davlat Universiteti talabalari va o'qituvchilarining davomatini **kamera + AI yuzni tanish** orqali avtomatik nazorat qiluvchi production-grade enterprise tizim.

[![CI](https://github.com/menarzullayev/attendance_project/actions/workflows/ci.yml/badge.svg)](https://github.com/menarzullayev/attendance_project/actions/workflows/ci.yml)

---

## ⚡ Tezkor xulosa

- **Stack:** FastAPI + Next.js 15 + InsightFace + PostgreSQL/pgvector + Redis + Celery
- **Hardware:** RTX 3060+ GPU PC + RTSP kamera (pilot) → kelajakda 100+ kamera
- **Arxitektura:** Edge PC (bizning service) ↔ Master (sammu.uz Yii2)
- **Status:** ✅ Phases 0-4 production-ready · ⏳ Phase 5 universitet hardware kutadi
- **Files:** 250+ · **LOC:** ~26,000 · **Tests:** 80+ · **API endpoints:** 27+ · **OPEX:** $0/oy

---

## 📚 Hujjatlar (kerakli o'qish tartibi)

| Fayl | Mavzu | Vaqt |
|------|-------|------|
| [`CLAUDE.md`](CLAUDE.md) | Claude Code uchun konteks (auto-loaded) | 5 daq |
| [`PROJECT_COMPLETE.md`](PROJECT_COMPLETE.md) | Yakuniy deliverables katalogi | 5 daq |
| [`PRODUCTION_READY.md`](PRODUCTION_READY.md) | Production deployment guide | 10 daq |
| [`docs/PRD.md`](docs/PRD.md) | Texnik Topshiriq (30 qaror) | 15 daq |
| [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) | C4 diagrammalar + data flow | 10 daq |
| [`docs/CONSTITUTION.md`](docs/CONSTITUTION.md) | Loyiha qonuni (immutable) | 10 daq |
| [`docs/AGENTS.md`](docs/AGENTS.md) | 6 sub-agent specs | 10 daq |
| [`docs/TASK_LIST.md`](docs/TASK_LIST.md) | JIRA-style 133 task | live |
| [`docs/STATE.md`](docs/STATE.md) | Joriy holat | live |
| [`docs/ONBOARDING.md`](docs/ONBOARDING.md) | Yangi dev qo'llanmasi | 30 daq |
| [`docs/RUNBOOK.md`](docs/RUNBOOK.md) | Production incident handling | reference |
| [`docs/YII2_API_CONTRACT.md`](docs/YII2_API_CONTRACT.md) | Yii2 team uchun spec | reference |
| [`docs/ADR/`](docs/ADR/) | 10 arxitektura qarori | 15 daq |

---

## 🏗️ Loyiha tuzilishi

```
attendance_project/
├── apps/
│   ├── backend/          FastAPI + Clean Arch (60+ files)
│   ├── admin/            Django Admin (5 files)
│   ├── frontend/         Next.js 15 + 13 pages
│   ├── worker-ai/        InsightFace + Celery GPU
│   └── worker-sync/      Outbox + Yii2 sync
├── packages/
│   └── shared-types/     TS types
├── config/               4 env files + secrets/
├── deploy/
│   ├── systemd/          5 unit files (PRIMARY)
│   ├── docker/           compose + 4 Dockerfiles
│   ├── nginx/            TLS + WS + rate limit
│   └── monitoring/       Prometheus + Grafana + Alertmanager
├── docs/                 35+ docs + 10 ADRs
├── scripts/              seed_dev + initial_sync + verify_setup
├── tools/                mock_yii2_server
├── .claude/              Agent Dev Kit (6 agents + 4 hooks + 3 commands)
└── .github/workflows/    CI (8 jobs, green)
```

---

## 🚀 Boshlash

### Talab qilingan vositalar
- Ubuntu 24.04 LTS / macOS 14+
- Python 3.12+ (`uv` deps manager)
- Node.js 20+ (`pnpm`)
- Docker + Docker Compose
- (Production) NVIDIA GPU + CUDA 12.4

### Lokal dev setup
```bash
# 1. Clone
git clone git@github.com:menarzullayev/attendance_project.git
cd attendance_project

# 2. Env
cp config/dev.env .env

# 3. Infrastructure
make services-up    # PG + Redis + MinIO Docker
docker compose -f deploy/monitoring/docker-compose.monitoring.yml up -d   # Optional

# 4. Deps + migrate + seed
make install
cd apps/backend && uv run alembic upgrade head
cd ../.. && uv run python scripts/seed_dev.py

# 5. Start (separate terminals)
make mock-yii2       # Port 9999
make backend         # Port 8000
make ai              # Celery GPU worker
make worker-sync     # Celery I/O worker
make beat            # Celery scheduler
make frontend        # Port 3000

# 6. Dashboards
# Frontend:     http://localhost:3000
# API docs:     http://localhost:8000/docs
# Django Admin: http://localhost:8001/admin
# Grafana:      http://localhost:3001 (admin/admin)
# Prometheus:   http://localhost:9090

# 7. Login (dev): admin@local.dev / Test1234!

# 8. Verify setup
uv run python scripts/verify_setup.py
```

### Testing
```bash
# Backend
cd apps/backend && uv run pytest tests/unit -v

# Frontend
pnpm --filter @sas/frontend test

# AI worker
cd apps/worker-ai && uv run pytest tests/ -v
```

### Production deploy
```bash
# systemd (PRIMARY)
sudo bash deploy/systemd/install.sh

# OR Docker Compose (ALTERNATIVE)
make switch ENV=production
docker compose -f deploy/docker/docker-compose.prod.yml up -d
```

---

## 🔧 Texnologiyalar

### Backend
- Python 3.12 + FastAPI 0.115 + Django 5
- SQLAlchemy 2.0 + Alembic + asyncpg + pgvector
- Pydantic v2 + pydantic-settings
- Celery 5.4 + Redis 7
- python-jose + passlib + bcrypt + Casbin
- Loguru (no `print()` ever)
- InsightFace + ONNX Runtime CUDA
- OpenCV (NVDEC GPU decode)
- WeasyPrint + openpyxl

### Frontend
- Next.js 15 + React 19 + TypeScript strict
- shadcn/ui + Radix + Tailwind + Framer Motion
- TanStack Query + Zustand + RHF/Zod
- Recharts + Sonner + Lucide
- SF Pro Display font

### Infrastructure
- PostgreSQL 16 + pgvector + Redis 7 + MinIO
- Nginx + Let's Encrypt
- systemd (PRIMARY) + Docker Compose (ALT)
- Prometheus 3 + Grafana 11 + Alertmanager
- GitHub Actions (self-hosted runner)

---

## 🎯 Standartlar

1. **Arxitektura:** Yagona Manba + Clean Architecture (enforced)
2. **Unumdorlik:** Heavy work async Celery'da
3. **Sifat:** `print()` taqiqlanadi → Loguru JSON
4. **UI/UX:** Apple-like (SF Pro fonts, spring easings, premium hissi)
5. **OPEX:** $0/oy (self-hosted everything)
6. **Git:** Direct push to main, pre-commit hook = quality gate

---

## 🛡️ Security

- TLS 1.3 + HSTS + CSP + Permissions-Policy
- JWT (RS256/HS256) + refresh rotation + Redis revocation
- bcrypt password hashing
- AES-256-GCM encryption for embeddings
- HMAC-SHA256 webhook verification
- Rate limiting (slowapi)
- Audit log middleware (all mutations)
- bandit + trivy security scans in CI

---

## 🤝 Hissa qo'shish

PR yo'q — `direct push to main` + pre-commit hook gate.

```bash
pre-commit install --hook-type pre-commit --hook-type commit-msg --hook-type pre-push
```

Conventional Commits: `feat(scope): description (SAS-T-XXXX)`

---

## 📞 Aloqa

- **Tech Lead:** s.narzullayev@tassvision.ai
- **GitHub:** [menarzullayev/attendance_project](https://github.com/menarzullayev/attendance_project)
- **Universitet:** [sammu.uz](https://sammu.uz)

---

## 📄 License

Proprietary — Samarqand Davlat Universiteti
