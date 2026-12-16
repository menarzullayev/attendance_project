# ADR-009: JWT + RBAC Mustaqil Auth (sammu.uz SSO emas)

**Status:** ACCEPTED
**Sana:** 2026-05-20

## Context

Auth strategiyasi 4 variant:
1. JWT + RBAC + sammu.uz SSO (Unified login)
2. JWT + RBAC standalone (mustaqil)
3. Session-based + Cookies
4. Keycloak

## Decision

**JWT + RBAC standalone** tanlandi.

### Stack
- `python-jose[cryptography]` — JWT (RS256)
- `passlib[bcrypt]` — password hashing
- `casbin` — RBAC engine
- Refresh token — Redis (rotation har 7 kun)

### Roles
```
super_admin > admin > dean > dept_head > teacher > student > viewer
```

Har rol o'z permission'lari bilan (Casbin policy).

### Token strategiyasi
- Access token: 15 daqiqa
- Refresh token: 7 kun (Redis'da hash bilan)
- Refresh on rotate (eski tokenni revoke)

## Consequences

### Positive
- ✅ Mustaqil (sammu.uz API down bo'lsa ham auth ishlaydi)
- ✅ Tez ishga tushadi (Yii2 SSO endpoint kutmaymiz)
- ✅ Full control (token rotation, revocation)
- ✅ Mobile/external API uchun ham mos (stateless)

### Negative
- ⚠ Ikki marta login (sammu.uz + bizning sistem) — UNIFIED SOURCE standartga qarama-qarshi
- ⚠ Bootstrap admin user yaratish kerak (initial setup)
- ⚠ Password reset flow alohida quriladi

### Mitigations
- Bootstrap admin script (`scripts/create_admin.py`)
- Kelajakda Phase B'da SSO qo'shish mumkin (interface tayyor)
- Password reset — email orqali (Phase B)

## Implementation Notes

```python
# domain/value_objects/role.py
class Role(StrEnum):
    SUPER_ADMIN = "super_admin"
    ADMIN = "admin"
    DEAN = "dean"
    DEPT_HEAD = "dept_head"
    TEACHER = "teacher"
    STUDENT = "student"
    VIEWER = "viewer"


# Casbin policy
"""
p, super_admin, *, *
p, admin, /api/v1/*, GET|POST|PUT|DELETE
p, dean, /api/v1/attendance/*, GET
p, dean, /api/v1/users, GET (filtered: same faculty)
p, teacher, /api/v1/users/me, GET
p, student, /api/v1/users/me, GET
p, student, /api/v1/users/me/attendance, GET
"""
```

## Future SSO Migration Path

Yagona auth kerak bo'lsa:
1. Yangi `IAuthProvider` interface
2. Implementations: `LocalAuth`, `Yii2SSOAuth`
3. Config: `AUTH_PROVIDER=local|yii2_sso`
4. Kod o'zgarmaydi — faqat config

## References
- CONSTITUTION §6
- STACK.md §1.7
