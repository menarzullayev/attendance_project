# SamMU API Qo'llanmasi

Ushbu qo'llanma `SiteController.php` fayliga qo'shilgan yangi API nuqtalari (`Batch Photo API` va `Visit API`) haqida ma'lumot beradi.

---

## 1. Umumiy Ma'lumotlar
*   **Asosiy URL:** `https://www.sammu.uz/uz/api`
*   **Autentifikatsiya:** Barcha so'rovlar uchun `token` parametri talab qilinadi.
*   **Token:** `***REMOVED***` (Standart)

> [!IMPORTANT]
> So'rov yuborganda har doim til prefiksini (`/uz/` yoki `/ru/`) ishlating. Aks holda, server so'rovni yo'naltiradi (redirect) va `POST` ma'lumotlari yo'qolishi mumkin.

---

## 2. O'qituvchilar rasmlarini ommaviy olish (Batch Photo API)

Ushbu API bazadagi barcha rasmi bor o'qituvchilar ro'yxatini va ularning rasm havolalarini qaytaradi.

*   **Metod:** `GET`
*   **URL:** `https://www.sammu.uz/uz/api?type=batch-profile-photos&token=***REMOVED***`

### Javob formati (JSON):
```json
{
  "ok": true,
  "result": [
    {
      "pinfl": "12345678901234",
      "full_name": "Eshmatov Toshmat",
      "photo_url": "https://www.sammu.uz/file/download?type=profile&folder=images&filename=6a01...jpg"
    },
    ...
  ]
}
```

---

## 3. Kamera tashriflarini qayd etish (Visit API)

Face Recognition kameralari tomonidan aniqlangan shaxslarning kirib-chiqish vaqtini bazaga yozish uchun ishlatiladi.

*   **Metod:** `POST`
*   **URL:** `https://www.sammu.uz/uz/api?type=visit-api&token=***REMOVED***`
*   **Content-Type:** `application/x-www-form-urlencoded`

### POST Parametrlari:
| Parametr | Turi | Tavsif |
| :--- | :--- | :--- |
| `user_id` | Integer | Xodimning bazadagi ID raqami (Required) |
| `camera_id` | Integer | Kameraning tartib raqami (Required) |
| `type` | Integer | 1 - Keldi (In), 2 - Ketdi (Out). Default: 1 |
| `threshold` | Float | Tanib olish aniqlik darajasi (masalan: 0.95) |
| `time` | BigInt | Unix Timestamp (Timestamp yuborilmasa server vaqti olinadi) |

### Muvaffaqiyatli javob:
```json
{
  "ok": true,
  "result": "Success"
}
```

---

## 4. Xodim rasmini yuklab olish (Photo Download API)

Xodim profil rasmini serverdan yuklab olish uchun ishlatiladi.  
`batch-profile-photos` javobidagi `photo_url` ga `&token=***REMOVED***` qo'shib yuboriladi.

*   **Metod:** `GET`
*   **URL:** `https://www.sammu.uz/uz/file/download`
*   **Content-Type:** `image/jpeg` (javobda)

### Parametrlar:

| Parametr   | Turi   | Tavsif                                         |
| :--------- | :----- | :--------------------------------------------- |
| `type`     | String | `profile` (profil rasmi)                       |
| `folder`   | String | `images`                                       |
| `filename` | String | `batch-profile-photos` dan kelgan fayl nomi    |
| `v`        | BigInt | Versiya (cache uchun, ixtiyoriy)               |
| `token`    | String | `***REMOVED***` (**Majburiy**)                |

### To'liq misol:

```
GET https://www.sammu.uz/uz/file/download?type=profile&folder=images&filename=abc123.jpg&token=***REMOVED***
```

### Muvaffaqiyatli javob:

*   **Status:** `HTTP 200`
*   **Content-Type:** `image/jpeg`
*   **Body:** Binary JPEG rasm ma'lumotlari

### Amaliy foydalanish (Python):

```python
import httpx

# 1. Xodimlar ro'yxatini olish
r = httpx.get("https://www.sammu.uz/uz/api?type=batch-profile-photos&token=***REMOVED***")
workers = r.json()["result"]

# 2. Har bir xodim rasmini yuklab olish
for worker in workers:
    photo_url = worker["photo_url"] + "&token=***REMOVED***"
    r2 = httpx.get(photo_url)
    if r2.status_code == 200 and r2.headers["content-type"] == "image/jpeg":
        # Rasm tayyor — embedding generatsiya qilish mumkin
        pass
```

> **Eslatma (2026-05-21):** `FileController.php` da token asosida ruxsat qoidasi qo'shildi.
> Bu o'zgarishdan oldin faqat ma'lum IP manzillardan rasm yuklab olish mumkin edi.

---

## 5. Postman orqali test qilish (Qadam-baqadam)

`Visit API`ni Postman'da to'g'ri sozlash uchun quyidagilarni bajaring:

### 1-qadam: Metod va URL
*   Metodni **`POST`** deb tanlang.
*   URL manziliga buni yozing: `https://www.sammu.uz/uz/api?type=visit-api&token=***REMOVED***`
*   *(E'tibor bering: `type` va `token` aynan URL'ning o'zida bo'lishi kerak).*

### 2-qadam: Body sozlamalari
*   **`Body`** tabiga o'ting.
*   **`x-www-form-urlencoded`** formatini tanlang (bu juda muhim!).
*   Quyidagi kalitlarni (Key) va qiymatlarni (Value) kiriting:
    *   `user_id`: `1`
    *   `camera_id`: `1`
    *   `type`: `1`
    *   `threshold`: `0.95`
    *   `time`: `1715712000`

### 3-qadam: So'rovni yuborish
*   **`Send`** tugmasini bosing.
*   Javobda `{"ok": true, "result": "Success"}` chiqishi kerak.

---

## 6. Ko'p uchraydigan xatolar (Troubleshooting)

1.  **`"api-type-not-found"` xatosi:**
    *   Sababi: URL'da `type=visit-api` yozilmagan yoki noto'g'ri yozilgan.
    *   Yechim: URL'ni qayta tekshiring.

2.  **`"User ID ni to'ldirish shart"` xatosi:**
    *   Sababi: Ma'lumotlar `Body` qismida emas, `Params` (Query String) qismida yuborilgan yoki Redirect tufayli POST ma'lumotlari yo'qolgan.
    *   Yechim: URL'da `/uz/` prefiksi borligini va ma'lumotlar `Body` -> `x-www-form-urlencoded` ichida ekanligini tekshiring.

3.  **`500 Internal Server Error`:**
    *   Sababi: Bazadagi `id` ustuni `AUTO_INCREMENT` emas.
    *   Yechim: PHPMyAdmin orqali `id` ustuniga `A_I` belgisini qo'ying.

---

© 2026 Samarkand State Medical University Development Team
