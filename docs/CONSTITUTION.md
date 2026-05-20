# CONSTITUTION — Sammu Attendance System

**STATUS:** ✅ APPROVED — Bu fayl loyiha "qonun"i. Hech qachon buzilmaydi.
**Versiya:** 1.0
**Sana:** 2026-05-20

> **MUHIM:** Bu fayl autonomous Claude sub-agentlari uchun MAJBURIY o'qiladi. Har bir kod yozishdan oldin bu fayl konsultatsiya qilinadi. Bu yerdagi qoidalar — IMMUTABLE LAW.

---

## §1. UMUMIY PRINSIPLAR

### §1.1 Yagona Manba (Single Source of Truth)
- **PRD.md** — biznes va talablar uchun yagona manba.
- **ARCHITECTURE.md** — texnik arxitektura uchun yagona manba.
- **STACK.md** — texnologiyalar uchun yagona manba.
- **TASK_LIST.md** — bajariladigan ishlar uchun yagona manba.
- **STATE.md** — ish progress uchun yagona manba (sub-agentlar yangilab boradi).

### §1.2 Clean Architecture (Dependency Inversion)
```
domain → use_cases → adapters → infrastructure
```
- `domain/` HEČ QAČON `infrastructure/` ni import qilmaydi.
- `use_cases/` faqat interfaces (adapters) ga bog'lanadi, concrete implementatsiyaga emas.
- Buzilish = PR REJECT (avtomatik).

### §1.3 Modularity
- Har feature alohida package. Cross-feature import — minimal.
- Public interface — `__init__.py` orqali export.
- Implicit dependency yo'q.

---

## §2. CODING STANDARTLARI

### §2.1 Python (Backend, Workers)

**MAJBURIY:**
- Python 3.12+
- `from __future__ import annotations` har faylda
- Type hints **HAR JOYDA** (mypy strict)
- Async/await default (sync I/O — taqiqlangan)
- Pydantic v2 — DTOs uchun
- SQLAlchemy 2.0 declarative — ORM uchun
- f-string log emas — `logger.bind(...)` ishlatish

**TAQIQLANGAN:**
- ❌ `print()` — CI bloklanadi (ruff T201)
- ❌ `logging.getLogger` — faqat `from loguru import logger`
- ❌ `except: pass` — bare except taqiqlangan
- ❌ `*` imports
- ❌ Raw SQL strings — faqat SQLAlchemy yoki parametrized
- ❌ Global mutable state
- ❌ `time.sleep` async code'da
- ❌ Hardcoded paths/URLs/secrets — `settings.py`'da

**MISOL — TO'G'RI:**
```python
from __future__ import annotations
from loguru import logger
from pydantic import BaseModel

class UserDTO(BaseModel):
    id: int
    full_name: str

async def fetch_user(user_id: int) -> UserDTO:
    logger.bind(user_id=user_id).info("Fetching user")
    ...
```

**MISOL — XATO (PR reject):**
```python
import logging
log = logging.getLogger(__name__)

def fetch_user(user_id):
    print(f"Fetching {user_id}")   # ❌ print
    log.info("Fetching")            # ❌ logging
    ...                              # ❌ no type hints
```

### §2.2 TypeScript (Frontend)

**MAJBURIY:**
- TypeScript strict mode (`strict: true`)
- Functional components only
- Server Components default, `'use client'` faqat kerak bo'lganda
- ESM imports (no require)
- Tailwind utility-first

**TAQIQLANGAN:**
- ❌ `any` type — `unknown` yoki proper type
- ❌ `console.log` production'da (only dev)
- ❌ Inline styles (`style={...}`) — Tailwind only
- ❌ Class components
- ❌ Default exports (named exports faqat)
- ❌ `useEffect` without deps array
- ❌ Direct DOM manipulation (no `document.querySelector`)

### §2.3 Comments
- Default: **kommentariy yozma**.
- Kommentariy yoz **faqat** WHY non-obvious bo'lganda.
- ❌ `# fetches the user from database` — kodning o'zi ko'rsatadi.
- ✅ `# Race condition workaround: pgvector HNSW concurrent inserts`

### §2.4 Naming
- Python: `snake_case` modules/files, `PascalCase` classes, `UPPER_CASE` constants
- TS: `camelCase` vars/functions, `PascalCase` components/types
- Files: kebab-case (`face-detector.py`, `user-card.tsx`)
- DB tables: `snake_case` plural (`users`, `recognition_events`)

---

## §3. ARCHITECTURE LAWS

### §3.1 Layer boundaries (Clean Arch)

