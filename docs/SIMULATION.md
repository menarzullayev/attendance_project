# SIMULATION — Local Development Mode

> **⚠ ARXIVLANGAN:** `video_file` rejimi o'chirildi. Faqat RTSP kamera qo'llaniladi.
> Bu hujjat tarixiy ma'lumot sifatida saqlanmoqda.

**STATUS:** ~~APPROVED~~ REMOVED
**Maqsad:** Real kamera va GPU bo'lmasdan ham to'liq dev workflow

> **Kontekst:** Universitetda hardware (kamera + GPU PC) tayyor, lekin biz LOKAL PC'da development qilamiz. Loyiha tugaganda **1-click config switch** bilan production'ga ko'chamiz.

---

## 1. Stages

```
Stage 1: SIMULATION       ← Bizning lokal dev (oddiy PC)
Stage 2: STAGING           ← Universitet PC, mock data
Stage 3: PRODUCTION        ← Universitet PC, real Yii2
```

---

## 2. Stage 1 — Simulation Mode

### 2.1 Maqsad
Real kamera/GPU yo'q lokal PC'da to'liq pipeline'ni test qilish.

### 2.2 Almashtirilgan komponentlar

| Real | Simulatsiya |
|------|-------------|
| RTSP kamera | Video fayl (mp4/avi) |
| GPU (CUDA) | CPU (onnxruntime) |
| Yii2 API | Mock Yii2 server |
| Real talaba rasmlari | Test fixture rasmlari |
| Production database | Lokal Docker PG |
| sammu.uz outbound sync | Local mock endpoint |

### 2.3 Setup

```bash
# .env file
ENVIRONMENT=development
CAMERA_MODE=video_file               # vs "rtsp"
CAMERA_SOURCE=tests/fixtures/sample_streams/main_gate.mp4
AI_DEVICE=cpu                         # vs "cuda"
YII2_API_BASE_URL=http://localhost:9999/api/v1
MASTER_SYNC_ENABLED=false             # don't send to fake sammu.uz
STORAGE_BACKEND=local
DB_ENGINE=postgresql
DB_HOST=localhost
REDIS_HOST=localhost
```

### 2.4 Video file simulation pipeline

```python
# apps/worker-ai/pipeline/grabber.py
class FrameGrabber:
    """Abstracts RTSP vs file source."""

    @classmethod
    def from_config(cls, cfg: Settings) -> "FrameGrabber":
        if cfg.CAMERA_MODE == "rtsp":
            return RTSPGrabber(cfg.CAMERA_SOURCE)
        elif cfg.CAMERA_MODE == "video_file":
            return VideoFileGrabber(cfg.CAMERA_SOURCE, loop=True)
        elif cfg.CAMERA_MODE == "image_directory":
            return ImageDirGrabber(cfg.CAMERA_SOURCE)
        raise ConfigError(...)


class VideoFileGrabber(FrameGrabber):
    """Reads frames from file, loops infinitely for dev."""

    def __init__(self, path: str, loop: bool = True):
        self.cap = cv2.VideoCapture(path)
        self.loop = loop

    def __iter__(self):
        while True:
            ret, frame = self.cap.read()
            if not ret:
                if self.loop:
                    self.cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                    continue
                break
            yield frame
            time.sleep(1 / 30)  # simulate 30 FPS
```

### 2.5 Test fixtures

```
tests/fixtures/
├── sample_streams/
│   ├── main_gate.mp4              # 5 min, students entering
│   ├── empty_corridor.mp4          # negative test
│   └── README.md
├── sample_faces/
│   ├── student_001.jpg             # frontal portrait
│   ├── student_002.jpg
│   ├── ...
│   └── student_100.jpg
├── sample_teachers/
│   └── teacher_001.jpg ...
└── regression_set/                  # 1000 labeled images for AI test
    ├── known_001_aliyev.jpg
    ├── known_002_karimov.jpg
    ├── unknown_001.jpg              # not in training
    └── labels.csv
```

**Sample video kerak (siz beradigan):**
- 1 ta 2-5 daqiqalik video kamera frontal angle'dan
- 5-10 talaba kirib-chiqayotgan
- Yaxshi yorug'lik
- 1080p MP4 (H.264)

