# DEPLOY CONFIG — 1-Click Environment Switch

> **CURRENT REALITY (2026-06-06):** Production deploy — **yagona `.env`** (root), `./attendance` binary, SQLite. `config/dev.env` / `make switch` hali to‘liq emas; universitet paketi `.env` bilan keladi. Quyidagi `config/base.env` PG/Redis/JWT — kelajak/reja hujjati.

**STATUS:** ✅ APPROVED
**Maqsad:** `cp config/<env>.env .env` → `make restart` → ish tayyor.

---

## 1. Konfiguratsiya hierarchy

```
config/
├── base.env              # umumiy (har env'da bor)
├── dev.env               # lokal development
├── staging.env           # universitet test
├── prod.env              # production
└── secrets/              # gitignore'da
    ├── dev.secrets.env
    ├── staging.secrets.env
    └── prod.secrets.env
```

Yuklash tartibi (pydantic-settings):
1. `base.env`
2. `<env>.env` (override)
3. `<env>.secrets.env` (override)
4. Real OS env vars (highest priority)

---

## 2. `config/base.env` (har joyda bor)

```bash
# Application
APP_NAME=sammu-attendance-system
APP_VERSION=1.0.0
API_PREFIX=/api/v1
LOG_LEVEL=INFO
LOG_FORMAT=json

# Database (PostgreSQL default)
DB_ENGINE=postgresql
DB_PORT=5432
DB_NAME=attendance
DB_POOL_SIZE=20
DB_POOL_OVERFLOW=10

# Redis
REDIS_PORT=6379
REDIS_DB=0
REDIS_PASSWORD=

# JWT
JWT_ALGORITHM=RS256
JWT_ACCESS_TOKEN_TTL_SECONDS=900       # 15 min
JWT_REFRESH_TOKEN_TTL_SECONDS=604800    # 7 days

# AI
AI_MODEL_NAME=buffalo_l
AI_DETECTION_SIZE=640
AI_CONFIDENCE_THRESHOLD=0.50
AI_DEDUPE_WINDOW_SECONDS=10

# Sync
SYNC_BATCH_SIZE=100
SYNC_INTERVAL_SECONDS=60
SYNC_MAX_RETRY=6

# Rate limiting
RATE_LIMIT_PER_MINUTE=100

# Storage
STORAGE_BACKEND=local
STORAGE_LOCAL_PATH=/var/storage/attendance
SNAPSHOT_RETENTION_DAYS=30
LOG_RETENTION_DAYS=90
```

---

## 3. `config/dev.env` (Stage 1 — Simulation)

```bash
# Inherit base
ENVIRONMENT=development
DEBUG=true

# Camera — VIDEO FILE (no real RTSP)
CAMERA_MODE=video_file
CAMERA_SOURCE=tests/fixtures/sample_streams/main_gate.mp4
CAMERA_LOOP=true

# AI — CPU (no GPU on dev laptop)
AI_DEVICE=cpu
AI_PROVIDERS=CPUExecutionProvider

# Database — Local Docker
DB_HOST=localhost
DB_USER=attendance_dev
DB_PASSWORD=devpass

# Redis — Local Docker
REDIS_HOST=localhost

# Yii2 — Mock server
YII2_API_BASE_URL=http://localhost:9999/api/v1
YII2_API_TOKEN=mock_token_dev
YII2_WEBHOOK_SECRET=mock_secret_dev

# Master sync — DISABLED (no real sammu.uz)
MASTER_SYNC_ENABLED=false

# Frontend
NEXT_PUBLIC_API_URL=http://localhost:8000
NEXT_PUBLIC_WS_URL=ws://localhost:8000/ws/events

# Logging
LOG_LEVEL=DEBUG

# CORS — permissive for dev
CORS_ALLOWED_ORIGINS=http://localhost:3000,http://127.0.0.1:3000
```

---

## 4. `config/staging.env` (Stage 2 — Universitet Test)

```bash
ENVIRONMENT=staging
DEBUG=false

# Camera — REAL RTSP
CAMERA_MODE=rtsp
CAMERA_SOURCE=rtsp://192.168.1.50:554/stream
CAMERA_RTSP_USERNAME=admin
# Password in secrets
CAMERA_RTSP_TIMEOUT=10

# AI — GPU
AI_DEVICE=cuda
AI_PROVIDERS=CUDAExecutionProvider,CPUExecutionProvider

# Database — Production-grade PG on same machine
DB_HOST=localhost
DB_USER=sas_staging
# Password in secrets

# Redis
REDIS_HOST=localhost

# Yii2 — Still MOCK (Yii2 team not ready yet)
YII2_API_BASE_URL=http://localhost:9999/api/v1
YII2_API_TOKEN=mock_token_staging

# Master sync — DISABLED (still using mock)
MASTER_SYNC_ENABLED=false

# Frontend
NEXT_PUBLIC_API_URL=https://staging.attendance.sammu.uz
NEXT_PUBLIC_WS_URL=wss://staging.attendance.sammu.uz/ws/events

# Logging
LOG_LEVEL=INFO

# CORS — strict
CORS_ALLOWED_ORIGINS=https://staging.attendance.sammu.uz
```

