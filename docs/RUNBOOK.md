# RUNBOOK — Production Operations

**Maqsad:** Production'da nima qilish kerakligi haqida aniq qadam-baqadam.
**Audience:** DevOps, SRE, on-call developer

---

## 1. Quick Reference

```bash
# Tezkor health check
curl https://attendance.sammu.uz/health

# Service status
systemctl status attendance-*

# Logs (real-time)
journalctl -f -u attendance-api -u attendance-worker-ai

# Recent errors
tail -100 /var/log/attendance/errors_$(date +%F).log | jq .

# DB shell
psql -U sas_prod -d attendance

# Redis shell
redis-cli

# Grafana
https://grafana.attendance.sammu.uz   (admin / from secrets)
```

---

## 2. Incident Response — General Flow

```
1. ACKNOWLEDGE  — Telegram alert kelganda 5 daqiqada javob ber
2. ASSESS       — Severity (P0-P3) aniqlash
3. STABILIZE    — Production'ni qaytarish (root cause emas)
4. INVESTIGATE  — Asl sabab topish
5. FIX          — Permanent fix
6. VERIFY       — Test on staging → prod
7. POSTMORTEM   — 24 hour ichida (P0/P1 majburiy)
```

---

## 3. Common Incidents

### 3.1 🔴 P0 — API down (everyone affected)

**Symptoms:** `/health` returns 500/timeout, dashboard does not load.

**Steps:**
```bash
# 1. Check service status
systemctl status attendance-api

# 2. Restart service
sudo systemctl restart attendance-api

# 3. Wait 30s, check again
sleep 30 && curl https://attendance.sammu.uz/health

# 4. Check logs
journalctl -u attendance-api -n 100 --no-pager

# 5. Check DB connection
psql -U sas_prod -d attendance -c "SELECT 1;"

# 6. Check Redis
redis-cli PING

# 7. If still down → check disk
df -h
```

**Escalation:** P0 + 15 daqiqa fix bo'lmasa → CTO chaqirish.

---

### 3.2 🟠 P1 — Kamera offline

**Symptoms:** Grafana alert "Camera offline > 5 min".

**Steps:**
```bash
# 1. Check RTSP stream manually
ffprobe rtsp://${CAMERA_IP}:554/stream

# 2. Ping camera
ping ${CAMERA_IP}

# 3. Check worker logs
journalctl -u attendance-worker-ai -n 100 | grep -i "rtsp\|camera"

# 4. Restart worker
sudo systemctl restart attendance-worker-ai

# 5. If still no signal:
#    - Check camera power
#    - Check network switch
#    - Check Nginx logs
```

**Notification:** Universitet IT team'ga xabar (kamera physical maintenance kerak bo'lishi mumkin).

---

### 3.3 🟠 P1 — Sync queue backlog (sammu.uz down)

**Symptoms:** `sync_outbox` jadvali 10K+ pending events.

**Steps:**
```bash
# 1. Check pending count
psql -U sas_prod -d attendance -c "
  SELECT status, COUNT(*) FROM sync_outbox GROUP BY status;
"

# 2. Check why fails
psql -U sas_prod -d attendance -c "
  SELECT status, error_message, COUNT(*)
  FROM sync_outbox
  WHERE status='failed'
  GROUP BY status, error_message
  ORDER BY 3 DESC
  LIMIT 10;
"

# 3. Check sammu.uz API
curl -I https://sammu.uz/api/v1/health

# 4. If sammu.uz is down → wait, queue accumulates (OK)
# 5. If sammu.uz returns 4xx → check our payload (we sent bad data)
# 6. Manually retry failed:
psql -U sas_prod -d attendance -c "
  UPDATE sync_outbox SET status='pending', retry_count=0
  WHERE status='failed' AND retry_count >= 6;
"
```

**Capacity:** Queue can hold 100K events (~3 oy buffer for 1000 events/day).

---

### 3.4 🟡 P2 — GPU OOM (Out of Memory)

**Symptoms:** AI worker crashing, logs show CUDA OOM.

**Steps:**
```bash
# 1. Check GPU status
nvidia-smi

# 2. Restart worker (auto via systemd, but verify)
sudo systemctl restart attendance-worker-ai

# 3. Check VRAM usage
watch -n 1 nvidia-smi

# 4. If recurring → reduce batch_size in config:
#    AI_BATCH_SIZE=4 (default 8)

# 5. If GPU temp > 85°C → check cooling
```

---

### 3.5 🟡 P2 — Database slow

**Symptoms:** API p95 > 500ms, Grafana shows slow queries.

**Steps:**
```bash
# 1. Active queries
psql -U sas_prod -d attendance -c "
  SELECT pid, state, query, EXTRACT(EPOCH FROM (NOW() - query_start)) AS duration
  FROM pg_stat_activity
  WHERE state != 'idle'
  ORDER BY duration DESC
  LIMIT 10;
"

# 2. Kill long-running query
psql -U sas_prod -d attendance -c "SELECT pg_terminate_backend(<pid>);"

# 3. Check table bloat
psql -U sas_prod -d attendance -c "
  SELECT schemaname, tablename, n_live_tup, n_dead_tup
  FROM pg_stat_user_tables
  WHERE n_dead_tup > 1000
  ORDER BY n_dead_tup DESC;
"

# 4. Vacuum if needed
psql -U sas_prod -d attendance -c "VACUUM ANALYZE recognition_events;"

# 5. Check partition cleanup (old partitions dropped?)
psql -U sas_prod -d attendance -c "
  SELECT relname FROM pg_class
  WHERE relname LIKE 'recognition_events_%'
  ORDER BY relname;
"
```

