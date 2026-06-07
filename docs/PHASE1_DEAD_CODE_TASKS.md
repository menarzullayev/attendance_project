# Phase 1 — Dead Code Removal Tasks

**Completed:** 2026-06-06  
**Result:** 61 tests passed, backend prod LOC 8,276 → **7,129** (−1,147, −14%)

| ID | Task | Status |
|----|------|--------|
| SAS-T-0510 | Dead JWT/auth stack olib tashlash | ✅ DONE |
| SAS-T-0511 | Dead use_cases + adapters (AI/repo/storage) | ✅ DONE |
| SAS-T-0512 | PgVectorStore olib tashlash | ✅ DONE |
| SAS-T-0513 | Legacy pipeline tracker/detector | ✅ DONE |
| SAS-T-0514 | AuditMiddleware olib tashlash | ✅ DONE |
| SAS-T-0515 | Dead testlar tozalash (7 fayl) | ✅ DONE |
| SAS-T-0516 | Ishlatilmaydigan deps (−7 paket) | ✅ DONE |
| SAS-T-0517 | Orphan scripts → `scripts/archive/` | ✅ DONE |
| SAS-T-0518 | Settings dead fields tozalash | ✅ DONE |
| SAS-T-0519 | pytest verify | ✅ DONE (61 passed) |

## Olib tashlangan (asosiy)

- `use_cases/auth/`, `recognize_face.py`, `shadow_mode.py`
- `presentation/api/v1/auth.py`, `middleware/auth.py`, `middleware/audit.py`
- `infrastructure/security/*` (jwt, rbac, password, encryption, refresh)
- `infrastructure/vector_store/`
- `adapters/ai`, `adapters/repositories`, `adapters/storage`
- `pipeline/tracker.py`, `pipeline/detector.py`

## Saqlangan

- `adapters/yii2/` — `infrastructure/yii2` ishlatadi
- `pipeline/face_byte_tracker.py` — dev scripts
- `AuthUserModel` — DB schema (factory olib tashlandi)
- `pipeline/gst_grabber.py` — optional RTSP

## Keyingi

- Phase 2: [`PHASE2_DEAD_CODE_TASKS.md`](PHASE2_DEAD_CODE_TASKS.md) ✅
