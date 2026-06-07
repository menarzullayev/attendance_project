# REFACTOR SPRINT — Complexity Reduction
**Sprint:** Complexity Reduction v1.0
**Sana:** 2026-06-08
**Maqsad:** ai_db.py monoliti parchalash, schema tozalash, kichik duplikatlar yo'qotish

---

## EPIC: CX-001 — Core Complexity Reduction

---

### STORY CX-001-1 · ai_db.py Klass-based Refactor
**Priority:** 🔴 HIGH
**Effort:** ~1 kun
**Status:** ⬜ TODO

**Muammo:**
`infrastructure/ai_db.py` — 642 LOC, 30 funksiya, 0 klass.
5 ta mas'uliyat bitta modulda. 8 ta fayl import qiladi.
4 ta global o'zgaruvchi (`_faiss_index`, `_faiss_meta`, `_faiss_dirty`, `_faiss_last_rebuild`) — unit test imkonsiz.

**Maqsad:**
Bitta fayl ichida 2 ta klass ajratish:
- `FAISSStore` — 4 global → 1 instance, vector search logikasi
- `SyncQueue` — outbox + retry logikasi

**Tasks:**

#### TASK CX-001-1a · FAISSStore klassi
**Status:** ⬜ TODO
- [ ] `_faiss_index`, `_faiss_meta`, `_faiss_dirty`, `_faiss_last_rebuild` → `FAISSStore.__init__`
- [ ] `_rebuild_faiss_index()` → `FAISSStore._rebuild()`
- [ ] `search_face()` → `FAISSStore.search(embedding)`
- [ ] `upsert_user_embedding()` → `FAISSStore.upsert(user_id, embedding)`
- [ ] `_invalidate_faiss_index()` → `FAISSStore.invalidate()`
- [ ] `get_user_enrollment_state()` qoladi (DB query, FAISS emas)
- [ ] Module-level singleton: `_faiss_store: FAISSStore | None = None`
- [ ] Barcha caller'lar `search_face(emb)` API ni o'zgartirmaslik

