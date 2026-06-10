# ADR-004: FastAPI + Django Admin Hybrid

**Status:** PARTIALLY SUPERSEDED (2026-06-06 — Django Admin olib tashlandi, faqat FastAPI qoldi)
**Sana:** 2026-05-20

> **2026-06-06 UPDATE:** Django Admin o'rnatilmadi — pilot uchun admin UI kerak emas.
> Faqat FastAPI qoldi. Bu ADR faqat FastAPI qismi uchun hali to'g'ri.

## Context

Backend framework tanlash kerak:
- AI heavy workload (Python kerak)
- Real-time API
- Admin panel kerak

Variantlar: FastAPI / Django (DRF) / Hybrid / Flask.

## Decision

**Hybrid:** FastAPI (public API + realtime) + Django (admin only).

### Roles
- **FastAPI** (`apps/backend/`): public REST + WebSocket. Async, type-safe, OpenAPI auto.
- **Django** (`apps/admin/`): faqat internal admin UI. ORM bridge (SQLAlchemy models orqali).

## Consequences

### Positive
- ✅ Eng tez API (FastAPI) — sizning "bir zumda" standartingiz
- ✅ Tayyor admin panel (Django)
- ✅ Async + type-safe + Pydantic native
- ✅ Ikkala dunyoning eng yaxshisi

### Negative
- ⚠ 2 ta framework boshqarish
- ⚠ Models'ni SQLAlchemy'da yozamiz, Django'ga bridge orqali ko'rsatamiz
- ⚠ Auth — ikkitasida ham alohida (lekin shared JWT principle)

### Models strategy
- **Source of truth:** SQLAlchemy + Alembic
- **Django views:** SQLAlchemy models'ni `inspectdb`-like usulda o'qiydi
- **Migration:** faqat Alembic (Django migrations disabled)

## Alternatives Considered

### Pure FastAPI
- ❌ Admin panel'ni 0'dan yozish (3-4 hafta qo'shimcha)
- ❌ shadcn admin'ga investitsiya — frontend resursni eyadi

### Pure Django + DRF
- ❌ Sync-by-default (async qiyin)
- ❌ AI integratsiya og'irroq
- ❌ "Bir zumda" standartiga zid

### Flask + custom
- ❌ Modern emas
- ❌ Boilerplate ko'p

## References
- ADR-001 (Monorepo)
- STACK.md §1
