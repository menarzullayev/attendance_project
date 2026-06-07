# ADR-013: Drop `auth_users` Table

**Status:** Accepted  
**Date:** 2026-06-06  
**Context:** Phase 1 removed JWT/auth stack (SAS-T-0510). `auth_users` has no runtime readers/writers.

## Decision

Drop `auth_users` table and `AuthUserModel`. University deployment uses Yii2 identity only.

## Consequences

- `scripts/seed_dev.py` no longer seeds local admin
- Auth re-introduction requires new ADR + migration