---

## 5. `config/prod.env` (Stage 3 — Production)

```bash
ENVIRONMENT=production
DEBUG=false

# Camera — REAL RTSP (production camera)
CAMERA_MODE=rtsp
CAMERA_SOURCE=rtsp://${CAMERA_IP}:${CAMERA_PORT}/${CAMERA_PATH}
CAMERA_RTSP_TIMEOUT=10

# AI — GPU (production hardware)
AI_DEVICE=cuda
AI_PROVIDERS=CUDAExecutionProvider

# Database
DB_HOST=localhost
DB_USER=sas_prod

# Redis
REDIS_HOST=localhost

# Yii2 — REAL sammu.uz
YII2_API_BASE_URL=https://sammu.uz/api/v1
# Token in secrets

# Master sync — ENABLED!
MASTER_SYNC_ENABLED=true
MASTER_SYNC_ENDPOINT=https://sammu.uz/api/v1/attendance/events/batch

# Frontend
NEXT_PUBLIC_API_URL=https://attendance.sammu.uz
NEXT_PUBLIC_WS_URL=wss://attendance.sammu.uz/ws/events

# Logging
LOG_LEVEL=WARNING

# Security
CORS_ALLOWED_ORIGINS=https://attendance.sammu.uz
SESSION_COOKIE_SECURE=true
SESSION_COOKIE_SAMESITE=strict

# Performance
DB_POOL_SIZE=50
DB_POOL_OVERFLOW=20
RATE_LIMIT_PER_MINUTE=200
```

---

## 6. `config/secrets/<env>.secrets.env` (gitignore'da!)

```bash
# DB passwords
DB_PASSWORD=<strong-random>

# Camera RTSP password
CAMERA_RTSP_PASSWORD=<from-camera-vendor>

# Yii2 tokens (rotate monthly)
YII2_API_TOKEN=<jwt>
YII2_WEBHOOK_SECRET=<random-256-bit>

# JWT keys (RS256 — 2 fayl)
JWT_PRIVATE_KEY_PATH=/etc/attendance/keys/jwt-private.pem
JWT_PUBLIC_KEY_PATH=/etc/attendance/keys/jwt-public.pem

# Encryption keys
ENCRYPTION_KEY_AES256=<base64-32-bytes>

# Telegram alerts
TELEGRAM_BOT_TOKEN=<bot-token>
TELEGRAM_CHAT_ID=<chat-id>

# Bootstrap admin
BOOTSTRAP_ADMIN_EMAIL=admin@sammu.uz
BOOTSTRAP_ADMIN_PASSWORD=<strong-random>
```

---

## 7. Loading Logic

```python
# apps/backend/config/settings.py
from pydantic_settings import BaseSettings, SettingsConfigDict
from pathlib import Path
import os

class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=[
            "config/base.env",
            f"config/{os.getenv('ENVIRONMENT', 'development')}.env",
            f"config/secrets/{os.getenv('ENVIRONMENT', 'development')}.secrets.env",
        ],
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # All fields...
    ENVIRONMENT: str = "development"
    DEBUG: bool = False
    ...
```

---

## 8. 1-Click Switch Commands

```bash
# Stage 1 → Stage 2 (Dev → Staging)
make switch ENV=staging
# Behind: cp config/staging.env .env + restart services

# Stage 2 → Stage 3 (Staging → Production)
make switch ENV=production
# Behind: cp config/prod.env .env + secrets check + restart

# Rollback
make switch ENV=staging
```

---

## 9. Validation Before Switch

`make switch` ichida:
1. Target env file mavjudligini tekshirish
2. Required env vars borligi (mongo bo'lmagan field'larni topish)
3. Secrets fayli mavjudligi
4. Database migration status check
5. Dependency check (PG, Redis ishlayaptimi)
6. Backup current state
7. Switch + restart

---

## 10. Production Deploy Checklist

```
1. [ ] All secrets in /etc/attendance/secrets/ (chmod 600)
2. [ ] JWT keys generated (openssl genrsa)
3. [ ] LUKS volume for PostgreSQL data
4. [ ] TLS cert (Let's Encrypt)
5. [ ] Firewall rules (only 80/443 public)
6. [ ] Telegram alert bot configured
7. [ ] Backup: nope (sammu.uz is master)
8. [ ] Initial Yii2 sync executed
9. [ ] Bootstrap admin user created
10.[ ] Smoke test (curl /health, login)
11.[ ] systemctl enable all services
12.[ ] Reboot test — auto-start works
```

---

**End of Deploy Config.**
