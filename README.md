# Sammu Attendance System

> Samarqand Davlat Universiteti xodimlarining davomatini  
> **RTSP kamera + AI yuzni tanish** orqali real vaqtda avtomatik nazorat qiluvchi tizim.

---

## Qisqacha

| | |
|---|---|
| **AI** | InsightFace (RetinaFace + ArcFace R50) + numpy cosine search |
| **Backend** | FastAPI — kamera, AI, sync — **bitta jarayon** |
| **DB** | SQLite (fayl asosida, server kerak emas) |
| **Hardware** | 1 PC · RTX 3060+ (tavsiya) · 1–2 RTSP kamera |
| **O'rnatish** | `sudo apt install ./attendance_1.0.0_amd64.deb` |
| **Avtomatik** | Tizim yoqilganda systemd orqali o'zi ishga tushadi |

---

## Arxitektura

```
RTSP kamera (kirish)                RTSP kamera (chiqish) [ixtiyoriy]
       │                                      │
       └──────────── FastAPI jarayon ─────────┘
                     │   │    │
            camera_loop  │  camera_loop
                         │
                   ai_worker_loop
                   (GPU inference)
                   RetinaFace detect
                   ArcFace R50 embed
                   numpy cosine similarity
                         │
                  recognition_events
                         │
                  sync_worker_loop
                  (har 60 soniyada)
                         │
                  sammu.uz visit-api
```

Bitta `uvicorn` jarayon ichida 4 ta `asyncio` task:
- `camera-1` — kirish kamerasi (RTSP yoki video fayl)
- `camera-2` — chiqish kamerasi (ixtiyoriy)
- `ai-worker` — GPU inference (ThreadPoolExecutor)
- `sync-worker` — sammu.uz ga event yuborish

---

## Talablar

| | |
|---|---|
| **OS** | Ubuntu 22.04 yoki 24.04 LTS |
| **GPU** | NVIDIA RTX 3060+ (CPU rejimi ham ishlaydi) |
| **RAM** | 8 GB minimum |
| **Internet** | Faqat o'rnatishda kerak |
| **Huquq** | `sudo` |

---

## O'rnatish

### Tavsiya etilgan usul — `.deb` paket

```bash
# 1. Paketni yuklab oling yoki USB orqali ko'chiring
sudo apt install ./attendance_1.0.0_amd64.deb
```

`apt` avtomatik bajaradi:
- Python 3.12 va barcha kutubxonalarni o'rnatadi
- SQLite database va migratsiyalarni ishga tushiradi
- `attendance-api` systemd service qo'shadi va ishga tushiradi

**Kamerani sozlash:**
```bash
sudo nano /opt/attendance/.env
# → CAMERA_1_SOURCE=rtsp://LOGIN:PAROL@KAMERA_IP:554/...
sudo systemctl restart attendance-api
```

**Tayyor.** Brauzerda oching: `http://localhost:8000/docs`

---

### Alternativ usul — ZIP + skript

```bash
unzip attendance-2026-06-05.zip -d attendance
cd attendance
cp .env.example .env
nano .env          # CAMERA_1_SOURCE ni to'ldiring
sudo bash install.sh
```

---

## Konfiguratsiya (`.env`)

```bash
# ─── Kamera 1 — kirish ───────────────────────────────
CAMERA_1_MODE=rtsp
CAMERA_1_SOURCE=rtsp://LOGIN:PAROL@IP:554/live/device0/channel0/stream0
CAMERA_1_ID=1

# ─── Kamera 2 — chiqish (ixtiyoriy) ─────────────────
CAMERA_2_ENABLED=false
CAMERA_2_SOURCE=rtsp://...
CAMERA_2_ID=2

# ─── sammu.uz integratsiya ───────────────────────────
MASTER_SYNC_ENABLED=true
MASTER_SYNC_ENDPOINT=https://www.sammu.uz/uz/api
YII2_API_TOKEN=<token>

# ─── AI ─────────────────────────────────────────────
DETECTION_MODEL=yolov11n-face
RECOGNITION_MODEL=arcface_r50
```

