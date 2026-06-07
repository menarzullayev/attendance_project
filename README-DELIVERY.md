# Sammu Attendance — Universitet o'rnatish qo'llanmasi

## Talablar

| | |
|---|---|
| OS | Ubuntu 22.04 yoki 24.04 LTS |
| GPU | NVIDIA RTX 3060+ (**nvidia-driver** o'rnatilgan bo'lishi kerak) |
| RAM | 8 GB+ |
| Internet | Yii2 API va talaba rasmlari uchun (birinchi enrollment) |

> **Eslatma:** Paket CUDA kutubxonalarini o'zi olib keladi. Qo'shimcha `pip install` yoki CUDA o'rnatish **shart emas**. Faqat NVIDIA **driver** OS darajasida bo'lishi kerak.

## O'rnatish

```bash
unzip attendance-university-YYYY-MM-DD.zip
cd attendance-university-YYYY-MM-DD

# 1. Konfiguratsiya (bitta fayl — dinamik)
cp .env.example .env
nano .env
```

`.env` ichida to'ldiring (path'lar **relative** — qayerga o'rnatilsa, shu papkaga yoziladi):

```bash
DB_PATH=data/attendance.db
LOG_DIR=logs
STORAGE_LOCAL_PATH=data/snapshots
CAMERA_1_SOURCE=rtsp://LOGIN:PAROL@KAMERA_IP:554/...
YII2_API_TOKEN=***REMOVED***
```

Yoki tayyor shablon:

```bash
cp .env.example .env
nano .env
```

```bash
# 2. Ishga tushirish (migrate + workers + enrollment + kamera)
./attendance
```

API: `http://SERVER_IP:8000/docs`

---

## Paket tarkibi

| Fayl | Vazifa |
|------|--------|
| `dist/binary/attendance-server` | GPU binary (~2.2 GB, CUDA ichida) |
| `models/detection/` | YOLO face detector |
| `models/insightface/` | ArcFace + landmark modellar |
| `.env.example` | Konfiguratsiya shabloni (dev + production) |

AI modellar paketda — internetdan yuklab olish **shart emas**.

---

## Dinamik konfiguratsiya (muhim)

Barcha maxfiy ma'lumotlar va kamera URL **faqat `.env` faylidan** o'qiladi.
Paketni qayta yig'ish yoki qayta o'rnatish **shart emas**.

| O'zgarish | Qanday qilish |
|-----------|---------------|
| Kamera RTSP URL | `nano .env` → `CAMERA_1_SOURCE=...` |
| Yii2 token | `nano .env` → `YII2_API_TOKEN=...` |
| Ikkinchi kamera | `CAMERA_2_ENABLED=true` + `CAMERA_2_SOURCE=...` |

**O'zgarishlarni qo'llash:**

```bash
./attendance restart
```

---

## Buyruqlar

| Buyruq | Vazifa |
|---|---|
| `./attendance` | Ishga tushirish |
| `./attendance restart` | To'xtatish + qayta ishga tushirish |
| `./attendance stop` | Server to'xtatish |
| `./attendance status` | Health tekshiruvi |

---

## Tekshiruv

```bash
curl http://localhost:8000/api/v1/health
./attendance status
```

## Aloqa

- **Texnik yordam:** s.narzullayev@tassvision.ai
