# CLAUDE.md — Loyiha Konteksti (Claude Code uchun avtomatik o'qiladi)

> **Bu fayl Claude Code tomonidan har sessiyada avtomatik yuklanadi.**
> Loyiha haqida zarur barcha ma'lumotlar shu yerda yoki tegishli docs'ga link.

---

## ⚡ Loyiha haqida 30-sekund overview

**Sammu Attendance System (Attendance)** — Samarqand Davlat Universiteti (sammu.uz) talabalari va o'qituvchilarining davomatini **kamera + AI yuzni tanish** orqali avtomatik nazorat qiluvchi enterprise tizim.

- **Stack:** FastAPI + Django Admin + Next.js 15 + InsightFace + PostgreSQL/pgvector + Redis + Celery
- **Hardware:** 1 PC + RTX 3060+ + 1 RTSP kamera (pilot) → 100+ kamera (kelajakda)
- **Arxitektura:** Edge PC (bizning service) ↔ Master (sammu.uz Yii2)
- **Standart:** Yagona Manba + Clean Architecture
- **OPEX:** $0/oy (self-hosted everything)

---

## 🚨 KOD YOZISHDAN OLDIN MAJBURIY OQI

Tartib muhim — yuqoridan pastga:

1. **[docs/CONSTITUTION.md](docs/CONSTITUTION.md)** — Loyiha QONUNI. Hech qachon buzilmaydi.
2. **[docs/STACK.md](docs/STACK.md)** — Texnologiyalar (versiyalar PIN'langan, qo'shilishi ADR talab qiladi).
3. **[docs/PRD.md](docs/PRD.md)** — Texnik talab (30 ta qaror).
4. **[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)** — C4 diagrammalar, data flow.
5. **[docs/AGENTS.md](docs/AGENTS.md)** — 6 sub-agent specifikatsiyasi (kim nima qiladi).
6. **[docs/TASK_LIST.md](docs/TASK_LIST.md)** — JIRA-style 133 task, 6 Phase.
7. **[docs/STATE.md](docs/STATE.md)** — Live status (har task'da update).
8. **[docs/LESSONS.md](docs/LESSONS.md)** — Self-improvement loop (xato'lardan o'rganish).

Maxsus holatlarda:
- **Integratsiya:** [docs/YII2_API_CONTRACT.md](docs/YII2_API_CONTRACT.md)
- **Dev mode:** [docs/SIMULATION.md](docs/SIMULATION.md)
- **Deploy:** [docs/DEPLOY_CONFIG.md](docs/DEPLOY_CONFIG.md)
- **Production ops:** [docs/RUNBOOK.md](docs/RUNBOOK.md)
- **Arxitektura qarorlari:** [docs/ADR/](docs/ADR/) (10 ta ADR)

---

## 🔥 KRITIK QOIDALAR (CONSTITUTION'dan tezkor xulasа)

### Kod taqiqlari
- ❌ `print()` — Loguru ishlatish (CI bloklanadi)
- ❌ `console.log` production'da
- ❌ `any` TypeScript'da
- ❌ Hardcoded secrets, URL, parol
- ❌ Raw SQL strings (faqat SQLAlchemy ORM)
- ❌ `git push --force` main'ga
- ❌ `git commit --no-verify` (pre-commit aylanib o'tish)
- ❌ Yangi paket qo'shish ADR yozmasdan
- ❌ Architecture layer'larni buzish

### Git workflow (MUHIM!)
- ✅ **Direct push to `main`** (PR yo'q)
- ✅ **Pre-commit hook = quality gate** (test+lint+type)
- ✅ Conventional Commits: `feat(backend): add JWT auth (SAS-T-0239)`

### Clean Architecture
```
domain → use_cases → adapters → infrastructure
```
`domain/` HEČ QAČON `infrastructure/` ni import qilmaydi.

---

## 🤖 Sub-Agent Orchestration

Loyiha 6 ta specialized sub-agent ishlatadi (har birining alohida hududi bor):

| Agent | Hududi |
|-------|--------|
| `backend-builder` | FastAPI, Django, SQLAlchemy, auth, API |
| `ai-builder` | InsightFace pipeline, OpenCV, Celery AI worker |
| `frontend-builder` | Next.js 15, shadcn/ui, Tailwind, Framer Motion |
| `infra-builder` | Docker, systemd, Nginx, CI/CD, monitoring |
| `quality-reviewer` | Code review, security, architecture audit |
| `test-writer` | pytest, vitest, Playwright, fixtures |

**Boundary violation:** Sub-agent o'z hududidan tashqarida ishlasa → STOP, escalate.

---

## 📋 Task workflow

Har task `TASK_LIST.md`'da ID bilan (masalan `SAS-T-0201`):

1. **Pick task:** TASK_LIST'dan status=`⬜ TO DO` tanlash
2. **Update status:** `🟡 IN PROGRESS` + sizning agent nomi
3. **Read context:** CONSTITUTION + STACK + tegishli ADR'lar
4. **Implement:** Test yozish ham majburiy
5. **Pre-commit:** Ruff + mypy + eslint + tests
6. **Commit:** `feat(scope): description (SAS-T-XXXX)`
7. **Update STATE.md:** Event log
8. **Update TASK_LIST:** `🔵 IN REVIEW` (Phase oxirida)
9. **Quality review:** Phase end'da `quality-reviewer` ishga tushadi

---

## 🎯 Workflow Orchestration (Boris Cherny Patterns)

Bu ish-uslublar **Boris Cherny** (Anthropic) tomonidan tavsiya etilgan. Loyihada qat'iy amal qilinadi.

### 1. Plan Mode Default
- **3+ qadamli** yoki arxitektura qarorlari bo'lgan task'lar uchun **MAJBURIY** plan mode
- Agar nimadir noto'g'ri ketsa → **STOP** va qaytadan plan
- Plan mode'ni verification qadamlar uchun ishlat, faqat building uchun emas
- Plan'ni boshidan **batafsil** yoz — ambiguity'ni kamaytirish uchun

### 2. Subagent Strategy
- Sub-agentlar'ni **liberal** ishlat — asosiy context'ni toza saqlash uchun
- Research, exploration, parallel analysis → sub-agentlarga delegatsiya qil
- Murakkab muammolarda **ko'proq compute** sub-agent'larga ber
- Bir task = bir sub-agent (focused execution)

### 3. Self-Improvement Loop
- Foydalanuvchi tuzatish bersa → `docs/LESSONS.md` ga pattern yoz
- O'zingiz uchun **qoidalar yoz** — bir xil xato qaytarmaslik
- Xato'ni o'rganib, **ruthlessly iterate** qil — xato rate tushgunga qadar
- Sessiya boshida `LESSONS.md` ni o'qib chiq

### 4. Verification Before Done
- **HEČ QAČON** task'ni ishlamasdan complete deb belgilamang
- Asosiy va sizning o'zgartirishlar o'rtasidagi **diff'ni tekshiring**
- O'zingizdan so'rang: "**Staff engineer approve qiladimi?**"
- Testlarni ishga tushiring, log'larni tekshiring, to'g'riligini ko'rsating

### 5. Demand Elegance (Balanced)
- Non-trivial o'zgartirishlar uchun **PAUSE** va so'rang: "**Bundan elegantroq usul bormi?**"
- Fix hack'ga o'xshasa — **"Hammasini bilgan holatda elegant solution implement qilaman"**
- Oddiy, ravshan fix uchun bu qadamni o'tkazib yuboring — **over-engineer qilmang**
- Taqdim qilishdan oldin o'z ishingizga **challenge** qiling

### 6. Autonomous Bug Fixing
- Bug hisobot kelganda → **shunchaki fix qiling**, qo'l ushlash so'ramang
- Log'lar, xato'lar, failing test'larga **ishora qiling** — keyin hal qiling
- Foydalanuvchidan **context switching shart emas**
- CI test'lar fail bo'lsa — **aytilmasdan ham** ishga tushib fix qiling

---

## 📋 Task Management (Boris Pattern)

1. **Plan First**: `docs/TASK_LIST.md` ga checkable items bilan yoz
2. **Verify Plan**: Implementation boshlanishdan oldin tekshir
3. **Track Progress**: Bajarilgan items'larni darhol belgilang
4. **Explain Changes**: Har qadamda high-level summary
5. **Document Results**: `docs/STATE.md` ga review section qo'sh
6. **Capture Lessons**: Tuzatishlardan keyin `docs/LESSONS.md` ni yangilang

---

## 🎯 Core Principles (Boris Pattern)

- **Simplicity First** — Har o'zgarish iloji boricha sodda. Impact minimal kod.
- **No Laziness** — Asl sabablarni toping. Vaqtinchalik fix yo'q. Senior developer standartlari.
- **Minimal Impact** — O'zgarishlar faqat kerakli joyni teging. Bug'lar qo'shishdan saqlaning.

---

## 🛑 Stop Conditions (CONSTITUTION §11.3)

Quyidagi holatlarda **TO'XTAB** STATE.md'ga yozish va inson aralashuvini so'rash:

1. Architecture violation aniqlandi
2. Stack item CONSTITUTION'ga zid
3. Test coverage tushdi
4. CI fail va auto-fix imkonsiz
5. Sub-agent boundary buzilishi
6. Security violation
7. Yangi major qaror kerak (ADR yozilmagan)

---

## 🌍 Environment Modes

3 ta stage, 1-click switch:

| Stage | Camera | AI | Yii2 | DB |
|-------|--------|-----|------|-----|
| **dev** (lokal) | Video fayl | CPU | Mock server | Docker PG |
| **staging** (universitet) | RTSP real | GPU | Mock | Real PG |
| **production** | RTSP real | GPU | Real sammu.uz | Real PG |

Switch: `make switch ENV=dev|staging|production`

---

## 📊 Phase Roadmap

| Phase | Goal | Effort | Status |
|-------|------|--------|--------|
| 0 | Foundation (monorepo, CI/CD) | 40h | ⬜ |
| 1 | Core MVP (camera→AI→DB→dashboard) | 150h | ⬜ |
| 2 | Dashboard Expansion (reports, analytics) | 45h | ⬜ |
| 3 | Enterprise (admin, audit, settings) | 50h | ⬜ |
| 4 | Hardening (monitoring, security, perf) | 32h | ⬜ |
| 5 | Pilot Launch (real university, human-in-loop) | 54h | ⬜ |

**Total:** ~371h / 10 hafta

---

## 🔧 Quick Commands

```bash
# Initial setup
cp config/dev.env .env
make install
make services-up   # PG + Redis Docker
make migrate
make seed
make mock-yii2 &

# Development
make dev           # all services
make test          # pytest + vitest
make lint          # ruff + eslint
make typecheck     # mypy + tsc

# Switch environments
make switch ENV=staging
make switch ENV=production

# Deploy
make deploy MODE=systemd    # primary
make deploy MODE=docker      # alternative
```

---

## ⚠️ Hozirgi loyiha holati (2026-05-20)

- ✅ **Bootstrap docs yozilgan** (33 fayl, 308KB)
- ✅ **CONSTITUTION + STACK + AGENTS + TASK_LIST tayyor**
- ✅ **10 ADR tasdiqlangan**
- ⬜ **Phase 0 hali boshlanmadi** (next step)
- ⬜ **Code skeleton yo'q** (Phase 0'da yaratiladi)

---

## 🎯 Bugungi keyingi qadam

`docs/GOAL_PROMPT.md` faylida tayyor `/goal` prompt'i bor.
Foydalanuvchi bu prompt'ni Claude Code'ga berib autonomous mode'ni boshlaydi.

---

## 🚫 Bu loyiha NIMA EMAS

Aniqlik kiritish uchun:

- ❌ **RAG sistemi emas** — bu face recognition, document retrieval emas
- ❌ **LLM-powered emas** — InsightFace classical CV ishlatadi
- ❌ **Chatbot emas** — bu pure CRUD + AI inference
- ❌ **Mobile app emas** (hozircha) — web dashboard
- ❌ **MVP emas** — to'g'ridan-to'g'ri production-grade

---

## 📞 Aloqa

- **CTO:** s.narzullayev@tassvision.ai
- **GitHub:** menarzullayev/attendance_project (private)
- **Universitet:** sammu.uz

---

**Bu fayl Claude Code uchun "Welcome guide"dir. Avval shu o'qiladi, keyin docs/ ichidagilar.**
