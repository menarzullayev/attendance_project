# Sammu Attendance — Universitet o'rnatish qo'llanmasi

## Talablar

| | |
|---|---|
| OS | Ubuntu 22.04 yoki 24.04 LTS |
| GPU | NVIDIA RTX 3060+ (**nvidia-driver ≥ 550** o'rnatilgan bo'lishi kerak) |
| RAM | 8 GB+ |
| Internet | Yii2 API va talaba rasmlari uchun (birinchi enrollment) |

> **Eslatma:** Paket CUDA kutubxonalarini o'zi olib keladi (CUDA 12.4). Qo'shimcha
> `pip install` yoki CUDA toolkit o'rnatish **shart emas** — faqat NVIDIA **driver**
> OS darajasida bo'lishi kerak. Tekshirish: `nvidia-smi` (CUDA Version ≥ 12.4).

## Bu nima qiladi

```
RTSP kamera → AI (detect + recognize) → sammu.uz visit-api
```

Headless tizim — **HTTP server yo'q**, frontend yo'q, port'larda hech narsa
ochilmaydi. Faqat kamera kadrlarni qabul qilib, yuzni tanib, sammu.uz tomonga
visit yo'naltiradi. Dashboard sammu.uz tomonda.

## O'rnatish

```bash
unzip attendance-university-YYYY-MM-DD.zip
cd attendance-university-YYYY-MM-DD
```

### Bitta kamera (kirish)

```bash
nano in.env          # CAMERA_SOURCE va YII2_API_TOKEN ni to'ldiring
./attendance in      # migrate + workers + enrollment + kamera
```

### Ikki kamera (kirish + chiqish)

```bash
nano in.env          # kirish kamerasi
nano out.env         # chiqish kamerasi
./attendance in      # kirish  (alohida jarayon)
./attendance out     # chiqish (alohida jarayon)
```

`in.env` / `out.env` ichida odatda faqat shu maydonlarni to'ldirish kifoya:

```bash
CAMERA_SOURCE=rtsp://LOGIN:PAROL@KAMERA_IP:554/stream0
YII2_API_TOKEN=***REMOVED***
```

> Startup logida AI rejimi ko'rsatiladi: `AI inference device: CUDAExecutionProvider (GPU)`.
> Agar `(CPU)` chiqsa — GPU ishlatilmayapti, driver/CUDA ni tekshiring.

---

## Paket tarkibi

| Fayl | Vazifa |
|------|--------|
| `dist/binary/attendance-server` | GPU binary (~2.2 GB, CUDA ichida) |
| `models/detection/` | YOLO face detector |
| `models/insightface/` | ArcFace + landmark modellar |
| `in.env` / `out.env` | Kirish / chiqish konfiguratsiya (tayyor — faqat tahrir kerak) |

AI modellar paketda — internetdan yuklab olish **shart emas**.

---

## Dinamik konfiguratsiya

Barcha maxfiy ma'lumotlar va kamera URL **faqat `in.env` / `out.env`** dan o'qiladi.
Paketni qayta yig'ish yoki qayta o'rnatish **shart emas**.

| O'zgarish | Qanday qilish |
|-----------|---------------|
| Kamera RTSP URL | `nano in.env` → `CAMERA_SOURCE=...` |
| Yii2 token | `nano in.env` → `YII2_API_TOKEN=...` |
| Ikkinchi kamera | `nano out.env` → `./attendance out` |

**O'zgarishlarni qo'llash:**

```bash
./attendance in      # in.env o'zgarishlarini qayta qo'llaydi
```

---

## Buyruqlar

| Buyruq | Vazifa |
|---|---|
| `./attendance in` | Kirish instance workers (in.env) |
| `./attendance out` | Chiqish instance workers (out.env) |
| `./attendance status` | Workers tirikmi (PID + log) |
| `./attendance stop` | Workers to'xtatish |

---

## Holatni tekshirish

```bash
./attendance status               # PID + oxirgi log qatorlar
tail -f logs/attendance-in/*.log  # jonli log
```

Asosiy log qatorlar:
- `AI inference device: CUDAExecutionProvider (GPU)` — GPU ishlamoqda
- `workers started count=2` — kamera+enrollment ishga tushdi
- `visit pushed to sammu.uz` — har bir tan olinish

## Aloqa

- **Texnik yordam:** s.narzullayev@tassvision.ai