| Layer | Import qila oladi | Hech qachon import qilmaydi |
|-------|-------------------|------------------------------|
| `domain/` | stdlib only | `infrastructure/`, `presentation/`, `adapters/`, `use_cases/` |
| `use_cases/` | `domain/`, `adapters/` (interfaces) | `infrastructure/`, `presentation/` |
| `adapters/` | `domain/` | `infrastructure/`, `presentation/`, `use_cases/` |
| `infrastructure/` | `domain/`, `adapters/` (implements), 3rd party libs | `use_cases/`, `presentation/` |
| `presentation/` | `domain/`, `use_cases/`, `adapters/` (DI) | `infrastructure/` (faqat DI orqali) |

### §3.2 Database
- **Single source schema:** Alembic migrations (`alembic/versions/`)
- Manual SQL — taqiqlangan (faqat migration uchun)
- Pgvector + MySQL/Faiss — har ikkalasi ishlashi shart (Dynamic Backend)
- Indexes — `alembic` migration'da
- Schema change → migration → review → merge

### §3.3 API
- REST + URL versioning (`/api/v1/`)
- Breaking change → yangi version (`/api/v2/`)
- Deprecation period: 3 oy minimum
- OpenAPI spec — FastAPI auto-generated (`/docs`)
- Response — Pydantic models (no dict)

