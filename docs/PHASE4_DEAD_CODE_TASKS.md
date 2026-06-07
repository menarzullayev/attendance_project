# Phase 4 — Metrics Wire & Dead Schema Cleanup

**Completed:** 2026-06-06  
**Result:** 65 tests passed, backend prod LOC 6,754 → **6,703** (−51, −0.8%)

| ID | Task | Status |
|----|------|--------|
| SAS-T-0540 | `audit_log` drop (ADR-014 + migration) | ✅ DONE |
| SAS-T-0541 | `infrastructure/redis/` noop stub olib tashlash | ✅ DONE |
| SAS-T-0542 | `PrometheusMiddleware` → `api_requests_total` | ✅ DONE |
| SAS-T-0543 | `recognition_latency` wire (`ai_worker`) | ✅ DONE |
| SAS-T-0544 | `active_cameras` wire (`health`) | ✅ DONE |
| SAS-T-0545 | Webhooks dead org event types trim | ✅ DONE |
| SAS-T-0546 | `internal.py` dead settings getattr tozalash | ✅ DONE |
| SAS-T-0547 | `test_prometheus_middleware.py` | ✅ DONE |
| SAS-T-0548 | pytest verify | ✅ DONE (65 passed) |
| SAS-T-0549 | STATE + docs update | ✅ DONE |

## Qo'shilgan

- `docs/ADR/014-drop-audit-log.md`
- `alembic/versions/20260606_0005_drop_audit_log.py`
- `presentation/middleware/prometheus.py`

## Olib tashlangan

- `AuditLogModel`, `audit_log` table, `presentation/api/v1/audit.py`
- `infrastructure/redis/` noop stub (shadow Redis dependency)

## Binary build hardening (2026-06-06)

PyInstaller audit fixes (user red-flag review):

| Issue | Fix |
|-------|-----|
| `infrastructure.storage` → `IStorageBackend` ImportError | Deleted dead `infrastructure/storage/` (Phase 1 leftover) |
| `collect_all` bloat (numpy.tests, alembic.testing, ORT transformers) | Slim `attendance.spec`: submodule filter + excludes |
| `matplotlib` in bundle | Removed (not used in production code) |
| Dead auth deps in spec (`jose`, `bcrypt`, `cryptography`) | Removed from spec |
| `numpy` 2.x upgrade during build | Pin `numpy==1.26.4` after GPU wheel install |
| Post-build verify | `scripts/verify_binary_contents.sh` |

## Deferred (Phase 5 / ADR)

- Shadow mode producer (SAS-T-0604)
- Workers → SQLAlchemy sync
- Enterprise audit writer (SAS-T-0408)

## 4-Phase jami

| Phase | LOC delta | Tests |
|-------|-----------|-------|
| Phase 1 | 8,276 → 7,129 | 61 |
| Phase 2 | 7,129 → 7,025 | 64 |
| Phase 3 | 7,025 → 6,754 | 64 |
| Phase 4 | 6,754 → **6,703** | **65** |
| **Jami** | **−1,573 (−19%)** | |
