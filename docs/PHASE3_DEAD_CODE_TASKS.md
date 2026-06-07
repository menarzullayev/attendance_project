# Phase 3 — Schema & Stub Cleanup

**Completed:** 2026-06-06  
**Result:** 64 tests passed, backend prod LOC 7,025 → **6,754** (−271, −3.9%)

| ID | Task | Status |
|----|------|--------|
| SAS-T-0530 | `auth_users` drop (ADR-013 + migration) | ✅ DONE |
| SAS-T-0531 | `infrastructure/security/` stub olib tashlash | ✅ DONE |
| SAS-T-0532 | `face_byte_tracker.py` olib tashlash | ✅ DONE |
| SAS-T-0533 | `seed_cameras.py` → archive (psycopg stale) | ✅ DONE |
| SAS-T-0534 | `make seed` path + `seed_dev` tozalash | ✅ DONE |
| SAS-T-0535 | `ai_db` enrollment helpers + `verify_enrollment_db` | ✅ DONE |
| SAS-T-0536 | `IYii2Client` org stub trim | ✅ DONE |
| SAS-T-0537 | `reports.py` in-memory stub olib tashlash | ✅ DONE |
| SAS-T-0538 | Prometheus metrics → `infrastructure/metrics.py` + wire | ✅ DONE |
| SAS-T-0539 | pytest verify | ✅ DONE (64 passed) |

## Qo'shilgan

- `docs/ADR/013-drop-auth-users.md`
- `alembic/versions/20260606_0004_drop_auth_users.py`
- `infrastructure/metrics.py` — shared counters (CA-compliant)
- `ai_db`: `count_users_*`, `enrollment_status_breakdown`, `sample_enrolled_users`

## Olib tashlangan

- `AuthUserModel`, `auth_users` table
- `presentation/api/v1/reports.py` (fake async jobs)
- `pipeline/face_byte_tracker.py` (~7.8 KB)
- `infrastructure/security/` directory
- `Yii2Faculty/Department/Group` + stub list methods

## Saqlangan

- `use_cases/` stub — Clean Architecture layer (CONSTITUTION)
- `manual_override.py`, `internal.py`, `audit.py` — functional routes
- `infrastructure/ai_db.py` FAISS + write paths
- Workers on raw sqlite3 (ADR deferred)

## Keyingi

- Phase 4: [`PHASE4_DEAD_CODE_TASKS.md`](PHASE4_DEAD_CODE_TASKS.md) ✅
