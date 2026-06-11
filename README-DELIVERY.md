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

## O'rnatish

```bash
unzip attendance-university-YYYY-MM-DD.zip
cd attendance-university-YYYY-MM-DD
```

### Bitta kamera (kirish)

```bash
nano in.env          # CAMERA_SOURCE va YII2_API_TOKEN ni to'ldiring
./attendance in      # migrate + workers + enrollment + kamera (port 8080)
```

### Ikki kamera (kirish + chiqish)

```bash
nano in.env          # kirish kamerasi
nano out.env         # chiqish kamerasi
./attendance in      # kirish  → port 8080
./attendance out     # chiqish → port 8081  (alohida instance)
```

`in.env` / `out.env` ichida odatda faqat shu maydonlarni to'ldirish kifoya
(qolgan path'lar **relative** — qayerga o'rnatilsa, shu papkaga yoziladi):

```bash
CAMERA_SOURCE=rtsp://LOGIN:PAROL@KAMERA_IP:554/stream0
YII2_API_TOKEN=***REMOVED***
```

API:
- Kirish:  `http://SERVER_IP:8080/docs`
- Chiqish: `http://SERVER_IP:8081/docs`

> Startup logida AI rejimi ko'rsatiladi: `AI inference device: CUDAExecutionProvider (GPU)`.
> Agar `(CPU)` chiqsa — GPU ishlatilmayapti, driver/CUDA ni tekshiring.

---

## Paket tarkibi

| Fayl | Vazifa |
|------|--------|
| `dist/binary/attendance-server` | GPU binary (~2.2 GB, CUDA ichida) |
| `models/detection/` | YOLO face detector |
| `models/insightface/` | ArcFace + landmark modellar |
| `in.env` / `out.env` | Kirish / chiqish konfiguratsiya |
| `.env.example` | Annotatsiyalangan shablon (barcha sozlamalar izohi) |

AI modellar paketda — internetdan yuklab olish **shart emas**.

---

## Dinamik konfiguratsiya (muhim)

Barcha maxfiy ma'lumotlar va kamera URL **faqat `in.env` / `out.env`** dan o'qiladi.
Paketni qayta yig'ish yoki qayta o'rnatish **shart emas**.

| O'zgarish | Qanday qilish |
|-----------|---------------|
| Kamera RTSP URL | `nano in.env` → `CAMERA_SOURCE=...` |
| Yii2 token | `nano in.env` → `YII2_API_TOKEN=...` |
| Ikkinchi kamera | `nano out.env` → `./attendance out` |

**O'zgarishlarni qo'llash:**

```bash
./attendance in      # in.env o'zgarishlarini qayta qo'llaydi (stop + start)
```

---

## Buyruqlar

| Buyruq | Vazifa |
|---|---|
| `./attendance in` | Kirish instance (in.env, port 8080) |
| `./attendance out` | Chiqish instance (out.env, port 8081) |
| `./attendance status` | Health tekshiruvi |
| `./attendance stop` | Server to'xtatish |

> `./attendance in` / `out` har safar stop + start qiladi — env o'zgarsa shuni qayta ishga tushiring.

---

## Tekshiruv

```bash
curl http://localhost:8080/api/v1/health    # kirish
curl http://localhost:8081/api/v1/health    # chiqish
```

## Aloqa

- **Texnik yordam:** s.narzullayev@tassvision.ai
