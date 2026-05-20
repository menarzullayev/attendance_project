# ADR-002: Camera-Only Production (No MVP fallback)

**Status:** ACCEPTED
**Sana:** 2026-05-20

## Context

Davomat tizimi qurishda 4 ta yondashuv bor:
1. MVP-first (QR yoki manual avval, kamera keyin)
2. Camera-first (poydevor camera AI bilan, MVP yo'q)
3. Hybrid Parallel
4. Camera-Only Production

Universitet kameralar olib kelgan, hardware tayyor.

## Decision

**Camera-Only Production** tanlandi. MVP fallback yo'q.

## Consequences

### Positive
- ✅ Double-refactoring xavfi yo'q
- ✅ Clean Architecture poydevoridan boshlanadi
- ✅ Vaqt tejaladi (MVP qayta yozish kerakmas)

### Negative
- ⚠ Kundan birinchi kunidanoq production-ready bo'lishi shart
- ⚠ Shadow mode majburiy (Phase 5'da)
- ⚠ Manual override UI kerak (false negative uchun)

## Mitigations
- Phase 5 = real environment'da 1 hafta shadow mode
- Manual override admin paneldan
- Rollback rejasi RUNBOOK.md'da

## References
- PRD §1.2
- ADR-008 (Edge ↔ Master)
