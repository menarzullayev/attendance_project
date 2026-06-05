# 🧪 Lokal Sinov Qo'llanma

> Sammu Attendance System'ni lokal PC'da sinab ko'rish uchun batafsil qo'llanma.

## ⚡ Tezkor start (1 buyruq)

```bash
cd /home/nsn/Workspace/sammu/attendance_project
bash scripts/local_setup.sh
```

Bu skript hammasini avtomatik bajaradi:
- ✅ Toollarni tekshiradi (Python, Node, Docker, ffmpeg)
- ✅ Yo'q bo'lsa `uv` o'rnatadi
- ✅ `.env` faylni yaratadi
- ✅ Docker (PG + Redis + MinIO) ko'taradi
- ✅ Python deps install qiladi
- ✅ Node deps install qiladi
- ✅ Database migrate qiladi
- ✅ Seed data quyadi
- ✅ Sample video + test face'larini generatsiya qiladi

**Vaqt:** ~5-15 daqiqa (internet tezligiga qarab — InsightFace model 250MB)

---

## 📋 Talab qilingan vositalar

| Tool | Tekshirish | O'rnatish |
|------|-----------|-----------|
| Python 3.12+ | `python3 --version` | `sudo apt install python3.12` |
| Node.js 20+ | `node --version` | https://nodejs.org |
| pnpm 9+ | `pnpm --version` | `curl -fsSL https://get.pnpm.io/install.sh \| sh` |
| Docker | `docker --version` | https://docs.docker.com/engine/install/ |
| ffmpeg | `ffmpeg -version` | `sudo apt install ffmpeg` |
| uv | `uv --version` | `curl -LsSf https://astral.sh/uv/install.sh \| sh` |

---

## 🔄 Manual qadamlar (skript ishlamasa)

### 1. `.env` setup
```bash
cp config/dev.env .env
```

### 2. Docker services
```bash
docker compose -f deploy/docker/docker-compose.yml up -d
# PostgreSQL :5432, Redis :6379, MinIO :9000
```

### 3. Python deps
```bash
# Backend
cd apps/backend && uv sync && cd ../..

# Worker AI
cd apps/worker-ai && uv sync && cd ../..

# Worker Sync
cd apps/worker-sync && uv sync && cd ../..

# Django Admin
cd apps/admin && uv sync && cd ../..
```

### 4. Node deps
```bash
pnpm install
```

### 5. Database migrate + seed
```bash
cd apps/backend && PYTHONPATH=. uv run alembic upgrade head && cd ../..
PYTHONPATH=apps/backend uv run --project apps/backend python scripts/seed_dev.py
```

### 6. Test fixtures
```bash
PYTHONPATH=apps/backend uv run --project apps/backend python scripts/generate_test_fixtures.py
```

---

## 🚀 Servislarni ishga tushirish

**6 ta alohida terminal'da:**

```bash
# Terminal 1: Mock Yii2 (port 9999)
make mock-yii2

# Terminal 2: FastAPI Backend (port 8000)
make backend

# Terminal 3: AI Worker (Celery)
make ai

# Terminal 4: Sync Worker (Celery)
make worker-sync

# Terminal 5: Celery Beat (Scheduler)
make beat

# Terminal 6: Next.js Frontend (port 3000)
make frontend
```

**Yoki bitta `tmux` session bilan:**
```bash
tmux new-session -d -s attendance "make mock-yii2"
tmux split-window -t attendance "make backend"
tmux split-window -t attendance "make ai"
tmux split-window -t attendance "make worker-sync"
tmux split-window -t attendance "make beat"
tmux split-window -t attendance "make frontend"
tmux attach -t attendance
```

---

## 🌐 Web interfeyslar

| URL | Maqsad | Login |
|-----|--------|-------|
| http://localhost:3000 | Asosiy dashboard | `admin@local.dev` / `Test1234!` |
| http://localhost:8000/docs | FastAPI Swagger | — |
| http://localhost:8001/admin | Django Admin | superuser yaratish: `python manage.py createsuperuser` |
| http://localhost:9999/docs | Mock Yii2 | — |

**Monitoring (ixtiyoriy):**
```bash
docker compose -f deploy/monitoring/docker-compose.monitoring.yml up -d
```
| URL | Maqsad |
|-----|--------|
| http://localhost:9090 | Prometheus |
| http://localhost:3001 | Grafana (admin/admin) |
| http://localhost:9093 | Alertmanager |

---

## 🧪 Sinovlar

### Backend tests
```bash
cd apps/backend && uv run pytest tests/unit -v
```

### Frontend tests
```bash
pnpm --filter @attendance/frontend test
```

### Setup verification
```bash
uv run --project apps/backend python scripts/verify_setup.py
```

### Manual API test
```bash
# Health check
curl http://localhost:8000/api/v1/health

# Login
curl -X POST http://localhost:8000/api/v1/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email":"admin@local.dev","password":"Test1234!"}'

# List users (mock Yii2)
curl http://localhost:9999/api/v1/users
```

