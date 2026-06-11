# Sammu Attendance System

> Samarqand Davlat Universiteti xodimlarining davomatini  
> **RTSP kamera + AI yuzni tanish** orqali real vaqtda avtomatik nazorat qiluvchi tizim.

---

## Qisqacha

| | |
|---|---|
| **AI** | YOLOv11n-face + ArcFace R50 + numpy cosine search |
| **Backend** | FastAPI — kamera, AI, sync — **bitta jarayon** |
| **DB** | SQLite (fayl asosida, server kerak emas) |
| **Hardware** | 1 PC · RTX 3060+ (tavsiya) · 1–2 RTSP kamera |
| **Ishga tushirish** | `./attendance` (bitta buyruq) |
| **Konfiguratsiya** | `.env` (dinamik — RTSP/token o'zgarganda qayta build shart emas) |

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
                   detect → embed → match
                         │
                  recognition_events
                         │
                  sync_worker_loop
                  (har 60 soniyada)
                         │
                  sammu.uz visit-api
```

Bitta jarayon ichida asyncio task'lar:
- `camera-1` — kirish kamerasi (RTSP yoki video fayl)
- `camera-2` — chiqish kamerasi (ixtiyoriy)
- `ai-worker` — GPU inference
- `enrollment-worker` — Yii2 dan foydalanuvchi + embedding

---

## Talablar

| | |
|---|---|
| **OS** | Ubuntu 22.04 yoki 24.04 LTS |
| **GPU** | NVIDIA RTX 3060+ (CPU rejimi ham ishlaydi) |
| **RAM** | 8 GB minimum |

---

## Universitetga topshirish (tavsiya)

To'liq qo'llanma: **[README-DELIVERY.md](README-DELIVERY.md)**

```bash
# Paket yaratish (developer)
make package
# → dist/attendance-university-YYYY-MM-DD.tar.gz

# Universitetda
tar -xzf attendance-university-YYYY-MM-DD.tar.gz
cd attendance-university-YYYY-MM-DD
nano in.env        # RTSP URL + Yii2 token
./attendance in    # kirish (out: ./attendance out)
```

API: `http://SERVER_IP:8000/docs`

---

## Ishga tushirish (`./attendance`)

```bash
nano in.env        # CAMERA_SOURCE, YII2_API_TOKEN
./attendance
```

| Buyruq | Vazifa |
|---|---|
| `./attendance` | Setup + server ishga tushirish |
| `./attendance restart` | To'xtatish + qayta ishga tushirish |
| `./attendance status` | Health tekshiruvi |
| `./attendance stop` | Server to'xtatish |
| `./attendance setup` | Faqat migrate (dev rejim) |
| `./attendance help` | Yordam |

**Kamera yoki token o'zgarganda:**
```bash
nano in.env
./attendance restart   # in.env o'zgarishlari qo'llanadi
```

---

## Konfiguratsiya (`in.env` / `out.env`)

Har bir instance o'z env faylidan o'qiladi (`in.env` — kirish, `out.env` — chiqish):

```bash
# ─── Kamera ──────────────────────────────────────────
CAMERA_SOURCE=rtsp://LOGIN:PAROL@IP:554/stream0
CAMERA_ID=1                    # 1=kirish, 2=chiqish

# ─── sammu.uz integratsiya ───────────────────────────
YII2_API_BASE_URL=https://www.sammu.uz/uz/api
YII2_API_TOKEN=***REMOVED***
```

> `CAMERA_ID` ham sammu.uz API'ga `visit_type` (1=kirish, 2=chiqish) sifatida
> yuboriladi — alohida sozlash shart emas.

---

## Alternativ o'rnatish usullari

### `.deb` paket (systemd)

```bash
sudo apt install ./dist/attendance_1.0.0_amd64.deb
sudo nano /opt/attendance/.env
sudo systemctl restart attendance-api
```

### `install.sh` (source + uv)

```bash
nano in.env            # repo'da tayyor — RTSP URL + Yii2 token
sudo bash install.sh
```

---

## Lokal ishlab chiqish

```bash
nano in.env            # repo'da tayyor — sozlamalarni o'zgartiring
./attendance setup     # deps + migrate
make dev               # yoki ./attendance
make test              # pytest
```

**Asosiy `make` buyruqlari:**

| Buyruq | Vazifa |
|---|---|
| `make dev` | Backend (port 8080) |
| `make test` | pytest |
| `make binary` | PyInstaller binary → `dist/binary/attendance-server` |
| `make package` | Universitet delivery tarball |
| `make deb` | `.deb` paket |

---

## Loyiha tuzilishi

```
attendance_project/
├── attendance                 # ← One-click launcher (asosiy kirish nuqtasi)
├── in.env / out.env           # Kirish/chiqish instance konfiguratsiyasi (tayyor)
├── apps/backend/              FastAPI + AI + workers
├── dist/
│   ├── binary/attendance-server   PyInstaller binary
│   └── attendance-university-*.tar.gz
├── deploy/                    systemd, deb, nginx
├── docs/                      ADR, RUNBOOK, STATE
├── README-DELIVERY.md         # Universitet qo'llanmasi
├── scripts/package_delivery.sh
└── Makefile
```

---

## API

```
GET  /api/v1/health              — Tizim holati
GET  /api/v1/attendance/today    — Bugungi davomat
GET  /api/v1/attendance/events   — Hodisalar jurnali
GET  /api/v1/users               — Foydalanuvchilar ro'yxati
WS   /ws/events                  — Real vaqt hodisalar
```

To'liq API: `http://localhost:8000/docs`

---

## Aloqa

- **Murojaat:** s.narzullayev@tassvision.ai
- **Universitet:** [sammu.uz](https://sammu.uz)

---

*© TASSVISION · Samarqand Davlat Universiteti uchun ishlab chiqilgan*
