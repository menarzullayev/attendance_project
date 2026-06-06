# STATE — Live Project Status

**Last sync:** 2026-06-06T17:47:00Z
**Current Phase:** Phase 5 prep — **university delivery package ready**
**Next:** Real GPU + RTSP + Yii2 pilot at university

---

## ✅ University delivery (2026-06-06)

### One-click launcher
| Artifact | Path | Status |
|----------|------|--------|
| Launcher | `./attendance` | ✅ |
| Binary | `dist/binary/attendance-server` (191 MB) | ✅ |
| Delivery tarball | `dist/attendance-university-2026-06-06.tar.gz` (189 MB) | ✅ |
| Config template | `config/university.env.example` | ✅ |
| Package script | `make package` / `scripts/package_delivery.sh` | ✅ |

### Universitetda ishga tushirish
```bash
tar -xzf attendance-university-2026-06-06.tar.gz
cd attendance-university-2026-06-06
cp .env.example .env && nano .env   # RTSP + token (dinamik, paketga qotirilmaydi)
./attendance
# → API: http://SERVER_IP:8000/docs
# Kamera/token o'zgarganda: nano .env && ./attendance
```

### Architecture (simplified production)
- **Single process:** FastAPI + camera + AI + sync + enrollment (asyncio tasks)
- **Database:** SQLite (`data/attendance.sqlite3`)
- **Auth:** Network-level (JWT removed — Zero Trust VPN)
- **UI:** API-only (Swagger `/docs`)
- **Deploy:** `./attendance` binary-first (no uv/Python required at university)

---

## ✅ Tests
- **107 passed**, 0 failed (2026-06-06)
- Fixed: auth flow tests (JWT removed), Yii2 mapper (`_user_from_batch`)
- Fixed: Alembic revision chain (`0001_initial_schema` → `20260606_0002`)

---

## ⏳ Pending (university pilot)

- [ ] Real RTSP camera smoke test on university network
- [ ] Real Yii2 API end-to-end (batch-profile-photos + visit-api)
- [ ] 1-week shadow mode pilot
- [ ] Biometric consent forms (legal)
- [ ] University admin sign-off

---

## 🔔 Events Log

```
2026-06-06T17:47Z [INFO]  University delivery package built (189 MB tarball)
2026-06-06T17:46Z [INFO]  PyInstaller binary fixed (migrations + alembic env sync)
2026-06-06T17:40Z [INFO]  ./attendance wrapper created (start/setup/status)
2026-06-06T17:38Z [INFO]  107 tests passing (7 failures fixed)
2026-06-06T17:32Z [INFO]  University readiness assessment completed
2026-05-21T01:40Z [INFO]  Phases 0-4 milestone achieved
```

---

## 🚀 Developer commands

```bash
./attendance              # start (binary or Python fallback)
./attendance setup        # deps + migrate (dev only)
./attendance status       # health check
make binary               # rebuild PyInstaller binary
make package              # build university tarball
make test                 # pytest (107 tests)
```
