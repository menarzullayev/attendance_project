# ADR-014: Drop `audit_log` Table

**Status:** Accepted  
**Date:** 2026-06-06  
**Context:** `AuditMiddleware` removed in Phase 1. No writer populates `audit_log`; `GET /audit` always returns empty.

## Decision

Drop `audit_log` table, `AuditLogModel`, and `/api/v1/audit` route until enterprise audit is re-implemented.

## Consequences

- Audit trail deferred to Phase 3 enterprise (SAS-T-0408)
- Re-introduction requires ADR + middleware writer
