# Sammu Attendance System — To'liq foydalanish qo'llanmasi

> **Maqsad:** RTSP kameradan kelgan kadrlarni AI orqali tanib, davomatni
> [sammu.uz](https://sammu.uz) tomonga avtomatik yo'naltirish.
>
> **Headless tizim** — HTTP server, frontend, dashboard YO'Q. Faqat
> kamera → AI → sammu.uz POST.

---

## 📋 Mundarija

1. [Tezkor boshlash](#tezkor-boshlash)
2. [Talablar](#talablar)
3. [Arxitektura](#arxitektura)
4. [Variantlar — qaysi birini tanlash](#variantlar)
5. [Konfiguratsiya (in.env / out.env)](#konfiguratsiya)
6. [Buyruqlar](#buyruqlar)
7. [Universitet uchun ZIP paket](#universitet-uchun-zip-paket)
8. [Holatni tekshirish](#holatni-tekshirish)
9. [Troubleshooting](#troubleshooting)
10. [Texnik tafsilotlar](#texnik-tafsilotlar)

---

## Tezkor boshlash

**Universitetda ish boshlash uchun (3 daqiqa):**

```bash
# 1. ZIP ni extract qilish
unzip attendance-university-YYYY-MM-DD.zip
cd attendance-university-YYYY-MM-DD

# 2. RTSP URL va Yii2 token kiritish
nano in.env       # CAMERA_SOURCE va YII2_API_TOKEN

# 3. Ishga tushirish
./attendance in   # kirish kamerasi
./attendance out  # chiqish kamerasi (ixtiyoriy, alohida jarayon)
```

**Hammasi shu.** Hech qanday qo'shimcha `pip install`, `apt install`,
yoki manual sozlash kerak emas.

---

## Talablar

| | Minimal | Tavsiya |
|---|---|---|
| **OS** | Ubuntu 22.04 LTS | Ubuntu 24.04 LTS |
| **GPU** | NVIDIA RTX 3060 | RTX 3060 Ti / 3070+ |
| **NVIDIA driver** | ≥ 550 (CUDA 12.x) | 580+ |
| **RAM** | 8 GB | 16 GB |
| **Disk** | 5 GB bo'sh | 20 GB |
| **Tarmoq** | Sammu.uz va RTSP kamera | + Internet (birinchi enrollment uchun) |

> Driver tekshirish: `nvidia-smi` → "CUDA Version: 12.x" ko'rinishi kerak.

---

## Arxitektura

```
RTSP kamera (kirish)                    RTSP kamera (chiqish, ixtiyoriy)
       │                                          │
       │  in.env                                  │  out.env
       │  CAMERA_ID=1                             │  CAMERA_ID=2
       ▼                                          ▼
  ┌──────────────────────┐                ┌──────────────────────┐
  │  ./attendance in     │                │  ./attendance out    │
  │  (runner.py jarayon) │                │  (runner.py jarayon) │
  │                      │                │                      │
  │  camera_loop         │                │  camera_loop         │
  │  ai_worker_loop      │                │  ai_worker_loop      │
  │  enrollment_worker   │                │  enrollment_worker   │
  └─────────┬────────────┘                └─────────┬────────────┘
            │                                       │
            │  HTTPS POST (visit-api)               │
            └──────────────────┬────────────────────┘
                               ▼
                       ┌─────────────────┐
                       │  sammu.uz       │
                       │  Yii2 API       │
                       │  Dashboard      │
                       └─────────────────┘
```

**Asosiy ish jarayoni (har frame uchun):**

```
RTSP frame
    ▼
YOLOv11n-face (detection, GPU ~6 ms)
    ▼
ByteTrack (Kalman + IoU tracking)
    ▼
ArcFace R50 (embedding, GPU ~24 ms)
    ▼
FAISS / numpy cosine search (recognition)
    ▼
Track expire (yuz ko'rinmasdan 6 sek)
    ▼
SQLite recognition_events + sync_outbox
    ▼
HTTPS POST → sammu.uz/uz/api?type=visit-api
    ▼
(muvaffaqiyatli bo'lsa) snapshot → sammu.uz visit-photo + lokal o'chirish
```

**HTTP server YO'Q** — `/api/v1/health`, `/docs`, WebSocket — hech qaysisi
mavjud emas. Dashboard sammu.uz tomonida.

---

## Variantlar

Bizda **5 ta variant** bor — har biri o'z holatiga mos:

### 1️⃣ Local Dev (developer mashinasi)

Lokal Python venv'da ishga tushirish — kod o'zgartirib sinov uchun.

```bash
# Venv tayyorlash (bir marta)
cd apps/backend && uv sync
cd ../..

# Ishga tushirish
ATTENDANCE_FORCE_PYTHON=true ./attendance in
```

| | |
|---|---|
| Hajmi | ~3.7 GB (.venv) |
| Ishga tushish | 5-10 sekund |
| Foydalanish | Development, debugging |

### 2️⃣ Binary (PyInstaller standalone)

Bitta executable fayl — universitet uchun ideal.

```bash
# Yaratish (developer)
make binary       # ~5-10 daqiqa
# → dist/binary/attendance-server (~956 MB)

# Ishga tushirish
./attendance in   # avtomatik binary'ni topadi
```

| | |
|---|---|
| Hajmi | 956 MB |
| Talab | Faqat NVIDIA driver (Python kerak emas) |
| Foydalanish | Universitet production |

### 3️⃣ University Delivery ZIP

Binary + modellar + env'lar + docs — bitta paketda.

```bash
# Yaratish (developer)
make package      # ~5-15 daqiqa
# → dist/attendance-university-YYYY-MM-DD.zip (~1.2 GB)

# Universitetda
unzip attendance-university-YYYY-MM-DD.zip
cd attendance-university-YYYY-MM-DD
nano in.env       # RTSP + token
./attendance in
```

| | |
|---|---|
| Hajmi | ~1.2 GB |
| Foydalanish | Universitetga olib borish (USB / scp) |

### 4️⃣ Docker (CPU yoki GPU)

Container'da ishga tushirish — cloud, K8s, izolyatsiya uchun.

```bash
# CPU rejimi
docker compose up -d

# GPU rejimi (nvidia-container-toolkit kerak)
docker compose -f docker-compose.yml -f docker-compose.gpu.yml up -d

# Ikki kamera (in + out)
docker compose --profile two-camera up -d

# Loglar
docker compose logs -f
```

| | |
|---|---|
| Talab | Docker + (GPU uchun) nvidia-container-toolkit |
| Foydalanish | Cloud deployment, multi-instance |

### 5️⃣ Systemd (auto-start)

Server reboot'dan keyin avtomatik ishga tushishi uchun.

```bash
sudo bash install.sh    # source + venv + systemd register + enable
```

Bu o'rnatadi:
- `/opt/attendance/` — kod va `.venv`
- `attendance` user va group
- `systemd` xizmat — auto-start, journald log
- Database migration

Boshqaruv:
```bash
sudo systemctl start attendance-api
sudo systemctl status attendance-api
sudo journalctl -fu attendance-api    # jonli log
```

| | |
|---|---|
| Talab | Ubuntu 22.04+, sudo |
| Foydalanish | Production deployment |

### 6️⃣ GitHub (source code)

Source kod'ni clone qilib o'zingiz build qilish.

```bash
git clone https://github.com/menarzullayev/attendance_project.git
cd attendance_project

# Variantlar:
make binary    # binary yasash
make package   # delivery zip
docker compose up -d   # docker
```

---

## Konfiguratsiya

Barcha sozlamalar **`in.env`** (kirish) va **`out.env`** (chiqish) fayllarida.
Maxfiy ma'lumotlar (parol, token) **faqat shu fayllardan** o'qiladi.

### Muhim maydonlar

```bash
# Kamera (sizning RTSP URL'ingiz)
CAMERA_SOURCE=rtsp://LOGIN:PAROL@KAMERA_IP:554/stream0

# Kirish yoki chiqish (1=kirish, 2=chiqish — sammu.uz API ga ham shu yuboriladi)
CAMERA_ID=1

# Sammu.uz integratsiya
YII2_API_BASE_URL=https://www.sammu.uz/uz/api
YII2_API_TOKEN=***REMOVED***
```

### Qisman sozlamalar (kod default'i yetarli)

```bash
ENVIRONMENT=production       # production rejimida tekshiruvlar qattiq
INSTANCE_NAME=in             # log/metrics uchun
LOG_FORMAT=text              # text yoki json
LOG_DIR=logs/attendance-in   # log papka (relative)
DB_PATH=data/attendance-in.db   # SQLite fayl

AI_CONFIDENCE_THRESHOLD=0.40    # tan olinishni qabul qilish chegarasi
                                # past = ko'p false-positive
                                # yuqori = ehtimollarni o'tkazib yuborish

LOG_RETENTION_DAYS=90        # log fayl yashash muddati
```

### O'zgarganda

```bash
nano in.env
./attendance in    # avtomatik stop + start, yangi sozlamalar qo'llanadi
```

**Qayta build SHART EMAS** — env fayllari runtime'da o'qiladi.

---

## Buyruqlar

### Launcher (`./attendance`)

| Buyruq | Vazifa |
|--------|--------|
| `./attendance in` | Kirish instance workers (in.env) |
| `./attendance out` | Chiqish instance workers (out.env) |
| `./attendance restart` | Stop + start (.env yangilanishlarini qo'llash) |
| `./attendance setup` | Faqat deps + migrate (dev rejim) |
| `./attendance status` | Workers tirikmi (PID + oxirgi log) |
| `./attendance stop` | Workers to'xtatish |

### Makefile (developer)

| Buyruq | Vazifa |
|--------|--------|
| `make in` | `./attendance in` ga teng |
| `make out` | `./attendance out` ga teng |
| `make dev` | Source rejimda runner (uvicorn'siz) |
| `make test` | pytest |
| `make lint` | ruff check |
| `make typecheck` | mypy |
| `make security` | bandit |
| `make binary` | PyInstaller binary yasash |
| `make package` | Universitet delivery zip |
| `make deb` | `.deb` paket yasash |
| `make logs` | systemd journalctl |
| `make sqlite` | SQLite shell |
| `make clean` | Cache + build artifactlarni tozalash |

---

## Universitet uchun ZIP paket

### Developer tomonda

```bash
# 1. Build binary (~5-10 min)
make binary

# 2. Delivery zip yasash (~5 min)
make package
# → dist/attendance-university-YYYY-MM-DD.zip (~1.2 GB)

# 3. USB/scp orqali universitetga uzatish
scp dist/attendance-university-*.zip user@univ-server:~/
```

### Universitet tomonda (IT operator)

```bash
# 1. Extract
unzip attendance-university-YYYY-MM-DD.zip
cd attendance-university-YYYY-MM-DD

# 2. Konfiguratsiya
nano in.env       # CAMERA_SOURCE va YII2_API_TOKEN
nano out.env      # (faqat ikki kamera bo'lsa)

# 3. Ishga tushirish
./attendance in   # → port 8080 (lekin HTTP server YO'Q, port bo'sh)
./attendance out  # ikkinchi kamera uchun

# 4. (Ixtiyoriy) Auto-start uchun systemd
sudo bash install.sh
```

Yangilash kerak bo'lsa: faqat yangi ZIP'ni uzatib qaytadan extract qilish.

---

## Holatni tekshirish

### Workers tirikmi?

```bash
./attendance status
# Chiqadi:
#   ✓ Workers ishlayapti (PID 1234, instance=in)
#   Oxirgi log qatorlar (logs/attendance-in/runner.log):
#     ...workers started count=2
#     ...face pipeline ready
#     ...AI inference device: CUDAExecutionProvider (GPU) ✓
```

### Jonli log

```bash
tail -f logs/attendance-in/runner.log
```

### Asosiy log qatorlar (yaxshi belgilar)

```
INFO  | runner | workers started count=2
INFO  | enrollment_worker | enrollment batch started
INFO  | infrastructure.yii2 | fetched users from Yii2
INFO  | enrollment_worker | users fetched from Yii2
INFO  | camera | camera started
INFO  | face_pipeline | face pipeline ready
INFO  | face_pipeline | AI inference device: CUDAExecutionProvider (GPU) ✓
INFO  | ai_worker | visit recorded — track expired (user_id=123)
INFO  | ai_worker | visit pushed to sammu.uz
INFO  | ai_worker | photo uploaded to sammu.uz
```

### GPU yuklamasi

```bash
nvidia-smi
# attendance-server jarayoni 1.5-2 GB GPU memory ishlatadi
```

### Bugungi tan olinishlar (SQLite)

```bash
sqlite3 data/attendance-in.db \
  "SELECT user_id, full_name, seen_at, confidence
   FROM recognition_events
   WHERE seen_at LIKE '$(date +%Y-%m-%d)%'
   ORDER BY seen_at DESC LIMIT 20"
```

### Yuborilmagan visit'lar (outbox)

```bash
sqlite3 data/attendance-in.db \
  "SELECT status, COUNT(*), MAX(retry_count)
   FROM sync_outbox
   GROUP BY status"
```

---

## Troubleshooting

### ❌ `AI inference device: CPUExecutionProvider (CPU) — GPU ishlatilmayapti!`

**Sabab:** GPU CUDA libs yuklab bo'lmadi.

**Tekshirish:**
```bash
nvidia-smi             # driver bormi?
# CUDA Version: 12.x bo'lishi kerak
```

**Yechim:**
- NVIDIA driver versiyasini yangilash (≥ 550)
- `sudo reboot` (driver yuklanmagan bo'lishi mumkin)

### ❌ `CAMERA_SOURCE to'ldirilmagan`

**Sabab:** `in.env` da `LOGIN:PAROL` placeholder qoldirilgan.

**Yechim:**
```bash
nano in.env
# CAMERA_SOURCE=rtsp://admin:realparol@10.x.y.z:554/stream0
./attendance in
```

### ❌ `RTSP stream xato — qayta urinish 5s da`

**Sabab:**
- Kameraga ulanish ishlamaydi (parol noto'g'ri, IP noto'g'ri, network)
- Kamera off line

**Tekshirish:**
```bash
ping 10.x.y.z              # kamera javob beradi?
ffmpeg -i rtsp://admin:parol@10.x.y.z:554/stream0 -t 5 -f null -   # tarmoq orqali kira oladi?
```

### ❌ `enrollment batch failed`

**Sabab:** Sammu.uz API'ga ulanish ishlamadi yoki YII2_API_TOKEN noto'g'ri.

**Tekshirish:**
```bash
curl -s "https://www.sammu.uz/uz/api?type=visit-api&token=***REMOVED***"
```

### ❌ Workers PID bor, lekin tan olish yo'q

**Sabab:** Enrollment hali tugamagan (~5-10 daqiqa, ~2000+ foydalanuvchi).

**Tekshirish:**
```bash
grep "enrollment progress" logs/attendance-in/runner.log | tail -3
# Hisoblash: necha foiz tugagan
```

### ❌ Bir kirish = 3 marta sanaldi

**Sabab:** Eski versiyada ByteTrack expire vaqti 2 sekund edi va kamera oldida turgan
paytda yuzingiz qisqa muddatga ko'rinmasa, alohida tracklar paydo bo'lardi.

**Yechim:** Bugungi yangi binary ushbu xato'ni hal qildi:
- ByteTrack `max_lost` 30 → 90 frame (~6 sekund)
- Batch ichida `user_id` dedup
- In-memory cache (10 sekund cross-batch)

Eski versiyani ishlatayotgan bo'lsangiz, yangi delivery zip'ni oling.

### ❌ Disk to'lib bormoqda

**Sabab:**
- Snapshot fayllar muvaffaqiyatsiz yuborilgan
- Log fayllar yig'ilgan

**Tekshirish:**
```bash
du -sh data/snapshots/   # rasmlar (muvaffaqiyatsiz yuborilgan)
du -sh logs/             # loglar (90 kun saqlanadi)
```

**Yechim:**
- Sammu.uz va sammu PC orasida tarmoqni tekshirish
- Kod default'i: 7 kundan keyin auto-delete snapshots

---

## Texnik tafsilotlar

### Kutubxonalar (versiyalar)

| Komponent | Versiya |
|-----------|---------|
| Python | 3.12 |
| onnxruntime-gpu | 1.22.0 |
| nvidia-cudnn-cu12 | 9.5.1.17 |
| nvidia-cuda-runtime-cu12 | 12.4.127 |
| insightface | 0.7.3 |
| numpy | 2.4.6 |
| opencv-python-headless | 4.10.0.84 |

### AI modellar

| Model | Vazifa | Hajmi | Tezlik (GPU) |
|-------|--------|-------|--------------|
| yolov11n-face.onnx | Yuz detektsiyasi | 11 MB | ~6 ms |
| w600k_r50.onnx (ArcFace R50) | 512-D embedding | 167 MB | ~24 ms |
| 2d106det.onnx | 5-nuqtali landmark | 4.8 MB | ~3 ms |

**Jami:** ~33 ms per frame (GPU), ~135 ms (CPU).

### Database (SQLite)

| Jadval | Vazifa |
|--------|--------|
| `users` | Foydalanuvchilar + ArcFace embedding |
| `recognition_events` | Har tan olinish (lokal jurnal) |
| `sync_outbox` | Sammu.uz'ga yuborilishi kerak (retry bilan) |
| `app_state` | Internal state (heartbeat, marker) |

### Loglar joylashishi

| Variant | Yo'l |
|---------|------|
| `./attendance` (Python rejim) | `logs/attendance-in/runner.log` |
| Binary | `logs/attendance-in/runner.log` |
| Docker | `docker compose logs` |
| Systemd | `journalctl -u attendance-api` |

### Sammu.uz API endpoints

| Endpoint | Vazifa |
|----------|--------|
| `?type=visit-api` (POST) | Visit yaratish |
| `?type=visit-photo` (POST + file) | Visit'ga rasm biriktirish |
| `?type=users-list` (GET) | Foydalanuvchilar enrollment uchun |
| `?type=photo` (GET) | Foydalanuvchi rasmini olish |

### Bugungi muhim tuzatishlar (2026-06-12)

1. **cuDNN bug TUZATILDI** — PyInstaller binary GPU rejimida ishlaydi
   - onnxruntime-gpu 1.20.1 → 1.22.0
   - nvidia-cudnn-cu12 9.1.0.70 → 9.5.1.17
2. **Dedup race fix** — 1 kirish = 1 visit (avval 3 marta sanardi)
3. **HTTP server olib tashlandi** — headless workers
4. **CAMERA_ID = visit_type** — yagona manba

---

## Aloqa va yordam

- **Texnik aloqa:** s.narzullayev@tassvision.ai
- **GitHub:** https://github.com/menarzullayev/attendance_project
- **Universitet:** [sammu.uz](https://sammu.uz)

---

*© TASSVISION · Samarqand Davlat Universiteti uchun ishlab chiqilgan*
