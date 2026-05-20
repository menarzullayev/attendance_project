# YII2 API CONTRACT — sammu.uz Integration

**STATUS:** 🟡 DRAFT — Yii2 team uchun "buyurtma" (biz yozdik, ular implement qiladi)
**Sana:** 2026-05-20
**Versiya:** 1.0

> **Konsept:** Biz ideal API'ni avval dizayn qildik. Yii2 team buni implement qiladi. Agar farq bo'lsa — **adapter layer'da config orqali maplanadi**, kod o'zgarmaydi.

---

## 1. Authentication

Edge node sammu.uz API'ga **dedicated JWT** orqali kiradi:
- Token GitHub Actions secrets'da
- Rotation: oyiga bir marta (manual hozircha)
- Header: `Authorization: Bearer <jwt>`

---

## 2. Base URL

```
Production:  https://sammu.uz/api/v1
Staging:     https://staging.sammu.uz/api/v1
Mock (dev):  http://localhost:9999/api/v1
```

Konfiguratsiya: `.env` → `YII2_API_BASE_URL`

---

## 3. Endpoints — Master API (Yii2 implements)

### 3.1 `GET /api/v1/users`

Talaba/o'qituvchilar ro'yxati (paginated, filterable).

**Request:**
```http
GET /api/v1/users?role=student&updated_after=2026-05-20T00:00:00Z&limit=100&offset=0
Authorization: Bearer <jwt>
```

**Query params:**
| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `role` | string | optional | `student` \| `teacher` \| `admin` |
| `faculty_id` | int | optional | Filter by faculty |
| `department_id` | int | optional | Filter by department |
| `group_id` | int | optional | Filter by group |
| `updated_after` | ISO timestamp | optional | Incremental sync |
| `limit` | int (default 100, max 500) | optional | |
| `offset` | int (default 0) | optional | |

**Response 200:**
```json
{
  "items": [
    {
      "id": 12345,
      "external_id": "12345",
      "full_name": "Aliyev Akmal Bahodirovich",
      "first_name": "Akmal",
      "last_name": "Aliyev",
      "middle_name": "Bahodirovich",
      "role": "student",
      "faculty_id": 3,
      "department_id": 12,
      "group_id": 105,
      "photo_url": "https://sammu.uz/media/students/12345.jpg",
      "email": "akmal.aliyev@sammu.uz",
      "phone": "+998901234567",
      "created_at": "2024-09-01T08:00:00Z",
      "updated_at": "2026-05-15T10:30:00Z",
      "is_active": true
    }
  ],
  "pagination": {
    "total": 3204,
    "limit": 100,
    "offset": 0,
    "has_next": true
  }
}
```

### 3.2 `GET /api/v1/users/{id}`

Bitta user to'liq ma'lumotlar bilan.

**Response 200:** (same object as in `items[]` above)

**Response 404:** `{"error": "user_not_found"}`

### 3.3 `GET /api/v1/faculties`

```json
{
  "items": [
    {
      "id": 3,
      "name_uz": "Informatika texnologiyalari",
      "name_ru": "Информационные технологии",
      "name_en": "IT",
      "code": "IT",
      "created_at": "...",
      "updated_at": "..."
    }
  ]
}
```

### 3.4 `GET /api/v1/departments`

```json
{
  "items": [
    {
      "id": 12,
      "faculty_id": 3,
      "name_uz": "Dasturiy injiniring",
      "name_ru": "Программная инженерия",
      "name_en": "Software Engineering",
      "code": "PI",
      "created_at": "...",
      "updated_at": "..."
    }
  ]
}
```

### 3.5 `GET /api/v1/groups`

```json
{
  "items": [
    {
      "id": 105,
      "department_id": 12,
      "year": 3,
      "name": "PI-3-21",
      "academic_year": "2024-2025",
      "students_count": 28,
      "created_at": "...",
      "updated_at": "..."
    }
  ]
}
```

### 3.6 `POST /api/v1/attendance/events/batch`

**Edge → Master**: davomat event'larni yuborish.

**Request:**
```http
POST /api/v1/attendance/events/batch
Authorization: Bearer <edge-jwt>
Content-Type: application/json
Idempotency-Key: 550e8400-e29b-41d4-a716-446655440000
X-Edge-Node-Id: pc-main-gate-001

{
  "events": [
    {
      "event_id": "abc-def-ghi",
      "user_id": 12345,
      "seen_at": "2026-05-20T09:15:23.456Z",
      "camera_id": 1,
      "camera_location": "Asosiy darvoza",
      "confidence": 0.87,
      "snapshot_url": "https://edge.sammu.uz/snapshots/2026-05-20/abc.jpg",
      "edge_node_id": "pc-main-gate-001"
    }
  ]
}
```