Video fayl bilan test qilish (kamera o'rniga):
```bash
CAMERA_1_MODE=video_file
CAMERA_1_SOURCE=tests/fixtures/sample_streams/main_gate.mp4
```

---

## Kunlik operatsiyalar

```bash
# Holat
systemctl status attendance-api

# Real vaqt loglari
journalctl -fu attendance-api

# Qayta ishga tushirish
sudo systemctl restart attendance-api

# Konfiguratsiya o'zgartirish
sudo nano /opt/attendance/.env
sudo systemctl restart attendance-api
```

---

## O'chirish

```bash
apt remove attendance       # fayllar o'chadi, database saqlanadi
apt purge attendance        # hammasi o'chadi
```

---

## Lokal ishlab chiqish

```bash
# 1. O'rnatish
bash scripts/local_setup.sh

# 2. Ishga tushirish
make dev

# 3. Testlar
make test

# 4. Paket yaratish
make deb        # → dist/attendance_1.0.0_amd64.deb
```

**Asosiy `make` buyruqlari:**
| Buyruq | Vazifa |
|---|---|
| `make dev` | Backend (port 8000, hot-reload) |
| `make test` | pytest test to'plami |
| `make deb` | `.deb` paket yaratish |
| `make binary` | PyInstaller standalone binary |
| `make switch ENV=dev` | Muhitni almashtirish |
| `make sqlite` | SQLite shell |
| `make logs` | Systemd loglari |

---

## Loyiha tuzilishi

```
attendance_project/
├── apps/backend/              FastAPI ilovasi
│   ├── config/                Sozlamalar (Pydantic Settings)
│   ├── domain/                Biznes logika (entity, qoidalar)
│   ├── use_cases/             Use case'lar
│   ├── infrastructure/        DB, Redis, security, AI DB
│   ├── pipeline/              AI pipeline (detector, recognizer, tracker)
│   ├── presentation/          API endpointlar, WebSocket
│   ├── workers/               camera, ai_worker, sync_worker, event_bus
│   └── tests/                 109 ta test (unit + integration)
├── config/                    dev.env, staging.env, prod.env
├── deploy/
│   ├── deb/                   .deb paket skriptlari
│   ├── docker/                Docker Compose (lokal dev)
│   ├── systemd/               attendance-api.service
│   └── nginx/                 Reverse proxy config
├── docs/                      ADR, arxitektura, runbook
├── scripts/                   Yordamchi skriptlar
├── tools/                     Mock Yii2 server
├── install.sh                 Native installer (Docker-siz)
└── Makefile                   Developer buyruqlari
```

---

## Texnologiyalar

| Soha | Texnologiya |
|---|---|
| **AI Detection** | InsightFace RetinaFace / YOLOv11n-face |
| **AI Recognition** | ArcFace R50 (512-D embedding) |
| **Inference** | ONNX Runtime + CUDA 12 |
| **Face Tracking** | BYTETrack (FaceByteTracker) |
| **Vector Search** | numpy cosine similarity (in-process) |
| **Backend** | FastAPI + asyncio |
| **Database** | SQLite (fayl asosida, server kerak emas) |
| **Auth cache** | In-memory token store |
| **Migrations** | Alembic |
| **Deploy** | systemd (production) · Docker Compose (dev) |
| **Package** | `.deb` (Ubuntu 22.04 / 24.04) · PyInstaller binary |

---

## API

```
GET  /api/v1/health          — Tizim holati
GET  /api/v1/attendance/today — Bugungi davomat
GET  /api/v1/users/me        — Joriy foydalanuvchi (JWT kerak)
POST /api/v1/auth/login      — Kirish (email + parol)
WS   /ws/events              — Real vaqt hodisalar (WebSocket)
```

To'liq API: `http://localhost:8000/docs`

---

## Aloqa

- **Murojaat:** s.narzullayev@tassvision.ai  
- **Universitet:** [sammu.uz](https://sammu.uz)

---

*© TASSVISION · Samarqand Davlat Universiteti uchun ishlab chiqilgan*