---

## ⚠️ Ma'lum cheklovlar (lokal sinov)

### 1. **Test yuzlar — CARTOON, real emas**
`generate_test_fixtures.py` skripti animatsiya yuzlari yaratadi. **InsightFace ularni real yuz deb tanimasligi mumkin** (false detection rate).

**Yechim:**
- O'z fotoaparatingiz orqali 5-10 ta haqiqiy yuz fotosi oling
- `tests/fixtures/sample_faces/` ga joyla
- `make ai` qayta ishga tushiring

### 2. **InsightFace model yuklash**
Birinchi runda ~250MB model GitHub'dan tortib olinadi. Internet sekin bo'lsa, vaqt ketadi (~5-10 daq).

### 3. **GPU ixtiyoriy**
- `.env`'da `AI_DEVICE=cpu` (default dev) → CPU'da ishlaydi (~150ms/frame)
- GPU'da: `AI_DEVICE=cuda` (production) → ~10ms/frame

### 4. **Mock Yii2 = haqiqiy emas**
200 ta fake user/talaba. Production'da real `sammu.uz` API'siga ulanadi.

### 5. **Real-time event yo'q (model'gacha)**
Pipeline ishlab boshlaganda real-time `/live` sahifasida event'lar paydo bo'ladi.

---

## 🔧 Troubleshooting

### `uv: command not found`
```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
source ~/.bashrc  # yoki yangi terminal oching
```

### `docker compose` ishlamayapti
```bash
# Eski versiya:  docker-compose
# Yangi versiya: docker compose
```

### PostgreSQL ulanish xatosi
```bash
docker compose -f deploy/docker/docker-compose.yml ps
# `postgres` status `healthy` bo'lishi kerak
docker compose -f deploy/docker/docker-compose.yml logs postgres
```

### Frontend "Module not found"
```bash
pnpm install --no-frozen-lockfile
```

### AI worker boshqarish: "no module 'insightface'"
```bash
cd apps/worker-ai && uv sync --extra gpu  # yoki uv sync (CPU only)
```

### Port band (5432, 6379, 8000, 3000)
```bash
sudo lsof -i :5432   # qaysi process ishlatayotganini ko'rish
docker compose -f deploy/docker/docker-compose.yml down  # Docker'ni o'chiring
```

### "permission denied" .claude/hooks ishga tushirilganda
```bash
chmod +x .claude/hooks/*.sh
```

---

## 📊 Sinov senariolari

### Senariy 1: Login flow
1. http://localhost:3000 → "Login" tugmasi
2. `admin@local.dev` / `Test1234!`
3. Dashboard ochilishi kerak (4 KPI card)
4. `/users` ga o'tib, mock Yii2'dan 200 fake user'ni ko'rish

### Senariy 2: AI Pipeline (kamerasiz)
1. `make ai` ishga tushganini tekshiring
2. AI worker `tests/fixtures/sample_streams/main_gate.mp4` ni o'qiydi
3. Har 0.2 sek frame'ni Celery'ga jo'natadi
4. http://localhost:3000/live sahifasida event'lar paydo bo'lishi kerak (cartoon yuzlar uchun random match — past confidence)

### Senariy 3: Reports
1. `/reports` sahifa
2. Sana belgilang (bugun)
3. Format: PDF
4. "Generatsiya qilish"
5. Job status real-time progress bar
6. Tugaganda "Yuklab olish" → PDF fayl

### Senariy 4: Analytics
1. `/analytics` sahifa
2. Daily trends chart (oxirgi 30 kun)
3. Hourly distribution
4. Role breakdown (talaba/o'qituvchi nisbati)

### Senariy 5: WebSocket realtime
1. `/live` sahifa ochiq
2. Backend log'larida `WS connected` ko'rinishi kerak
3. AI har face tanish'da → Redis Pub/Sub → WebSocket → frontend'ga event push

---

## 🛑 Tozalash (loyiha sinov tugagach)

```bash
# Docker services o'chirish
docker compose -f deploy/docker/docker-compose.yml down -v

# Python venvlar o'chirish
make clean

# Hammasi (Docker volumes + caches)
make reset
```

---

## ✅ Tayyorlik tekshirish

```bash
uv run --project apps/backend python scripts/verify_setup.py
```

Bu skript 25 ta tekshiruv o'tkazadi:
- Environment fayllar ✓
- Servislar (PG, Redis, MinIO, backend, frontend) ✓
- Tools (Python, uv, pnpm, Docker) ✓
- Project structure ✓
- Documentation ✓

---

## 💬 Yordam

Muammo paydo bo'lsa:
1. `docs/RUNBOOK.md` ga qarang
2. Backend log: `tail -f logs/app_*.log | jq .`
3. Frontend log: terminal'da `make frontend` chiqishi
4. Worker log: terminal'da `make ai` chiqishi

**📞 Aloqa:** s.narzullayev@tassvision.ai
