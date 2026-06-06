# Sammu Attendance — Universitet o'rnatish qo'llanmasi

## Talablar

| | |
|---|---|
| OS | Ubuntu 22.04 yoki 24.04 LTS |
| GPU | NVIDIA RTX 3060+ (CUDA 12) |
| RAM | 8 GB+ |

## O'rnatish

```bash
tar -xzf attendance-university-YYYY-MM-DD.tar.gz
cd attendance-university-YYYY-MM-DD

# 1. Konfiguratsiya (bitta fayl — dinamik)
cp .env.example .env
nano .env
```

`.env` ichida to'ldiring:

```bash
CAMERA_1_SOURCE=rtsp://LOGIN:PAROL@KAMERA_IP:554/...
YII2_API_TOKEN=***REMOVED***
```

```bash
# 2. Ishga tushirish
./attendance
```

API: `http://SERVER_IP:8000/docs`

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

Bu buyruq avval serverni to'xtatadi, keyin yangi `.env` bilan qayta ishga tushiradi.

---

## Buyruqlar

| Buyruq | Vazifa |
|---|---|
| `./attendance` | Ishga tushirish |
| `./attendance restart` | To'xtatish + qayta ishga tushirish |
| `./attendance stop` | Server to'xtatish |
| `./attendance status` | Health tekshiruvi |
| `./attendance setup` | Migrate (dev rejim) |

---

## Tekshiruv

```bash
curl http://localhost:8000/api/v1/health
./attendance status
```

## Aloqa

- **Texnik yordam:** s.narzullayev@tassvision.ai
