# Production Handoff Checklist — Sammu Attendance

**Build:** 2026-06-06 19:20  
**Package:** `dist/attendance-university-2026-06-06.zip` (2.4 GB)

## Before shipping to university

- [x] GPU binary built (`make binary`)
- [x] Delivery ZIP built (`make package`)
- [x] AI models bundled (YOLO + ArcFace + landmark)
- [x] Relative paths in all templates
- [x] RTSP credentials masked in logs
- [x] Local health check passes
- [x] Yii2 sync: 2376 users fetched
- [x] Enrollment: 1887+ embeddings verified
- [ ] Remaining 489 pending users (batch finishing in background)

## University PC requirements

- Ubuntu 22.04 / 24.04 LTS
- NVIDIA driver installed (RTX 3060+)
- 8 GB+ RAM
- Internet for Yii2 API (first enrollment)

## Install steps

```bash
unzip attendance-university-2026-06-06.zip
cd attendance-university-2026-06-06
nano in.env          # CAMERA_SOURCE, YII2_API_TOKEN
./attendance in      # kirish (port 8080)
# Ikki kamera: nano out.env && ./attendance out   (port 8081)
```

Required `in.env` / `out.env` fields:

```bash
CAMERA_SOURCE=rtsp://LOGIN:PAROL@IP:554/...
YII2_API_TOKEN=<university-token>
```

Paths stay relative (do not edit):

```bash
DB_PATH=data/attendance-in.db
LOG_DIR=logs/attendance-in
```

## Post-install verification

```bash
./attendance status   # PID + log file ko'rsatadi
tail -f logs/attendance-in/*.log
python scripts/verify_enrollment_db.py   # after enrollment batch completes
```

Asosiy log qatorlar:
- `AI inference device: CUDAExecutionProvider (GPU)`
- `workers started count=2`
- `visit pushed to sammu.uz`

## Support

- **CTO:** s.narzullayev@tassvision.ai
- **Runbook:** `docs/RUNBOOK.md`
