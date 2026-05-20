# ADR-001: Modular Monorepo + Clean Architecture

**Status:** ACCEPTED
**Sana:** 2026-05-20
**Mas'ul:** CTO

## Context

Loyiha bir nechta deployable artefaktdan iborat: backend API (FastAPI), admin panel (Django), frontend (Next.js), worker'lar (Celery). Kod ulashish, atomic commits, type-safety ehtiyojlari bor. Loyiha kelajakda kengayadi (1 → 100 kamera, 1 → ko'p edge node).

Texnik standart: **"Yagona Manba (Unified Source) + Clean Architecture"**.

## Decision

**Monorepo + Clean Architecture** tanlandi.

### Structure:
```
sammu-attendance/
├── apps/                    # deployable
│   ├── backend/             # Clean Arch layers (domain → use_cases → adapters → infrastructure)
│   ├── admin/
│   ├── frontend/
│   ├── worker-ai/
│   └── worker-sync/
├── packages/                # shared
│   ├── shared-types/        # codegen from OpenAPI
│   └── design-system/
└── tools/
```

### Tooling:
- **Turborepo** (monorepo orchestration, caching)
- **uv** yoki Poetry (Python deps)
- **pnpm** (frontend deps)

## Consequences

### Positive
- ✅ Atomic commits (backend + frontend bir PR'da o'zgaradi)
- ✅ Type sharing (OpenAPI → TypeScript codegen)
- ✅ Yagona CI/CD pipeline
- ✅ Yagona versioning
- ✅ Clean Architecture — testability, infrastructure'siz domain test qilish mumkin

### Negative
- ⚠ Turborepo o'rganish kerak (1-2 kun)
- ⚠ Repo katta bo'ladi (ammo `git sparse-checkout` bor)
- ⚠ Branch protection murakkabroq

## Alternatives Considered

### Multi-repo
- ❌ Atomic commits yo'q
- ❌ Type sharing qiyin (npm publish kerak)
- ❌ CI/CD takrori
- "Unified Source" standartiga zid

### Django apps monolith
- ❌ FastAPI'ni qo'shib bo'lmaydi (Q4 qarori bilan ziddiyatda)
- ❌ Frontend alohida deploy

### MVC classic
- ❌ Clean Architecture yo'q
- ❌ Testability past
- ❌ Standart talabga zid

## References
- Robert C. Martin, "Clean Architecture" (2017)
- [Turborepo docs](https://turborepo.com/)
- [MADR format](https://adr.github.io/madr/)