**Response 200:**
```json
{
  "accepted": 100,
  "duplicate": 0,
  "rejected": 0,
  "errors": []
}
```

**Response 409 (Idempotency-Key reused with different body):**
```json
{"error": "idempotency_conflict"}
```

---

## 4. Webhook — Master → Edge (Yii2 publishes)

### 4.1 User CRUD events

Yii2 admin'da user CRUD qilinganda:

```http
POST <edge>/api/v1/webhooks/yii2/user
Content-Type: application/json
X-Yii2-Signature: <HMAC-SHA256>
X-Yii2-Event-Id: <uuid>

{
  "event": "user.created",
  "timestamp": "2026-05-20T14:00:00Z",
  "data": {
    "id": 12345,
    "full_name": "...",
    "role": "student",
    ...
  }
}
```

**Event types:**
- `user.created`
- `user.updated`
- `user.deleted`
- `user.photo_changed`
- `faculty.created/updated/deleted`
- `department.created/updated/deleted`
- `group.created/updated/deleted`

**HMAC signature:**
```python
signature = hmac.new(
    secret_key.encode(),
    request_body,
    hashlib.sha256
).hexdigest()
```

---

## 5. Adapter Pattern — Bizning kod tarafi

Yii2 schema o'zgarsa, faqat **mapper config** o'zgaradi:

```yaml
# config/yii2_mapper.yaml
user:
  external_id: "id"           # Yii2 field → bizning field
  full_name: "fio"            # masalan Yii2 "fio" deydi
  role: "type"                # "type" → "role"
  photo_url: "avatar_url"
  group_id: "guruh_id"

faculty:
  name_uz: "name"
  name_ru: "name_ru"

# Custom transformation
transformations:
  role:
    "1": "student"
    "2": "teacher"
    "3": "admin"
```

```python
# infrastructure/yii2/mapper.py
class Yii2UserMapper:
    def __init__(self, config: dict):
        self.mapping = config['user']
        self.transforms = config.get('transformations', {})

    def to_domain(self, yii2_data: dict) -> User:
        return User(
            id=yii2_data[self.mapping['external_id']],
            full_name=yii2_data[self.mapping['full_name']],
            role=self._transform('role', yii2_data[self.mapping['role']]),
            ...
        )
```

**Natija:** Yii2 team xohlagan format'da javob bersa, biz `yii2_mapper.yaml` ni edit qilamiz, kod o'zgarmaydi.

---

## 6. Error Codes

| HTTP | Code | Description |
|------|------|-------------|
| 200 | `ok` | Success |
| 401 | `unauthorized` | JWT invalid/expired |
| 403 | `forbidden` | No permission |
| 404 | `not_found` | Resource not found |
| 409 | `idempotency_conflict` | Same Idempotency-Key, different body |
| 422 | `validation_error` | Invalid payload |
| 429 | `rate_limited` | Too many requests |
| 5xx | `server_error` | Retry with exp backoff |

---

## 7. Rate Limits (Yii2 side)

| Endpoint | Limit |
|----------|-------|
| `GET /users` (paginated) | 100 req/min |
| `GET /users/{id}` | 1000 req/min |
| `POST /attendance/events/batch` | 60 req/min (batch of 100) |

---

## 8. Mock Server (Development)

For Phase 0-4 development without real Yii2:

```python
# tools/mock_yii2_server.py
# Run: uv run tools/mock_yii2_server.py
# Listens on http://localhost:9999

# Returns:
# - 100 fake students (factory_boy)
# - 10 fake teachers
# - 5 faculties, 20 departments, 50 groups
# - Sample photo URLs (test fixtures)
```

Mock server avtomatik webhook'lar yuboradi (har 30s — random user.updated).

---

## 9. Yii2 Team Checklist

Sammu.uz Yii2 team uchun **bajarish kerak**:

- [ ] `GET /api/v1/users` (paginated)
- [ ] `GET /api/v1/users/{id}`
- [ ] `GET /api/v1/faculties`
- [ ] `GET /api/v1/departments`
- [ ] `GET /api/v1/groups`
- [ ] `POST /api/v1/attendance/events/batch` (idempotent)
- [ ] Webhook publisher (HMAC signed)
- [ ] JWT issuer for edge nodes
- [ ] Rate limiting middleware
- [ ] OpenAPI spec generation

**Deadline:** Phase 5 boshlanguncha (~9 hafta)

---

## 10. Versioning Strategy

- API URL versioning (`/api/v1/`)
- Breaking change → `/api/v2/`
- Deprecation period: 3 oy minimum
- Sunset header: `Sunset: Sat, 1 Jan 2027 00:00:00 GMT`

---

**End of API Contract.**
