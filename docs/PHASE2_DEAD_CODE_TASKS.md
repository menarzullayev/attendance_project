# Phase 2 — Consolidation & Dead Code Removal

**Completed:** 2026-06-06  
**Result:** 64 tests passed, backend prod LOC 7,129 → **7,025** (−104, −1.5%)

| ID | Task | Status |
|----|------|--------|
| SAS-T-0520 | Health raw sqlite3 → `ai_db` read helpers | ✅ DONE |
| SAS-T-0521 | `ai_db` runtime ALTER TABLE olib tashlash | ✅ DONE |
| SAS-T-0522 | Yii2 `visit_sync` moduli (form + push) | ✅ DONE |
| SAS-T-0523 | Script `sys.path` fix (`worker-ai` → `backend`) | ✅ DONE |
| SAS-T-0524 | Stale psycopg/worker-ai scriptlar → archive | ✅ DONE |
| SAS-T-0525 | `bootstrap_mansurbek` + `--verify-only` merge | ✅ DONE |
| SAS-T-0526 | Archive benchmark/verify scriptlar olib tashlash | ✅ DONE |
| SAS-T-0527 | Shadow API stub olib tashlash | ✅ DONE |
| SAS-T-0528 | `IMasterSyncClient`, `verify_setup`, stray file | ✅ DONE |
| SAS-T-0529 | pytest verify | ✅ DONE (64 passed) |

## Qo'shilgan

- `infrastructure/yii2/visit_sync.py` — bitta visit-api client
- `ai_db.count_*()` / `max_event_seen_at()` — health read helpers
- `tests/unit/test_visit_sync.py`

## Olib tashlangan / archive

- `presentation/api/v1/shadow.py` (producer yo'q, Phase 5 gacha)
- `adapters/yii2.IMasterSyncClient` (dead interface)
- `apps/backend/=6.20.0` (stray artifact)
- `scripts/archive/`: +7 stale script (sync_users, recognize_*, …)
- Archive benchmark/verify duplicates o'chirildi

## Saqlangan

- `workers/ai_worker.py` core pipeline
- `infrastructure/ai_db.py` FAISS + write paths
- `workers/enrollment_worker.py`
- `AuthUserModel` — schema (ADR kerak)
- `use_cases/` stub — Clean Arch layer

## Keyingi

- Phase 3: [`PHASE3_DEAD_CODE_TASKS.md`](PHASE3_DEAD_CODE_TASKS.md) ✅
