# STACK — Texnologiyalar Manifesti (STRICT)

**STATUS:** ✅ APPROVED — Bu fayldagi versiyalar va kutubxonalar **MAJBURIY**. Boshqasini ishlatish — PR REJECT.

> **Qoidalar:**
> - Yangi kutubxona qo'shilishi faqat **ADR yozilgandan keyin**.
> - Versiyalar PIN'langan (exact version, no `^`, no `~`).
> - Deprecated/abandonware'lar taqiqlangan.

---

## 1. BACKEND (apps/backend, apps/admin, apps/worker-*)

### 1.1 Runtime
| Package | Version | Sabab |
|---------|---------|-------|
| Python | **3.12.7** | Modern async, type hints, performance |
| uv | **0.4.18** | Poetry'dan tez |

### 1.2 Web Framework
| Package | Version |
|---------|---------|
| `fastapi` | `0.115.6` |
| `uvicorn[standard]` | `0.32.1` |
| `gunicorn` | `23.0.0` (prod runner) |
| `pydantic` | `2.10.3` |
| `pydantic-settings` | `2.7.0` |

### 1.3 ORM + Database
| Package | Version |
|---------|---------|
| `sqlalchemy` | `2.0.36` |
| `alembic` | `1.14.0` |
| `asyncpg` | `0.30.0` (PostgreSQL) |
| `aiomysql` | `0.2.0` (MySQL dynamic) |
| `pgvector` | `0.3.6` |

### 1.4 Task Queue + Cache
| Package | Version |
|---------|---------|
| `celery` | `5.4.0` |
| `redis` | `5.2.1` (client) |
| `flower` | `2.0.1` (Celery monitoring) |

### 1.5 AI / Computer Vision
| Package | Version |
|---------|---------|
| `insightface` | `0.7.3` |
| `onnxruntime-gpu` | `1.20.1` |
| `opencv-python` | `4.10.0.84` |
| `numpy` | `1.26.4` |
| `faiss-cpu` | `1.9.0` (MySQL fallback) |

### 1.6 Logging
| Package | Version |
|---------|---------|
| `loguru` | `0.7.3` |

### 1.7 Auth + Security
| Package | Version |
|---------|---------|
| `python-jose[cryptography]` | `3.3.0` |
| `passlib[bcrypt]` | `1.7.4` |
| `casbin` | `1.36.3` (RBAC) |
| `cryptography` | `44.0.0` |
| `slowapi` | `0.1.9` (rate limit) |

### 1.8 Django (admin only)
| Package | Version |
|---------|---------|
| `Django` | `5.1.4` |
| `djangorestframework` | `3.15.2` |
| `django-celery-beat` | `2.7.0` |

### 1.9 HTTP Client
| Package | Version |
|---------|---------|
| `httpx[http2]` | `0.28.1` |

### 1.10 Testing
| Package | Version |
|---------|---------|
| `pytest` | `8.3.4` |
| `pytest-asyncio` | `0.25.0` |
| `pytest-cov` | `6.0.0` |
| `pytest-mock` | `3.14.0` |
| `testcontainers` | `4.9.0` |
| `factory-boy` | `3.3.1` |
| `httpx` | (already listed) |
| `fakeredis` | `2.26.1` |

### 1.11 Code Quality
| Package | Version |
|---------|---------|
| `ruff` | `0.8.4` (lint + format) |
| `mypy` | `1.13.0` |
| `bandit` | `1.8.0` (security) |

---

## 2. FRONTEND (apps/frontend)

### 2.1 Core
| Package | Version |
|---------|---------|
| `next` | `15.1.0` |
| `react` | `19.0.0` |
| `react-dom` | `19.0.0` |
| `typescript` | `5.7.2` |

### 2.2 Styling + UI
| Package | Version |
|---------|---------|
| `tailwindcss` | `3.4.17` |
| `@radix-ui/react-*` | latest (per shadcn requirements) |
| `class-variance-authority` | `0.7.1` |
| `clsx` | `2.1.1` |
| `tailwind-merge` | `2.5.5` |
| `lucide-react` | `0.469.0` |
| `next-themes` | `0.4.4` |
| `framer-motion` | `11.15.0` |
| `sonner` | `1.7.1` |

