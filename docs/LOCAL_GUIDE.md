# Attendance — Lokal ishlatish va muammo hal qilish yo'riqnomasi

**Maqsad:** Ofis PC'da (RTX 2080 Ti) demo va test ishlari uchun.  
**Audience:** Saidakbar, Mansurbek — Attendance dev/ops  
**Oxirgi yangilanish:** 2026-05-21

---

## Tizim holati (hozirgi)

| Komponent | Manzil | Holat |
|-----------|--------|-------|
| **Kamera WS-I4N1C1** | `10.100.143.50` (static ✅) | PoE switch'da |
| **PostgreSQL + pgvector** | `localhost:5434` (Docker) | |
| **Redis** | `localhost:6379` (Docker) | |
| **AI GPU** | RTX 2080 Ti, CUDA 12 | |
| **sammu.uz token** | `***REMOVED***` | Faol |

---

## 1. Birinchi marta ishga tushurish

```bash
cd /home/nsn/Workspace/sammu/attendance_project

# 1. Docker containerlarni ishga tushurish
docker compose -f deploy/docker/docker-compose.yml up -d postgres redis
sleep 5

# 2. Migrations (birinchi marta)
cd apps/backend
DB_HOST=localhost DB_PORT=5434 DB_USER=attendance_dev DB_PASSWORD=devpass DB_NAME=attendance \
  ../../.venv/bin/alembic upgrade head
cd ../..

# 3. Workers ni enroll qilish (test_data/workers/ dan)
bash scripts/run_with_gpu.sh .venv/bin/python scripts/enroll_workers.py --truncate

# 4. Demo ishga tushurish
CAMERA_SOURCE='rtsp://admin:Securus@2468@10.100.143.50:554/live/device0/channel0/stream0' \
DB_HOST=localhost DB_PORT=5434 DB_USER=attendance_dev DB_PASSWORD=devpass DB_NAME=attendance \
DETECTION_MODEL=yolov11n-face RECOGNITION_MODEL=arcface_r50 \
  bash scripts/run_with_gpu.sh .venv/bin/python scripts/recognize_tracked.py
```

---

## 2. Kunlik ishga tushurish (qisqa)

```bash
cd /home/nsn/Workspace/sammu/attendance_project

# Containerlar ishlayaptimi?
docker ps | grep "attendance-"

# Agar to'xtagan bo'lsa:
docker compose -f deploy/docker/docker-compose.yml up -d postgres redis

# Demo:
CAMERA_SOURCE='rtsp://admin:Securus@2468@10.100.143.50:554/live/device0/channel0/stream0' \
DB_HOST=localhost DB_PORT=5434 DB_USER=attendance_dev DB_PASSWORD=devpass DB_NAME=attendance \
DETECTION_MODEL=yolov11n-face RECOGNITION_MODEL=arcface_r50 \
  bash scripts/run_with_gpu.sh .venv/bin/python scripts/recognize_tracked.py
```

**Demo hotkeys:** `Q` — yopish | `S` — screenshot (`/tmp/cam_test/tracked_*.jpg`)

---

## 3. Muammolar va yechimlar

---

### 🔴 Kamera topilmaydi / IP o'zgardi

**Belgilar:** `RuntimeError: Failed to open RTSP` yoki ping javob bermasa.

**Sabab:** Kamera DHCP'dan yangi IP olgan (PoE reset bo'lganda).