Agar yo'q bo'lsa — biz **public face dataset**dan synthetic video yaratamiz:
- LFW dataset (60K faces) → frames sequence → MP4

### 2.6 Mock Yii2 server

```bash
# Terminal'da ishga tushirish
make mock-yii2

# yoki manual:
uv run tools/mock_yii2_server.py --port 9999
```

Server quyidagilarni qaytaradi:
- 100 fake student (factory_boy)
- 10 fake teacher
- 5 faculty, 20 dept, 50 group
- Random photo URLs (test fixtures'dan)
- Webhook simulation har 30s

---

## 3. Stage 2 — Staging

Universitet PC'sida real hardware bilan, lekin mock data:

```bash
# .env.staging
ENVIRONMENT=staging
CAMERA_MODE=rtsp
CAMERA_SOURCE=rtsp://192.168.1.50:554/stream
AI_DEVICE=cuda                        # real GPU
YII2_API_BASE_URL=http://localhost:9999/api/v1   # still mock!
MASTER_SYNC_ENABLED=false
```

Maqsad: real kamera + real GPU bilan ishlashni test qilish.

---

## 4. Stage 3 — Production

Real hammasi:

```bash
# .env.production
ENVIRONMENT=production
CAMERA_MODE=rtsp
CAMERA_SOURCE=rtsp://${CAMERA_IP}:${CAMERA_PORT}/${CAMERA_PATH}
AI_DEVICE=cuda
YII2_API_BASE_URL=https://sammu.uz/api/v1
YII2_API_TOKEN=${SECRET_YII2_TOKEN}
MASTER_SYNC_ENABLED=true
```

---

## 5. Switching Between Stages (1-Click)

```bash
# Switch to staging
cp config/staging.env .env
make restart

# Switch to production
cp config/prod.env .env
make restart

# Switch to dev
cp config/dev.env .env
make restart
```

Kod o'zgarmaydi. `pydantic-settings` env'dan o'qiydi.

---

## 6. Synthetic Test Data Generator

Agar real talaba rasmlari bo'lmasa:

```python
# scripts/generate_synthetic_dataset.py
# Uses GAN or LFW dataset to create 100 fake students with:
# - Unique face images (256x256)
# - Realistic Uzbek names
# - Faculty/dept/group assignment
# Outputs to tests/fixtures/sample_faces/
```

Bu juda muhim — InsightFace **train qilingan model**'lar Osiyo yuzlari uchun moslangan. Lekin LFW (asosan Yevropa) bilan ham yaxshi ishlaydi.

---

## 7. Performance Benchmark (CPU vs GPU)

Dev'da CPU'da ishlash sekin, lekin **funktional jihatdan to'g'ri**:

| Operation | CPU (i7) | GPU (RTX 3060) | Production target |
|-----------|----------|----------------|-------------------|
| RetinaFace | ~80ms | ~3ms | < 5ms |
| ArcFace | ~50ms | ~5ms | < 10ms |
| pgvector search | ~3ms | ~3ms | < 5ms |
| **Total / frame** | **~135ms** | **~11ms** | **< 20ms** |

Stage 1 (CPU) — 7-8 FPS yetadi (dev uchun)
Stage 2-3 (GPU) — 30 FPS production

---

## 8. Local Development Quickstart

```bash
# 1. Clone repo
git clone git@github.com:menarzullayev/attendance_project.git
cd attendance_project

# 2. Setup env
cp config/dev.env .env

# 3. Start services
make services-up      # PG + Redis Docker

# 4. Install deps
make install

# 5. Run migrations
make migrate

# 6. Seed test data
make seed

# 7. Start mock Yii2
make mock-yii2 &

# 8. Start backend
make backend &

# 9. Start AI worker (CPU mode)
make worker-ai &

# 10. Start frontend
make frontend &

# Open http://localhost:3000
# Login: admin / Test1234!
```

---

## 9. Acceptance — Simulation Phase Complete

- [ ] Video fayl orqali AI ishlaydi (CPU OK)
- [ ] Mock Yii2'dan user'lar sync bo'ladi
- [ ] Dashboard'da real-time event'lar ko'rinadi
- [ ] Reports tayyorlanadi
- [ ] Coverage gates passes
- [ ] `cp config/staging.env .env` → kod o'zgarmaydi → ishlashi kerak (staging'da)

---

**End of Simulation spec.**
