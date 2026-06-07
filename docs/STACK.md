# STACK — Texnologiyalar Manifesti (STRICT)

> **CURRENT STATE (2026-06-08):** Single-process FastAPI. SQLite dev'da, PostgreSQL prod'da.
> No Celery. No Redis. No Django Admin. No Next.js frontend.
> Production `apps/backend/pyproject.toml` source-of-truth.

**STATUS:** ✅ APPROVED — Bu fayldagi versiyalar va kutubxonalar **MAJBURIY**. Boshqasini ishlatish — PR REJECT.

> **Qoidalar:**
> - Yangi kutubxona qo'shilishi faqat **ADR yozilgandan keyin**.
> - Versiyalar PIN'langan (exact version, no `^`, no `~`).
> - Deprecated/abandonware'lar taqiqlangan.

---

## 1. BACKEND (apps/backend)

### 1.1 Runtime
| Package | Version | Sabab |
|---------|---------|-------|
| Python | **3.12.7** | Modern async, type hints, performance |
| uv | **0.11+** | Fast package manager |

### 1.2 Web Framework
| Package | Version |
|---------|---------|
| `fastapi` | `0.115.6` |
| `uvicorn[standard]` | `0.32.1` |
| `pydantic` | `2.10.3` |
| `pydantic-settings` | `2.7.0` |
| `slowapi` | `0.1.9` (rate limit) |

### 1.3 ORM + Database
| Package | Version |
|---------|---------|
| `sqlalchemy` | `2.0.36` |
| `alembic` | `1.14.0` |
| `aiosqlite` | `0.21.0` (dev/staging) |
| `asyncpg` | `0.30.0` (PostgreSQL prod) |

### 1.4 AI / Computer Vision
| Package | Version |
|---------|---------|
| `insightface` | `0.7.3` |
| `onnxruntime-gpu` | `1.20.1` |
| `opencv-python` | `4.10.0.84` |
| `numpy` | `1.26.4` |
| `faiss-cpu` | `1.9.0` (vector search, in-process) |

### 1.5 Logging
| Package | Version |
|---------|---------|
| `loguru` | `0.7.3` |

### 1.6 HTTP Client
| Package | Version |
|---------|---------|
| `httpx` | `0.28.1` |

### 1.7 Testing
| Package | Version |
|---------|---------|
| `pytest` | `8.3.4` |
| `pytest-cov` | `6.0.0` |
| `factory-boy` | `3.3.1` |

### 1.8 Code Quality
| Package | Version |
|---------|---------|
| `ruff` | `0.8.4` (lint + format) |
| `mypy` | `1.13.0` |
| `bandit` | `1.8.0` (security) |

---

## 2. INFRASTRUCTURE

### 2.1 Database
| Component | Version |
|-----------|---------|
| SQLite | 3.x (bundled, all environments) |

### 2.2 Reverse Proxy
| Component | Version |
|-----------|---------|
| Nginx | **1.27** |
| Let's Encrypt | certbot 3.1 |

### 2.3 Deployment
| Component | Version |
|-----------|---------|
| systemd | OS native (Ubuntu 24.04) — **birlamchi** |
| Docker | 27.4 (dev services: PG only) |

### 2.4 Monitoring
| Component | Version |
|-----------|---------|
| Prometheus | **3.0** |
| Grafana | **11.4** |
| node_exporter | 1.8 |

### 2.5 CI/CD
| Component | Version |
|-----------|---------|
| GitHub Actions | latest runners (ubuntu-24.04) |

---

## 3. TOOLING

| Package | Version |
|---------|---------|
| `make` | system |

---

## 4. STRICT RULES

### 4.1 NO add without ADR
Yangi paket qo'shilsa → ADR yozilishi shart (`docs/ADR/NNN-add-<pkg>.md`).

### 4.2 NO version drift
- `pyproject.toml` — exact versions.
- Lock files committed (`uv.lock`).

### 4.3 NO alternative for same purpose
- Bitta logger: loguru (no standard logging).
- Bitta validator: pydantic v2 (no marshmallow).
- Bitta ORM: SQLAlchemy 2.0.
- Bitta vector store: FAISS in-process (no pgvector, no Pinecone).
- Bitta event bus: asyncio Queue in-process (no Redis Pub/Sub, no Kafka).

### 4.4 EXPLICITLY REMOVED (do not re-add without ADR)
- ❌ Celery (replaced by asyncio tasks)
- ❌ Redis (replaced by in-process event_bus)
- ❌ Django / DRF (removed — no admin UI needed)
- ❌ Next.js frontend (removed — API-only for pilot)
- ❌ flower (no Celery)
- ❌ pgvector (FAISS used instead, in-process)
- ❌ PostgreSQL (SQLite sufficient for 2-10K users, no network overhead)
- ❌ asyncpg (no PostgreSQL = no asyncpg needed)

---

## 5. UPGRADE POLICY

- **Patch** (X.Y.Z → X.Y.Z+1): Auto-merge dependabot
- **Minor** (X.Y.0 → X.Y+1.0): Review, test, merge
- **Major** (X.0.0 → X+1.0.0): ADR yozilishi shart, migration plan

---

## 6. LICENSE WHITELIST

| Allowed | Description |
|---------|-------------|
| MIT | Permissive |
| Apache 2.0 | Permissive |
| BSD 2/3-Clause | Permissive |
| ISC | Permissive |

| Forbidden | Reason |
|-----------|--------|
| GPL (any version) | Strong copyleft |
| AGPL | Strong copyleft + network |
| Commercial-only | OPEX violation |

**End of Stack.**
