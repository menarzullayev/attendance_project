# Onboarding Guide

**Maqsad:** Yangi developer 30 daqiqada kod yozishni boshlay olsin.

## 1. Loyiha haqida 60 sekund

Attendance = Sammu Attendance System. SamSU talabalari va o'qituvchilarining davomatini kamera + AI yuzni tanish orqali avtomatik nazorat qiluvchi tizim.

- **1 kamera + 1 PC (RTX 3060+)** — pilot
- **Edge node** — bizning PC; **Master** — sammu.uz Yii2
- Har kamera tanish → `recognition_events` ga yoziladi → batch sync sammu.uz'ga

## 2. Kerakli o'qish (priorityorder)

1. [`README.md`](../README.md) — umumiy overview (5 daqiqa)
2. [`PRD.md`](PRD.md) — to'liq talablar (15 daqiqa)
3. [`ARCHITECTURE.md`](ARCHITECTURE.md) — diagrammalar (10 daqiqa)
4. [`ADR/001-monorepo-clean-arch.md`](ADR/001-monorepo-clean-arch.md) — code structure
5. [`ADR/007-event-sourcing-attendance.md`](ADR/007-event-sourcing-attendance.md) — biznes logic

## 3. Dev environment setup

### Talab qilingan vositalar
```bash
# OS: Ubuntu 24.04 LTS / macOS 14+

# Python 3.12
sudo apt install python3.12 python3.12-venv

# uv (Python deps manager, Poetry'dan tezroq)
curl -LsSf https://astral.sh/uv/install.sh | sh

# Node.js 20 + pnpm
curl -fsSL https://get.pnpm.io/install.sh | sh

# Docker (optional, fallback)
sudo apt install docker.io docker-compose-v2

# CUDA 12.4 + cuDNN 9.x (RTX 3060+ ishlatish uchun)
# ...
```

### Initial setup (bir marta)

```bash
# Repo'ni klon qiling
git clone git@github.com:sammu/attendance_project.git
cd attendance_project

# Backend deps
cd apps/backend && uv sync && cd ../..

# Frontend deps
pnpm install

# .env tayyorlash
cp .env.example .env
# DB_HOST, REDIS_HOST, YII2_API_URL etc'ni to'ldiring

# Database (PostgreSQL + pgvector)
docker run -d --name attendance-pg \
  -e POSTGRES_PASSWORD=devpass \
  -p 5432:5432 \
  pgvector/pgvector:pg16

# Redis
docker run -d --name attendance-redis -p 6379:6379 redis:7-alpine

# Migrations
cd apps/backend && uv run alembic upgrade head && cd ../..

# Seed dev data (test users with photos)
uv run scripts/seed_dev.py
```

### Daily commands

```bash
make dev             # Start all services
make test            # pytest + vitest
make lint            # ruff + eslint
make typecheck       # mypy + tsc
make logs            # tail -f logs/*
make psql            # quick DB shell
make redis-cli       # redis shell
```

## 4. Coding standards

### Python (Backend)
- **No print()** — Loguru only (CI blocks)
- **Type hints majburiy** (mypy strict)
- **Async/await** everywhere (no sync blocking I/O)
- **Pydantic v2** for DTOs
- **SQLAlchemy 2.0** declarative
- **ruff** for lint + format
- **Docstrings:** Google style, only when non-obvious

### TypeScript (Frontend)
- **Strict mode** (`strict: true` in tsconfig)
- **No `any`** (use `unknown` or proper type)
- **Components** — functional + hooks only
- **shadcn/ui** komponentlardan boshlash (custom keyin)
- **Tailwind** — utility-first, no inline styles
- **Server Components** by default, `'use client'` faqat kerak bo'lganda

### Git Workflow
```
feature/xxx          → PR → main (squash merge)
hotfix/xxx           → urgent, fast review
chore/xxx            → maintenance
```

Branch protection: `main`'ga merge faqat green CI + 1 review bilan.

## 5. Architecture rules (Clean Arch)

```
domain/                ← NEVER imports infrastructure
use_cases/             ← imports domain + adapter interfaces
adapters/              ← interfaces only (ABCs)
infrastructure/        ← implements adapters (DB, Redis, AI, HTTP)
presentation/          ← imports use_cases (FastAPI routers)
```

**Red flag:** `from infrastructure import X` in `domain/` → ❌ reject PR

## 6. Testing rules

- Yangi feature → unit test majburiy
- Coverage threshold: backend 80%, frontend 70%
- Integration test — real PG + Redis (testcontainers)
- E2E test faqat critical paths (login, recognize, view today)

```bash
# Run with coverage
uv run pytest --cov=apps/backend --cov-report=html

# Frontend
pnpm vitest --coverage

# E2E
pnpm playwright test
```

## 7. Debug tips

### Logs
```bash
tail -f logs/app_$(date +%F).log | jq .   # JSON pretty
```

### DB queries
```bash
make psql
# \dt           — list tables
# \d users      — describe table
# SELECT count(*) FROM recognition_events WHERE seen_at >= CURRENT_DATE;
```

### Redis inspect
```bash
make redis-cli
# KEYS attendance:*
# SUBSCRIBE attendance.events
```

### Camera RTSP test
```bash
ffplay rtsp://camera-ip:554/stream
```

## 8. PR checklist

Quyidagilarni majburiy qiling:
- [ ] Yangi kod uchun test yozildi
- [ ] `make lint` o'tdi (no warnings)
- [ ] `make typecheck` o'tdi
- [ ] `make test` o'tdi
- [ ] Migration kerak bo'lsa, `alembic revision` ishlatildi
- [ ] Documentation yangilandi (ADR yoki README)
- [ ] No `print()` ishlatildi (Loguru only)
- [ ] No `console.log` ishlatildi (productionda)
- [ ] No hardcoded secrets (env vars'da)
- [ ] Conventional Commits format

## 9. Kerakli kontaktlar

- **Tech Lead:** saidmurodnarzullayev@gmail.com
- **DevOps:** (TBD)
- **Yii2 team:** (TBD)
- **Universitet IT:** (TBD)

## 10. Boshlash uchun kichik task

Yangi developer uchun:
1. `apps/backend/domain/value_objects/confidence.py` — `Confidence` VO yozing (0-1 doirasida)
2. Unit test yozing
3. Mavjud `RecognitionEvent` entity'siga ulang
4. PR oching

Bu — siz `domain/` qatlamida ishlash, test yozish va PR jarayonidan o'tishni o'rganasiz.

---

**Onboarding savollari uchun:** `#attendance-dev` Telegram guruh.