### 2.3 State + Data
| Package | Version |
|---------|---------|
| `@tanstack/react-query` | `5.62.10` |
| `zustand` | `5.0.2` |
| `react-hook-form` | `7.54.2` |
| `@hookform/resolvers` | `3.9.1` |
| `zod` | `3.24.1` |

### 2.4 Charts
| Package | Version |
|---------|---------|
| `recharts` | `2.15.0` |

### 2.5 Realtime
| Package | Version |
|---------|---------|
| native WebSocket (no library) | - |
| Optional: `partysocket` | `1.0.2` (reconnect) |

### 2.6 Testing
| Package | Version |
|---------|---------|
| `vitest` | `2.1.8` |
| `@testing-library/react` | `16.1.0` |
| `@playwright/test` | `1.49.1` |
| `msw` | `2.7.0` |

### 2.7 Code Quality
| Package | Version |
|---------|---------|
| `eslint` | `9.17.0` |
| `eslint-config-next` | `15.1.0` |
| `prettier` | `3.4.2` |

---

## 3. INFRASTRUCTURE

### 3.1 Database
| Component | Version |
|-----------|---------|
| PostgreSQL | **16.6** |
| pgvector ext | **0.8.0** |
| MySQL (alt) | 8.4 LTS |
| Redis | **7.4** |

### 3.2 Reverse Proxy
| Component | Version |
|-----------|---------|
| Nginx | **1.27** (or Caddy 2.8) |
| Let's Encrypt | certbot 3.1 |

### 3.3 Deployment
| Component | Version |
|-----------|---------|
| systemd | OS native (Ubuntu 24.04) |
| Docker | 27.4 (alt) |
| Docker Compose | v2.32 (alt) |

### 3.4 Monitoring
| Component | Version |
|-----------|---------|
| Prometheus | **3.0** |
| Grafana | **11.4** |
| node_exporter | 1.8 |
| postgres_exporter | 0.16 |

### 3.5 CI/CD
| Component | Version |
|-----------|---------|
| GitHub Actions | latest runners (ubuntu-24.04) |

---

## 4. MONOREPO TOOLING

| Package | Version |
|---------|---------|
| `turbo` | `2.3.3` |
| `pnpm` | `9.15.0` |
| `make` | system |

---

## 5. STRICT RULES

### 5.1 NO add without ADR
Yangi paket qo'shilsa → ADR yozilishi shart (`docs/ADR/NNN-add-<pkg>.md`).

### 5.2 NO version drift
- `pyproject.toml` / `package.json` — exact versions.
- Lock files committed (`uv.lock`, `pnpm-lock.yaml`).
- Dependabot weekly PRs.

### 5.3 NO alternative for same purpose
- Bitta logger: loguru (no standard logging).
- Bitta validator: pydantic v2 (no marshmallow).
- Bitta ORM: SQLAlchemy 2.0 (no SQLModel, no Django ORM in FastAPI side).
- Bitta state: Zustand (no Redux, no Jotai).
- Bitta server state: TanStack Query (no SWR).

### 5.4 NO ChatGPT-style stack additions
- ❌ Socket.IO (use native WS)
- ❌ Axios (use fetch + ky)
- ❌ Moment.js (use date-fns)
- ❌ Lodash (use native ES + utility functions)
- ❌ jQuery (legacy)

---

## 6. UPGRADE POLICY

- **Patch** (X.Y.Z → X.Y.Z+1): Auto-merge dependabot
- **Minor** (X.Y.0 → X.Y+1.0): Review, test, merge
- **Major** (X.0.0 → X+1.0.0): ADR yozilishi shart, migration plan

---

## 7. LICENSE WHITELIST

| Allowed | Description |
|---------|-------------|
| MIT | Permissive |
| Apache 2.0 | Permissive |
| BSD 2/3-Clause | Permissive |
| ISC | Permissive |
| Mozilla Public License 2.0 | Weak copyleft (file-level) |

| Forbidden | Reason |
|-----------|--------|
| GPL (any version) | Strong copyleft |
| AGPL | Strong copyleft + network |
| Commercial-only | OPEX violation |

**End of Stack.**