---

### 3.6 🟡 P2 — Recognition accuracy drop

**Symptoms:** Talabalar shikoyat qilyapti: "Meni tanimadi" / "Boshqa odam ko'rsatdi".

**Steps:**
```bash
# 1. Check confidence threshold
grep AI_CONFIDENCE_THRESHOLD /var/lib/attendance/.env

# 2. Look at recent low-confidence events
psql -U sas_prod -d attendance -c "
  SELECT user_id, confidence, seen_at, snapshot_url
  FROM recognition_events
  WHERE seen_at >= NOW() - INTERVAL '1 hour'
  ORDER BY confidence ASC
  LIMIT 20;
"

# 3. Check for stale embeddings (user changed haircut/glasses)
# Manual review snapshots vs reference photos

# 4. Regenerate embeddings for problem users
uv run scripts/regenerate_embedding.py --user-id 12345

# 5. If systemic — check lighting at camera location
```

---

### 3.7 🔷 P3 — Disk filling up

**Symptoms:** Grafana alert "disk_used > 80%".

**Steps:**
```bash
# 1. Check what's big
du -sh /var/log/attendance /var/storage/attendance /var/lib/postgresql

# 2. Old logs (auto-rotate should handle, but verify)
find /var/log/attendance -mtime +90 -delete

# 3. Old snapshots
find /var/storage/attendance/snapshots -mtime +30 -delete

# 4. Drop old PG partitions
psql -U sas_prod -d attendance -c "
  DROP TABLE IF EXISTS recognition_events_$(date -d '90 days ago' +%Y_%m_%d);
"
```

---

## 4. Maintenance Procedures

### 4.1 Restart services (planned)

```bash
# Graceful restart with zero downtime — not possible (single PC pilot)
# Maintenance window: 2-4 AM UZT

# 1. Notify users via dashboard banner (Phase B)
# 2. Drain Celery
celery -A apps.backend.celery_app control shutdown

# 3. Stop services in order
sudo systemctl stop attendance-frontend
sudo systemctl stop attendance-api
sudo systemctl stop attendance-worker-ai
sudo systemctl stop attendance-worker-sync
sudo systemctl stop attendance-beat

# 4. Start services in reverse order
sudo systemctl start attendance-beat
sudo systemctl start attendance-worker-sync
sudo systemctl start attendance-worker-ai
sudo systemctl start attendance-api
sudo systemctl start attendance-frontend

# 5. Verify
curl https://attendance.sammu.uz/health
```

### 4.2 Database migration

```bash
# 1. Backup current schema
pg_dump -U sas_prod -s -d attendance > /tmp/schema_$(date +%F).sql

# 2. Test migration on staging
ssh staging
cd /opt/attendance
git pull
uv run alembic upgrade head

# 3. If OK → production
ssh production
cd /opt/attendance
git pull
uv run alembic upgrade head

# 4. Verify
uv run alembic current
```

### 4.3 Rollback deployment

```bash
# 1. Identify last known good commit
git log --oneline -10

# 2. Stop services
make stop

# 3. Checkout previous version
git checkout <good-commit>

# 4. If schema changed — DOWN migration first
uv run alembic downgrade <prev-rev>

# 5. Start services
make start

# 6. Verify
curl https://attendance.sammu.uz/health
```

---

## 5. Monitoring Dashboards

| Dashboard | URL | Purpose |
|-----------|-----|---------|
| System Overview | https://grafana.../d/system | Rektor, CTO |
| AI Pipeline | https://grafana.../d/ai | Recognition stats |
| Sync Queue | https://grafana.../d/sync | Outbound queue health |
| Database | https://grafana.../d/db | PG performance |
| API Performance | https://grafana.../d/api | p50, p95, p99 |
| Camera Health | https://grafana.../d/camera | Uptime per camera |

---

## 6. Backup & Recovery

**Local backup:** YO'Q (ADR-008 — sammu.uz is master).

**If Edge PC dies completely:**
1. Replace hardware
2. Run `./deploy/systemd/install.sh`
3. `make switch ENV=production`
4. `uv run scripts/initial_sync.py` (re-fetches users from sammu.uz)
5. Embeddings regenerate on first sync
6. Service resumes — 0 historical loss (sammu.uz has all)
7. Local 30-day cache lost — acceptable

---

## 7. Contact Escalation

| Level | Contact | When |
|-------|---------|------|
| L1 | On-call DevOps | Always first |
| L2 | Tech Lead | P1+ after 30 min |
| L3 | CTO | P0 + production launch issues |
| External | Universitet IT | Camera/network/power |
| External | Yii2 team | sammu.uz API issues |

Telegram: `#attendance-incidents`
Email: `oncall@attendance.sammu.uz`

---

## 8. Postmortem Template

```markdown
# Postmortem — <incident title>
**Date:** YYYY-MM-DD
**Severity:** P0/P1/P2
**Duration:** <start> → <end>

## Impact
- Affected users: ...
- Affected services: ...
- Data loss: yes/no

## Timeline
- HH:MM — Alert received
- HH:MM — Investigation started
- HH:MM — Root cause identified
- HH:MM — Fix deployed
- HH:MM — Verified resolved

## Root Cause
<detailed explanation>

## What Went Well
- ...

## What Went Wrong
- ...

## Action Items
- [ ] <fix-1> (owner: ..., due: ...)
- [ ] <fix-2> ...

## Lessons Learned
<key insights>
```

---

**End of RUNBOOK.**