**Qadam 1 — Kamera IP sini aniqlash:**
```bash
python3 - <<'PY'
import socket, re
sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 4)
sock.bind(('10.100.143.116', 0))
probe = '<?xml version="1.0"?><soap:Envelope xmlns:soap="http://www.w3.org/2003/05/soap-envelope" xmlns:wsa="http://schemas.xmlsoap.org/ws/2004/08/addressing" xmlns:tns="http://schemas.xmlsoap.org/ws/2005/04/discovery" xmlns:tds="http://www.onvif.org/ver10/device/wsdl"><soap:Header><wsa:Action soap:mustUnderstand="1">http://schemas.xmlsoap.org/ws/2005/04/discovery/Probe</wsa:Action><wsa:MessageID>uuid:x</wsa:MessageID><wsa:To soap:mustUnderstand="1">urn:schemas-xmlsoap-org:ws:2005:04:discovery</wsa:To></soap:Header><soap:Body><tns:Probe><tns:Types>tds:Device</tns:Types></tns:Probe></soap:Body></soap:Envelope>'
for _ in range(3): sock.sendto(probe.encode(), ('239.255.255.250', 3702))
sock.settimeout(5)
seen = {}
try:
    while True:
        data, addr = sock.recvfrom(8192)
        ip = addr[0]
        if ip in seen: continue
        body = data.decode('utf-8', errors='replace')
        scopes = re.search(r'<[^>]*Scopes[^>]*>([^<]+)<', body)
        name = "?"
        if scopes:
            for tok in scopes.group(1).split():
                if 'name/' in tok.lower(): name = tok.split('/')[-1]
        seen[ip] = name
        if name not in ('Dahua', 'pp'):
            print(f"✅ KAMERA: {ip}  →  https://{ip}")
except socket.timeout:
    pass
PY
```

**Qadam 2 — Static IP qayta o'rnatish:**
1. Topilgan yangi IP: `https://[yangi_ip]` ga kiring
2. Login: `admin` / `Securus@2468`
3. **Network → Ethernet → DHCP belgisin olib tashlang**
4. IPv4: `10.100.143.50` → **Modify**

> ⚠️ Bu ish bir marta qilingan (2026-05-21). Agar yana takrorlansa,
> kamera factory reset bo'lgan demak.

---

### 🔴 Database bo'sh (workers=0, embeddings=0)

**Belgilar:** Ekranda hamma "unknown" ko'rinadi.

```bash
# Tekshirish
docker exec attendance-postgres psql -U attendance_dev -d attendance -c \
  "SELECT count(*) AS users, (SELECT count(*) FROM user_embeddings) AS emb FROM users"

# Yechim — test_data dan qayta enroll:
cd /home/nsn/Workspace/sammu/attendance_project
bash scripts/run_with_gpu.sh .venv/bin/python scripts/enroll_workers.py --truncate
```

---

### 🔴 Docker containerlar to'xtagan

**Belgilar:** `connection refused` xatosi.

```bash
# Holat
docker ps | grep attendance-

# Qayta ishga tushurish
cd /home/nsn/Workspace/sammu/attendance_project
docker compose -f deploy/docker/docker-compose.yml up -d postgres redis

# Tayyor bo'lishini kutish
until docker exec attendance-postgres pg_isready -U attendance_dev >/dev/null 2>&1; do sleep 1; done
echo "✅ Postgres tayyor"
```

---

### 🔴 GPU ishlamaydi / FPS 7-10 ga tushdi

**Belgilar:** `CUDA env configured` yo'q, sekin ishlamoqda.

```bash
# GPU tekshirish
nvidia-smi | head -5

# MUHIM: GPU bilan ishga tushurish uchun doim shu skript ishlatilsin:
bash scripts/run_with_gpu.sh .venv/bin/python scripts/recognize_tracked.py
#      ↑↑↑ bu yo'q bo'lsa CUDA ishlamaydi
```

---

### 🔴 RTSP 401 Unauthorized

**Belgilar:** `method DESCRIBE failed: 401 Unauthorized`

**Yechim:**
- `https://10.100.143.50` → login: `admin` / `Securus@2468`
- Agar parol o'zgargan bo'lsa: kamerani factory reset qiling (reset tugmasini 10s bosib turing)

---

### 🟡 Yuz aniqlanmaydi (faces=0 ko'p)

| Sabab | Yechim |
|-------|--------|
| Kameradan >3m uzoq | Yaqinroq turing |
| Yorug'lik past | Chiroq yoqing |
| Yon profil | Kameraga to'g'ri qarang |
| Juda tez harakat | Sekinroq harakatlaning |

