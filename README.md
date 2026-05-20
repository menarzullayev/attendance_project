# Sammu Attendance System (SAS)

Samarqand Davlat Universiteti talabalari va o'qituvchilarining davomatini kamera + AI yuzni tanish orqali avtomatik nazorat qiluvchi enterprise tizim.

## Tezkor ma'lumot

- **Loyiha turi:** Monorepo (Turborepo + Clean Architecture)
- **Hardware:** 1 PC + RTX 3060+ + 1 RTSP kamera (pilot)
- **Stack:** FastAPI + Django Admin + Next.js 15 + InsightFace + PostgreSQL/pgvector + Redis + Celery
- **Status:** Implementatsiya boshlanish bosqichida

## Hujjatlar (kerakli o'qish tartibi)

| Fayl | Mavzu |
|------|-------|
| [`docs/PRD.md`](docs/PRD.md) | Texnik Topshiriq — to'liq talablar |
| [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) | Tizim arxitekturasi, diagrammalar |
| [`docs/ONBOARDING.md`](docs/ONBOARDING.md) | Yangi developer uchun qo'llanma |
| [`docs/ADR/`](docs/ADR/) | 30 ta arxitektura qarori |

## Loyiha tuzilishi (oxirgi maqsad)

```
sammu-attendance/
├── apps/
│   ├── backend/       # FastAPI (Clean Arch)
│   ├── admin/         # Django Admin
│   ├── frontend/      # Next.js 15
│   ├── worker-ai/     # Celery GPU worker
│   └── worker-sync/   # Celery sync worker
├── packages/
│   ├── shared-types/
│   └── design-system/
├── deploy/
│   ├── systemd/       # PRIMARY
│   └── docker/        # Dynamic alternative
└── docs/
```

## Texnologiyalar

### Backend
- Python 3.12, FastAPI, Django, SQLAlchemy 2, Alembic, Pydantic v2
- InsightFace (ArcFace), ONNX Runtime CUDA
- Celery 5 + Redis 7
- Loguru (no print!)

### Database
- PostgreSQL 16 + pgvector (primary)
- MySQL 8 + Faiss (dynamic alternative)

### Frontend
- Next.js 15 + TypeScript
- shadcn/ui + Tailwind + Framer Motion
- TanStack Query + Zustand + RHF/Zod

### DevOps
- systemd (primary) / Docker Compose (alt)
- GitHub Actions + Self-hosted Runner
- Prometheus + Grafana + Telegram alerts

## Standartlar

1. **Arxitektura:** Yagona manba + Clean Architecture
2. **Unumdorlik:** Heavy work — async Celery
3. **Sifat:** `print()` taqiqlanadi (CI gate'da bloklanadi) — Loguru JSON
4. **UI/UX:** Apple-like (SF Pro fonts, spring animations, premium hissi)
5. **OPEX:** Self-hosted everything, $0/oy operatsion xarajat

## Boshlash (kelajakda — kod yozilgandan keyin)

```bash
# Dev environment
make setup           # Initial dependencies
make dev             # Start all services (docker-compose dev mode)
make test            # Run pytest + vitest
make lint            # ruff + eslint
make deploy MODE=systemd   # Deploy to production
```

## Hozirgi status

- [x] PRD va Arxitektura tasdiqlandi (2026-05-20)
- [x] Texnologiya stack tanlandi
- [x] 30 ta arxitektura qaror qabul qilindi
- [ ] Phase 0: Foundation (monorepo init)
- [ ] Phase 1: Core MVP
- [ ] Phase 2: Dashboard expansion
- [ ] Phase 3: Enterprise features
- [ ] Phase 4: Hardening
- [ ] Phase 5: Pilot launch

## Aloqa

**Texnik mas'ul:** saidmurodnarzullayev@gmail.com
**Universitet:** sammu.uz (Samarqand Davlat Universiteti)

---

*Loyiha 2026-05-20'da CTO sessiyasida tasdiqlandi.*
