# ADR-010: systemd Primary + Docker Dynamic Alternative

**Status:** ACCEPTED
**Sana:** 2026-05-20

## Context

Deployment uchun 4 variant:
1. Docker Compose + Caddy
2. Kubernetes (k3s)
3. Bare metal (systemd)
4. Docker Compose + Traefik

Hardware: 1 PC pilot. Kelajakda scaling.

## Decision

**Dual deployment** strategiyasi:
- **PRIMARY:** systemd unit files (bare-metal performance)
- **DYNAMIC ALTERNATIVE:** Docker Compose (containerized)

Foydalanuvchi tanlaydi: `make deploy MODE=systemd` yoki `make deploy MODE=docker`.

### Repo struktura
```
deploy/
├── systemd/                  # PRIMARY
│   ├── attendance-api.service
│   ├── attendance-worker-ai.service
│   ├── attendance-worker-sync.service
│   ├── attendance-beat.service
│   ├── attendance-frontend.service
│   ├── install.sh
│   └── uninstall.sh
├── docker/                   # DYNAMIC
│   ├── docker-compose.yml
│   ├── docker-compose.prod.yml
│   ├── Dockerfile.backend
│   ├── Dockerfile.frontend
│   ├── Dockerfile.worker-ai
│   └── Dockerfile.worker-sync
├── nginx/                    # Both modes use this
│   └── attendance.conf
└── shared/
    └── postgres-init.sql
```

## Consequences

### Positive
- ✅ systemd — eng tez performance (no container overhead)
- ✅ Docker — reproducibility, easy multi-PC scaling
- ✅ Foydalanuvchi tanlovi (preferences/expertise)
- ✅ Migration path: systemd → Docker → K8s (kod o'zgarmaydi)

### Negative
- ⚠ 2 ta deploy approach maintenance
- ⚠ Testing CI'da ikkala mode'da ham
- ⚠ Docs duplicate (qisman)

### Mitigation
- Shared Makefile targets
- Shared env config
- CI tests both modes (parallel)

## When to use which?

| Scenario | Recommended |
|----------|-------------|
| 1 PC pilot (hozir) | systemd |
| Multi-server | Docker Compose |
| Cloud/K8s | Docker → K8s (Helm) |
| Dev (laptop) | Docker Compose |
| GPU debugging | systemd (no CUDA-Docker complexity) |
| Production university | systemd (long-running, stable) |

## Implementation Notes

### systemd example
```ini
# deploy/systemd/attendance-api.service
[Unit]
Description=Attendance API (FastAPI)
After=network.target postgresql.service redis.service
Requires=postgresql.service redis.service

[Service]
Type=simple
User=attendance
Group=attendance
WorkingDirectory=/opt/attendance/apps/backend
EnvironmentFile=/opt/attendance/.env
ExecStart=/opt/attendance/.venv/bin/uvicorn main:app --host 127.0.0.1 --port 8000 --workers 4
Restart=on-failure
RestartSec=10
StandardOutput=journal
StandardError=journal

[Install]
WantedBy=multi-user.target
```

### Docker example
```yaml
# deploy/docker/docker-compose.prod.yml
services:
  api:
    build:
      context: ../..
      dockerfile: deploy/docker/Dockerfile.backend
    env_file: ../../.env
    restart: unless-stopped
    depends_on:
      postgres: {condition: service_healthy}
      redis: {condition: service_healthy}
```

## Migration Future

Phase B (5+ kameralar):
- systemd qoladi (single edge node)
- Yoki Docker Compose ko'p edge node uchun

Phase C (markaziy server, 50+ kameralar):
- Docker → K8s migration
- Helm chart yoziladi
- Kod o'zgarmaydi (faqat orchestration)

## References
- CONSTITUTION §8
- DEPLOY_CONFIG.md
- STACK.md §3