---

### 🟡 Confidence past (0.40–0.55) — sariq bbox

Ko'proq enrollment foto qo'shing:
```bash
# test_data/workers/[Ism]/ papkaga 1-2 yangi foto qo'yib:
bash scripts/run_with_gpu.sh .venv/bin/python scripts/enroll_workers.py --truncate
```

---

## 4. Foydali buyruqlar

```bash
# Kamera tirikmi?
ping -c 1 10.100.143.50

# Yozilgan eventlar (so'nggi 10 ta)
docker exec attendance-postgres psql -U attendance_dev -d attendance -c \
  "SELECT full_name, ROUND(confidence::numeric,3) sim, seen_at
   FROM recognition_events ORDER BY seen_at DESC LIMIT 10"

# Enrolled workerlar ro'yxati
docker exec attendance-postgres psql -U attendance_dev -d attendance -c \
  "SELECT u.id, u.full_name, count(e.id) AS photos
   FROM users u LEFT JOIN user_embeddings e ON e.user_id=u.id
   GROUP BY u.id, u.full_name ORDER BY u.id"

# Oxirgi screenshot
ls -lhrt /tmp/cam_test/tracked_*.jpg 2>/dev/null | tail -3

# Barcha eventlarni tozalash (yangi demo oldidan)
docker exec attendance-postgres psql -U attendance_dev -d attendance -c \
  "TRUNCATE TABLE recognition_events, sync_outbox"
```

---

## 5. Konfiguratsiya fayllari

| Fayl | Mazmun | Git'da? |
|------|--------|---------|
| `config/dev.env` | Umumiy sozlamalar | ✅ |
| `config/base.env` | AI model, threshold | ✅ |
| `config/secrets/development.secrets.env` | RTSP URL + DB parol | ❌ gitignored |

**Muhim sozlamalar** (`config/base.env`):
```ini
AI_CONFIDENCE_THRESHOLD=0.50   # Dan past → "unknown"
DETECTION_MODEL=yolov11n-face  # Tez va aniq
RECOGNITION_MODEL=arcface_r50  # 100% rank-1, 24ms
```

---

## 6. sammu.uz integratsiya

```bash
# API token tekshirish (read-only)
curl -s "https://www.sammu.uz/uz/api?type=batch-profile-photos&token=***REMOVED***" \
  | python3 -c "import json,sys; d=json.load(sys.stdin); print(f\"ok={d['ok']}  workers={len(d['result'])}\")"
# Kutilgan: ok=True  workers=2365

# Visit event yuborish (manual test — REAL PRODUCTION'GA YOZADI!)
# ⚠️ Faqat test uchun va user_id haqiqiy bo'lganda ishlatish
```

**Photo download bloker:** `sammu.uz file/download` endpoint session auth talab qiladi.
Talep: [`docs/sammu_uz_api_request.md`](sammu_uz_api_request.md) — sammu.uz team'ga yuborilgan.

---

## 7. Tizim arxitekturasi

```
Kamera RTSP (25fps, 2560×1440)
        ↓
  RTSPGrabber (FFmpeg, exponential reconnect)
        ↓
  FacePipeline (GPU, ~15ms):
    YOLO → bbox | 2d106det → 5pt | warpAffine → 112px | ArcFace R50 → 512-D
        ↓
  FaceByteTracker (ByteTrack, stable track IDs)
        ↓
  TrackResolver (per-frame voting, best similarity wins)
        ↓
  pgvector HNSW (0.5ms, 39 embeddings)
        ↓
  recognition_events  →  sync_outbox  →  sammu.uz visit-api
```

---

## 8. Kamera MAC manzili

**WS-I4N1C1** MAC: `b4:6a:e0:23:cf:5d`  
Static IP: `10.100.143.50`  
Web UI: `https://10.100.143.50` | Login: `admin` / `Securus@2468`

---

*Muammo bo'lsa: s.narzullayev@tassvision.ai*
