# sammu.uz API — Profile Photo Endpoint uchun Token Auth so'rovi

**Kimga:** sammu.uz Development Team
**Kimdan:** Sammu Attendance System (Attendance) — Face Recognition Edge Service
**Sana:** 2026-05-21
**Mavzu:** `/uz/file/download` — token-based autentifikatsiya qo'shish iltimosi

---

## 1. Muammo qisqacha

Bizning Face Recognition edge xizmatimiz **`batch-profile-photos`** API endpoint'i orqali xodimlar ro'yxatini muvaffaqiyatli oladi (2365 ta xodim, HTTP 200, ~500ms response). Ammo qaytarilgan `photo_url` larni **avtomatik (server-to-server) yuklab olishning iloji yo'q** — barchasi `/uz/login` ga yo'naltirilmoqda.

Buning natijasida edge servisi **embedding (yuz vektorlari)** generatsiya qila olmayapdi va Visit API'ga real recognition event yuborolmayapdi.

---

## 2. Reproduksiya qadamlari

### Qadam 1 — API token bilan workerlarni olish (✓ ishlaydi)

```bash
curl -s "https://www.sammu.uz/uz/api?type=batch-profile-photos&token=***REMOVED***"
```

**Natija:** `HTTP 200`, `{"ok":true,"result":[...2365 ta worker...]}`

### Qadam 2 — qaytgan `photo_url` ni yuklab olish (✗ ishlamaydi)

```bash
# API javobidan birinchi photo_url:
curl -v "https://www.sammu.uz/uz/file/download?type=profile&folder=images&filename=...&v=..."
```

**Natija:** `HTTP 302` → `Location: https://www.sammu.uz/uz/login`

### Sinab ko'rilgan varianlar (hammasi MUVAFFAQIYATSIZ)

| Variant | Natija |
|---------|--------|
| `?...&token=***REMOVED***` URL'ga qo'shish | `302 → /uz/login` |
| `Authorization: Bearer ***REMOVED***` header | `302 → /uz/login` |
| `X-API-Token: ***REMOVED***` header | `302 → /uz/login` |
| API'dan olingan **`session-web` cookie** bilan | `302 → /uz/login` (guest session yetmaydi) |
| `Mozilla/5.0` User-Agent + Referer | `302 → /uz/login` |
| `/file/download` (sez `/uz/` prefix) | `302 → /uz/file/download` (qayta redirect) |
| `/ru/file/download` (boshqa til) | `302 → /ru/login` |
| `?type=profile-photo&pinfl=…` API | `200`, lekin yana `/uz/file/download` URL beradi (loop) |

---

## 3. Texnik tafsilot

API endpoint (`/uz/api`) **token query parameter**ni qabul qiladi.

`/uz/file/download` endpoint esa **Yii2 web session cookie** (login qilingan foydalanuvchi cookie'si) talab qiladi:

- API'dan kelgan `session-web` — bu **guest session**, login qilinmagan
- Yii2 controller likely `Yii::$app->user->isGuest` ni tekshiradi
- Guest bo'lsa → `/uz/login` redirect

`api_guide.md` faqat **API endpoint** uchun auth tafsilotini yoritadi. `/uz/file/download` uchun auth talab qilinishi **hujjatlashtirilmagan**.

---

## 4. Biznes konteksti

Sammu Attendance System (Attendance) — Samarqand Davlat Tibbiyot Universiteti uchun face recognition kameralar tizimi. Talablar:

- 2365 xodimning yuzini **embedding** (512-D vector) sifatida lokal DB'da saqlash kerak
- Har vektor sammu.uz dagi profile photo'dan hisoblanadi (ArcFace ResNet-50, ONNX)
- Faqat shu embedding'lar bo'lsagina kamera **kim'ni** ko'rganini aniqlay oladi
- Embedding'siz har kim **"unknown"** deb yoziladi (Visit API'ga event yuborilmaydi)

---

## 5. So'rov: 3 ta variant — birortasi yetadi

### Variant A (eng tavsiya etilgan) — Token auth qo'shish

`/uz/file/download` controller'iga API token tekshiruvini qo'shish:

```php
// SiteController.php (taxminan)
public function actionFileDownload() {
    $token = Yii::$app->request->get('token');
    if ($token === Yii::$app->params['apiToken']) {
        // Bypass session check — return file directly
    } else if (Yii::$app->user->isGuest) {
        return $this->redirect('/login');
    }
    // ... existing file serving logic
}
```

**Foyda:** Hech qanday API o'zgarmaydi, photo_url lar avvalgicha qaytadi, lekin token bilan yuklash mumkin bo'ladi.

### Variant B — Yangi API type qo'shish: `type=download-photo&token=…&pinfl=…`

```bash
# Yangi endpoint:
curl "https://www.sammu.uz/uz/api?type=download-photo&token=***REMOVED***&pinfl=12345678901234"
# Natija: binary JPEG (Content-Type: image/jpeg)
```

API endpoint'i allaqachon token auth bilan ishlaydi — shunchaki yangi `type=download-photo` qo'shish kerak.

### Variant C — Service account (logged-in user)

Attendance edge xizmati uchun **service account** yarating. Biz login API orqali session cookie olamiz, keyin file/download'larga shu cookie bilan boramiz.

Lekin bu Variant A/B dan murakkabroq:
- Login flow implement qilish kerak
- Session expire'da qayta login
- Service account credentials'ni xavfsiz saqlash

---

## 6. Bizning tomondan tayyor narsalar

Bizning edge xizmatimiz quyidagilarni allaqachon to'g'ri qo'llaydi:

- ✅ `batch-profile-photos` GET — ishlaydi, 2365 worker olindi
- ✅ `visit-api` POST format — `application/x-www-form-urlencoded`, 5 ta required field (`user_id`, `camera_id`, `type`, `threshold`, `time`)
- ✅ Lokal DB schema — `users.pinfl`, `users.sammu_user_id`, `user_embeddings` (per-photo 512-D vector)
- ✅ ArcFace embedding pipeline (RTX 2080 Ti, ~15ms per face)
- ✅ pgvector HNSW ANN search — ms darajasida
- ❌ **Faqat shu** — photo download (sizdan kelishi kerak)

`type=visit-api` POST'da auth muvaffaqiyatli ishlaydi (mock'da test qilindi), biz ham real Visit API'ga event yuborishga **bir qadam uzoq**.

---

## 7. Test qilish uchun kichik so'rov

Variant A yoki B implement qilinganda, quyidagi cURL muvaffaqiyat berishi kerak:

```bash
# Variant A:
curl -o photo.jpg "https://www.sammu.uz/uz/file/download?type=profile&folder=images&filename=...&token=***REMOVED***"
# Expected: Content-Type: image/jpeg, ~80KB JPEG

# Variant B:
curl -o photo.jpg "https://www.sammu.uz/uz/api?type=download-photo&token=***REMOVED***&pinfl=12345678901234"
# Expected: Content-Type: image/jpeg, ~80KB JPEG
```

Photo download ishlagandan keyin biz **darhol** 2365 xodimning embedding'larini generatsiya qilamiz va Visit API'ga event yuborishni boshlaymiz.

---

## 8. Aloqa

| Maydon | Qiymat |
|--------|--------|
| Loyiha | Sammu Attendance System (Attendance) |
| Repo | https://github.com/menarzullayev/attendance_project |
| Mas'ul | s.narzullayev@tassvision.ai |
| Texnik kontakt | Sammu.uz dev team javob berishi mumkin bo'lgan email/Telegram |

**Iltimos**, bizga qaysi variant qulay bo'lishi haqida xabar bering. Bizning tomondan Variant A yoki B uchun bir necha soatlik integratsiya ishi kerak xolos — keyin 2365 xodimning embedding'lari va real recognition oqimi tayyor bo'ladi.

Hamkorlik uchun rahmat!

---

*Ushbu hujjat avtomatik tarzda — sinab ko'rilgan barcha URL variantlari va texnik tafsilotlar bilan tayyorlangan. To'liq diagnostika va kod misollari uchun `docs/api_guide.md` va `apps/worker-sync/tasks/push_events.py` ni ko'ring.*