### §3.4 Configuration
- Hammasi `.env` orqali
- `settings.py` — `pydantic-settings` BaseSettings
- Hardcoded URL/host/port — taqiqlangan
- Secrets — `.env` (gitignore'da)
- Production secrets — vault yoki env injection

---

## §4. FORBIDDEN ACTIONS

### §4.1 Git
- ❌ `git push --force` ga main/master
- ❌ `git reset --hard` shared branch'da
- ❌ `git commit --no-verify` (pre-commit hook'ni aylanib o'tish)
- ❌ `git rebase -i` (interactive)
- ❌ `.env`, `*.key`, `*.pem`, tokens committing
- ❌ Token/secret kodda hardcoded

### §4.1.1 Push policy (PR YO'Q)
- ✅ Direct push to `main` (pre-commit gated)
- ✅ Pre-commit hook = quality gate (lint + test + typecheck)
- ✅ Pre-commit fail → push bloklanadi → fix → qayta push
- ❌ `--no-verify` bilan aylanib o'tish QAT'IY TAQIQLANGAN
- ✅ Har commit conventional format: `<type>(<scope>): <description>`
- ✅ Commit kichik va atomik (1 commit = 1 logical change)

### §4.2 Code
- ❌ Commenting out code (delete qil)
- ❌ TODO/FIXME comments siz oxirgi PR'da (clean up before merge)
- ❌ Sleep/wait loops (use proper async)
- ❌ Magic numbers (`if x > 86400` — yo'q. `if x > SECONDS_IN_DAY` — ha)
- ❌ Boolean parameters (use enum: `Mode.DEV` not `is_dev=True`)
- ❌ Inheritance (>1 level) — composition preferred
- ❌ God classes (>500 lines) — split

### §4.3 Dependencies
- ❌ Yangi package qo'shish ADR yozmasdan
- ❌ Deprecated/unmaintained library
- ❌ License GPL/AGPL (commercial restrictions)
- ❌ Version range `^1.0.0` — pin exact (`==1.0.0`)
- ❌ npm `latest` yoki Python `*`

### §4.4 Security
- ❌ JWT secret hardcoded
- ❌ Password plaintext storage (bcrypt only)
- ❌ SQL injection (raw query)
- ❌ XSS (dangerouslySetInnerHTML)
- ❌ Open CORS (`*`)
- ❌ HTTP (always HTTPS)
- ❌ User input ishonish (validate everywhere)

---

## §5. TESTING RULES

### §5.1 Coverage gates (CI fails below)
- Backend: **≥80%** line coverage
- Frontend: **≥70%** line coverage
- Domain layer: **≥95%** (pure logic, easy to test)
- New code: **100%** covered

### §5.2 Test pyramid
- Unit 70% (no I/O)
- Integration 20% (testcontainers PG + Redis)
- E2E 10% (Playwright critical paths)

### §5.3 Test naming
```python
def test_<unit>_<scenario>_<expected_outcome>():
    # Arrange
    # Act
    # Assert
```

Example:
```python
def test_recognize_face_with_high_confidence_creates_event(): ...
def test_recognize_face_with_unknown_user_returns_none(): ...
```

### §5.4 Mocking
- Mock external services only (Yii2 API, RTSP camera)
- DON'T mock internal use cases (use real DB via testcontainers)
- `pytest-mock` (mocker.patch) preferred

---

## §6. SUB-AGENT RULES

### §6.1 Single Responsibility
Har sub-agent **faqat** o'z domainida ishlaydi (AGENTS.md ga qarang).

### §6.2 Communication
Sub-agentlar bir-biriga **fayllar orqali** gaplashadi:
- `STATE.md` — ish progress (har Phase oxirida update)
- `TASK_LIST.md` — task status
- `EVENTS.md` — muhim hodisalar
- ADR fayllari — qarorlar

### §6.3 Boundary Violations
- Backend agent frontend kod yozsa → `STATE.md`da xato qayd qil, parent agent'ga hisobot ber.
- AI agent DevOps deploy script yozsa → reject, return to orchestrator.

### §6.4 Conflict Resolution
- Ikki sub-agent bir faylni o'zgartirsa → orchestrator qaror beradi.
- Architecture conflict → ADR'larga qarang. Yo'q bo'lsa → yangi ADR yarating.

---

## §7. DOCUMENTATION RULES

### §7.1 ADR (Architecture Decision Record)
Yangi qaror = yangi ADR. Format: MADR (`docs/ADR/NNN-title.md`).

ADR yozish kerak bo'lgan vaqtlar:
- Yangi library/framework qo'shish
- Database schema o'zgarishi (major)
- API breaking change
- Performance trade-off
- Security trade-off

### §7.2 README
Har `apps/<name>/` ichida `README.md`:
- Apa qiladi
- Qanday run qilish
- Dependencies
- Env vars

### §7.3 Code comments
- Default: yo'q.
- Yoz faqat: WHY non-obvious, workaround, bug reference.

---

## §8. DEPLOYMENT RULES

### §8.1 Environment isolation
- `dev` — lokal, simulatsiya (video fayl, mock Yii2)
- `staging` — universitet test (real kamera, mock data)
- `production` — universitet live

### §8.2 Config switching
Bir o'zgartirish — `.env` faylida `ENVIRONMENT=production`. Kod aynan o'zgarmaydi.

### §8.3 Migration
- Database schema change → Alembic migration majburiy
- Forward + Backward migration
- Test on dev → staging → production

### §8.4 Rollback
Har deploy uchun rollback rejasi (RUNBOOK.md'da).

---

## §9. PERFORMANCE BUDGETS

### §9.1 Backend
- API endpoint p95: < 200ms
- DB query p95: < 50ms
- AI inference p95: < 50ms (GPU)
- Memory per worker: < 2GB

### §9.2 Frontend
- First Contentful Paint: < 1.5s
- Time to Interactive: < 3.0s
- Bundle size (gzipped): < 300KB initial
- Lighthouse score: ≥ 90

### §9.3 Database
- Connection pool: 20 (dev) / 50 (prod)
- Slow query log: > 100ms
- Indexes covered: 99% queries

---

## §10. INCIDENT POLICY

### §10.1 Severity levels
- **P0** — production down, all users impacted (< 15 min response)
- **P1** — major feature broken (< 1 hour response)
- **P2** — minor bug, workaround exists (< 24 hour)
- **P3** — improvement, low priority

### §10.2 Postmortem
P0/P1 → postmortem majburiy (24 hour ichida).
Postmortem blameless. Root cause + action items.

---

## §11. AUTONOMOUS MODE RULES (Claude /goal)

### §11.1 Phase Gates
Claude sub-agentlari Phase oxirida **avtomatik** quyidagilarni ishga tushiradi:
1. `code-reviewer` agent
2. `security-reviewer` agent (Phase 3+)
3. `ultra-reviewer` agent (Phase 4)
4. Tests + coverage check

Phase gate **muvaffaqiyatli** bo'lmasa → keyingi Phase BOSHLANMAYDI.

### §11.2 Self-validation
Har task complete bo'lganda:
- [ ] Tests yozilganmi?
- [ ] Coverage threshold bajarilganmi?
- [ ] Lint clean?
- [ ] Type-check clean?
- [ ] No `print()` / `console.log`?
- [ ] No hardcoded secrets?
- [ ] Documentation yangilanganmi?

### §11.3 Stop conditions
Claude **TO'XTAYDI** quyidagi hollarda:
1. Architecture violation aniqlandi
2. Stack item CONSTITUTION'ga zid
3. Test coverage tushib ketdi
4. CI fail bo'ldi va auto-fix imkonsiz
5. Sub-agent boundary buzilishi
6. Security violation

→ `STATE.md`ga incident yoziladi → inson aralashuvi (siz) so'raladi.

### §11.4 No silent changes
Har commit `git commit -m` aniq tushuntirish bilan. **Hech qachon** "fix" yoki "update" — concrete: `"fix(ai): handle ONNX session timeout in face detection"`.

---

## §12. APPROVAL & SIGN-OFF

Bu CONSTITUTION:
- ✅ APPROVED by CTO sessiyasida 2026-05-20
- ✅ Sub-agentlar uchun majburiy
- ⚠ O'zgartirish faqat yangi CTO sessiyasi orqali
- ⚠ Buzilish — code review reject

**End of Constitution.**
