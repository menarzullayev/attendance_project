# Sammu Attendance System (SAS)

> 🎓 Samarqand Davlat Tibbiyot Universiteti xodimlarining davomatini  
> **RTSP kamera + AI yuzni tanish** orqali real vaqtda nazorat qiluvchi tizim.

[![CI](https://github.com/menarzullayev/attendance_project/actions/workflows/ci.yml/badge.svg)](https://github.com/menarzullayev/attendance_project/actions/workflows/ci.yml)

---

## Tezkor xulosa

| | |
|--|--|
| **Stack** | InsightFace + ArcFace R50 + pgvector + PostgreSQL + Redis + Celery |
| **Hardware** | RTX 2080 Ti + WS-I4N1C1 RTSP kamera (pilot) |
| **Arxitektura** | Edge PC ↔ sammu.uz Yii2 (visit-api) |
| **Tests** | 75/75 worker-ai tests passing |
| **Status** | Pilot tayyor — 1874 xodim enrolled, Visit API ishlamoqda |

---

## Qanday ishlaydi

```
RTSP Kamera (2560×1440, 25fps)
    ↓ FFmpeg / GStreamer
YOLO v11n-face (6ms, GPU)
    ↓
2d106det → 5-pt landmark → warpAffine 112px align
    ↓
ArcFace R50 → 512-D embedding (GPU)
    ↓
FaceByteTracker (ByteTrack) → track stabilizatsiya
    ↓
per-frame voting → pgvector HNSW ANN (0.5ms)
    ↓
recognition_events + sync_outbox
    ↓ Celery (har 60s)
sammu.uz → POST /uz/api?type=visit-api&token=...
```

---

## O'rnatish

### Talab qilinuvchi
- Ubuntu 22.04 yoki 24.04 LTS
- NVIDIA GPU + driver (o'rnatilgan)
- Internet ulanishi, `sudo` huquqi

### Yangi PC ga o'rnatish (bir marta)

```bash
git clone https://github.com/menarzullayev/attendance_project
cd attendance_project

# Hamma narsani o'rnatadi: system packages, .venv, CUDA wheels, AI models
bash scripts/install.sh             # GPU PC (tavsiya)
bash scripts/install.sh --no-gpu    # CPU only
```

### Sirlarni sozlash

```bash
cp config/secrets/example.secrets.env config/secrets/production.secrets.env
nano config/secrets/production.secrets.env

# To'ldiring:
#   CAMERA_SOURCE=rtsp://admin:PAROL@10.100.143.50:554/live/device0/channel0/stream0
#   DB_PASSWORD=...
#   YII2_API_TOKEN=***REMOVED***
```

### Ishga tushirish

```bash
# GUI (lokal demo, kameradagi yuzlarni oynada ko'rsatadi)
bash scripts/sas_start.sh

# Headless (server, SSH orqali boshqariladi)
bash scripts/sas_start.sh --headless

# Boshqa buyruqlar
bash scripts/sas_start.sh stop
bash scripts/sas_start.sh status
bash scripts/sas_start.sh restart
```

`sas_start.sh` nima qiladi:
1. Docker → PostgreSQL:5434 + Redis:6379
2. Alembic migrations
3. Incremental sync: sammu.uz → yangi xodimlar DB'ga
4. Celery worker + beat (har 60s push_events)
5. Recognition pipeline

### sammu.uz Workerlarni enroll qilish

```bash
# Barcha xodimlarni sammu.uz dan yuklab enroll qilish (bir marta yoki yangilanganda)
DETECTION_MODEL=yolov11n-face RECOGNITION_MODEL=arcface_r50 \
bash scripts/run_with_gpu.sh .venv/bin/python scripts/sync_users.py \
  --endpoint https://www.sammu.uz/uz/api \
  --token ***REMOVED***
```

---

## Testlar

```bash
# Worker-AI testlari (75 ta)
.venv/bin/python -m pytest apps/worker-ai/tests/ -v

# Recognition pipeline sinov
CAMERA_SOURCE='rtsp://...' bash scripts/run_with_gpu.sh \
  .venv/bin/python scripts/recognize_tracked.py --once
```

---

## Konfiguratsiya fayllari

| Fayl | Mazmun | Git'da? |
|------|--------|---------|
| `config/base.env` | Barcha muhitlar uchun umumiy | ✅ |
| `config/dev.env` | Lokal development | ✅ |
| `config/prod.env` | Production | ✅ |
| `config/secrets/example.secrets.env` | Shablon — RTSP, DB parol, token | ✅ |
| `config/secrets/production.secrets.env` | Haqiqiy sirlar | ❌ gitignored |

**Asosiy sozlamalar** (`config/base.env`):
```ini
DETECTION_MODEL=yolov11n-face   # yolov11n-face | scrfd_34g_gnkps | buffalo_l
RECOGNITION_MODEL=arcface_r50   # arcface_mbf | arcface_r50 | arcface_r100
AI_CONFIDENCE_THRESHOLD=0.50
AI_DEDUPE_WINDOW_SECONDS=10
```

---

## Hujjatlar

| Fayl | Mavzu |
|------|-------|
| [`docs/LOCAL_GUIDE.md`](docs/LOCAL_GUIDE.md) | Lokal PC — muammo hal qilish yo'riqnomasi |
| [`docs/api_guide.md`](docs/api_guide.md) | sammu.uz API shartnomasi |
| [`docs/sammu_uz_api_request.md`](docs/sammu_uz_api_request.md) | Serverga yuborilgan talep |
| [`docs/RUNBOOK.md`](docs/RUNBOOK.md) | Production incident handling |
| [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) | C4 diagrammalar + data flow |
| [`docs/CONSTITUTION.md`](docs/CONSTITUTION.md) | Loyiha qonuni |
| [`docs/TASK_LIST.md`](docs/TASK_LIST.md) | 133 task (Phases 0-5) |
| [`docs/ADR/`](docs/ADR/) | 12 ta arxitektura qarori |

---

## Asosiy skriptlar

| Skript | Vazifa |
|--------|--------|
| `scripts/install.sh` | Yangi PC — bir marta o'rnatish |
| `scripts/sas_start.sh` | Tizimni bir buyruq bilan ishga tushirish |
| `scripts/sync_users.py` | sammu.uz → xodimlar va embedding'lar |
| `scripts/recognize_tracked.py` | Live recognition + DB event yozish |
| `scripts/multi_recognize.py` | Multi-camera recognition |
| `scripts/enroll_workers.py` | Lokal test_data/workers/ dan enroll |
| `scripts/start_worker_sync.sh` | Celery beat + worker boshqaruvi |
| `scripts/run_with_gpu.sh` | GPU wrapper (CUDA env) |

---

## sammu.uz API

```bash
# Xodimlar ro'yxati + photo URL
GET /uz/api?type=batch-profile-photos&token=***REMOVED***

# Foto yuklab olish (token bilan)
GET /uz/file/download?type=profile&folder=images&filename=XYZ.jpg&token=***REMOVED***

# Davomat event yozish
POST /uz/api?type=visit-api&token=***REMOVED***
Body: user_id=N&camera_id=1&type=1&threshold=0.68&time=UNIX_TS
```

To'liq shartnoma: [`docs/api_guide.md`](docs/api_guide.md)

---

## Loyiha tuzilishi

```
attendance_project/
├── apps/
│   ├── worker-ai/         InsightFace pipeline + ByteTracker + pgvector
│   │   └── pipeline/      FacePipeline, FaceByteTracker, recognition_registry...
│   ├── worker-sync/       sammu.uz sync (Celery, push_events)
│   ├── backend/           FastAPI + Alembic migrations
│   └── (admin, frontend)  Kelajak uchun skeleton
├── config/                base.env + dev/prod + secrets/
├── deploy/
│   ├── docker/            PostgreSQL:5434 + Redis
│   └── systemd/           Service unit files
├── docs/                  ADR-001..012 + yo'riqnomalar
├── scripts/               install.sh, sas_start.sh, sync_users.py ...
├── test_data/             workers/ (enrollment photos, gitignored)
└── tools/                 mock_yii2_server.py
```

---

## Texnologiyalar

**AI:**
- InsightFace 0.7.3 (ArcFace, SCRFD detectors)
- ONNX Runtime 1.20 + CUDA 12 (GPU inference)
- supervision 0.27.0 (ByteTrack multi-object tracking)
- GStreamer 1.24 + NVDEC (video decode)
- OpenCV 4.10

**Backend:**
- Python 3.12 + Celery 5.4 + Redis 7
- PostgreSQL 16 + pgvector (HNSW cosine index)
- psycopg3 + SQLAlchemy 2.0 + Alembic
- httpx (sammu.uz API client)

**Infrastructure:**
- Docker Compose (dev)
- systemd (production)

---

## Aloqa

- **Tech Lead:** s.narzullayev@tassvision.ai
- **GitHub:** [menarzullayev/attendance_project](https://github.com/menarzullayev/attendance_project)
- **Universitet:** [sammu.uz](https://sammu.uz)

---

*Proprietary — Samarqand Davlat Tibbiyot Universiteti*