#### TASK CX-001-1b · SyncQueue klassi
**Status:** ⬜ TODO
- [ ] `fetch_pending_outbox()` → `SyncQueue.fetch_pending(limit)`
- [ ] `mark_synced()` → `SyncQueue.mark_synced(ids)`
- [ ] `mark_failed()` → `SyncQueue.mark_failed(ids, reason)` (schema tozalash #3 bilan birgalikda)
- [ ] Module-level singleton: `_sync_queue: SyncQueue | None = None`
- [ ] Public API o'zgarmaydi (backward compat)

**Acceptance Criteria:**
- [ ] `pytest` 61 passed (hech qanday regresiya yo'q)
- [ ] `mypy` error yo'q
- [ ] `_faiss_*` global o'zgaruvchilar yo'q
- [ ] `ai_db.py` LOC ≤ 620 (ichki tashkillash, LOC qisqarish kafolat emas)

---

### STORY CX-001-2 · ai_worker.py SnapshotManager klassi
**Priority:** 🟡 MEDIUM
**Effort:** ~0.5 kun
**Status:** ⬜ TODO

**Muammo:**
`workers/ai_worker.py` — 414 LOC.
Snapshot save/retention/cap logikasi `_process_frame()` ichiga to'g'ridan-to'g'ri yozilgan.
`_last_retention_purge` global throttle state.

**Maqsad:**
`ai_worker.py` ichida `SnapshotManager` klassi ajratish.

**Tasks:**

#### TASK CX-001-2a · SnapshotManager klass
**Status:** ⬜ TODO
- [ ] `class SnapshotManager` — `ai_worker.py` ichida (alohida fayl emas)
- [ ] `_save_snapshot()` → `SnapshotManager.save(frame, user_id, camera_id) → Path | None`
- [ ] `_enforce_snapshot_retention()` → `SnapshotManager.enforce_retention()`
- [ ] `_enforce_snapshot_cap()` → `SnapshotManager.enforce_cap()`
- [ ] `_last_retention_purge` → `SnapshotManager._last_purge` (instance var)
- [ ] `assert sub.is_relative_to(storage_root)` → `raise ValueError(...)` (xavfsizlik)
- [ ] `ai_worker_loop()` ga `SnapshotManager` instance inject qilish

**Acceptance Criteria:**
- [ ] `pytest` 61 passed
- [ ] `_last_retention_purge` global o'zgaruvchi yo'q
- [ ] `_save_snapshot`, `_enforce_snapshot_*` global funksiyalar yo'q
- [ ] `ai_worker.py` LOC ≤ 380

---

### STORY CX-001-3 · Schema Dual-Path → Alembic Migration
**Priority:** 🟡 MEDIUM
**Effort:** ~4 soat
**Status:** ⬜ TODO

**Muammo:**
`ai_db.py` dagi `fetch_pending_outbox()` va `mark_failed()` har chaqiruvda
`PRAGMA table_info(sync_outbox)` ishlatib `next_retry_at` kolonnasini tekshiradi.
Ikki xil SQL query yo'li — eski va yangi schema.

**Tasks:**

#### TASK CX-001-3a · Alembic migration yozish
**Status:** ⬜ TODO
- [ ] `alembic/versions/20260608_0006_add_next_retry_at.py` migration fayli
- [ ] `upgrade()`: `ALTER TABLE sync_outbox ADD COLUMN next_retry_at REAL`
- [ ] `downgrade()`: `ALTER TABLE sync_outbox DROP COLUMN next_retry_at`
- [ ] Migration ishga tushirish va tekshirish

#### TASK CX-001-3b · dual-path SQL o'chirish
**Status:** ⬜ TODO
- [ ] `fetch_pending_outbox()` dagi `PRAGMA table_info(...)` bloklari o'chirish
- [ ] Faqat `next_retry_at` bo'lgan SQL yo'li qoladi
- [ ] `mark_failed()` dagi schema detection bloklari o'chirish
- [ ] ~25 LOC o'chadi

**Acceptance Criteria:**
- [ ] `alembic upgrade head` xatosiz ishlaydi
- [ ] `pytest` 61 passed
- [ ] `PRAGMA table_info` hech qayerda qolmagan (`grep` bilan tekshirish)
- [ ] `fetch_pending_outbox` LOC ≤ 20 (hozir 40)

---

### STORY CX-001-4 · enrollment_worker upsert_user Duplikati
**Priority:** 🟢 LOW
**Effort:** ~30 daqiqa
**Status:** ⬜ TODO

**Muammo:**
`workers/enrollment_worker.py` da `upsert_user()` ikki joyda bir xil parametrlar bilan chaqiriladi:
- Batch enrollment: lines 184-195
- Single enrollment: lines 111-122

**Tasks:**

#### TASK CX-001-4a · _upsert_from_yii2_payload mapper
**Status:** ⬜ TODO
- [ ] `_upsert_from_yii2_payload(conn, payload: dict) → None` funksiya
- [ ] Batch enrollment (184-195) → `_upsert_from_yii2_payload()` chaqiruvi
- [ ] Single enrollment (111-122) → `_upsert_from_yii2_payload()` chaqiruvi
- [ ] ~12 LOC duplikat o'chadi

**Acceptance Criteria:**
- [ ] `pytest` 61 passed
- [ ] `upsert_user(conn, user_id=..., full_name=..., group_id=..., role=..., photo_url=..., enrollment_status=...)` faqat `_upsert_from_yii2_payload` ichida

---

### STORY CX-001-5 · detector_registry.py Dict-based Factory
**Priority:** 🟢 LOW
**Effort:** ~20 daqiqa
**Status:** ⬜ TODO

**Muammo:**
`pipeline/detector_registry.py` dagi `create_detector()` if/elif chain:
```python
if model_name == "yolov11":
    return YoloFaceDetectorAdapter(...)
elif model_name == "scrfd_34g":
    return ScrfdDetectorAdapter(...)
```

**Tasks:**

#### TASK CX-001-5a · _DETECTOR_MAP dict
**Status:** ⬜ TODO
- [ ] `_DETECTOR_MAP: dict[str, type] = {"yolov11n-face": Yolo..., ...}` qo'shish
- [ ] if/elif chain → `cls = _DETECTOR_MAP.get(name)` + `raise ValueError` agar topilmasa
- [ ] Barcha model name'lar map'da to'g'ri ekanligi tekshirish

**Acceptance Criteria:**
- [ ] `pytest` 61 passed
- [ ] `if model_name ==` va `elif model_name ==` yo'q detector factory'da
- [ ] Yangi detector qo'shish = faqat dict'ga bir qator

---

## SPRINT SUMMARY

| Task ID | Nom | Priority | Effort | Status |
|---------|-----|----------|--------|--------|
| CX-001-1a | FAISSStore klassi | 🔴 HIGH | 4h | ✅ DONE |
| CX-001-1b | SyncQueue klassi | 🔴 HIGH | 4h | ✅ DONE |
| CX-001-2a | SnapshotManager klassi | 🟡 MEDIUM | 4h | ✅ DONE |
| CX-001-3a | Alembic migration | 🟡 MEDIUM | 2h | ✅ DONE |
| CX-001-3b | Dual-path SQL o'chirish | 🟡 MEDIUM | 2h | ✅ DONE |
| CX-001-4a | upsert_user mapper | 🟢 LOW | 0.5h | ✅ DONE |
| CX-001-5a | Detector dict factory | 🟢 LOW | 0.3h | ✅ DONE |

**Jami:** ~17h (2.5 ish kuni)

---

## DEFINITION OF DONE

Har task uchun:
- [ ] Kod yozildi
- [ ] `pytest` 61+ passed (regresiya yo'q)
- [ ] `mypy` error yo'q
- [ ] Acceptance Criteria bajarildi
- [ ] Git commit: `refactor(scope): description (CX-001-Xa)`
