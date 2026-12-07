# Dashboard'ga masofadan kirish

Dashboard `127.0.0.1:8080` da ishlaydi va tashqariga ochilmagan. Ikki yo'l bor.

## 1. SSH tunnel — hozir ishlaydi, hech narsa kerak emas

```bash
ssh -p 22514 -L 8080:127.0.0.1:8080 attendance@faceid.sammu.uz
# brauzerda: http://localhost:8080
```

Biometrik ma'lumot serverdan chiqmaydi. Kundalik ish uchun shu yetarli.

## 2. Cloudflare Tunnel — istalgan joydan kirish

`cloudflared` **chiquvchi** ulanish ochadi, shuning uchun firewall/NAT o'zgartirish va sudo kerak emas.

### ⚠️ Avval o'qing

Bu sahifa 2395 xodimning **yuz rasmlari va ismlarini** ko'rsatadi. Shuning uchun:

- **`cloudflared tunnel --url` (tez tunnel) ishlatilmaydi.** U `*.trycloudflare.com` da tasodifiy manzil beradi va **hech qanday autentifikatsiya yo'q** — havolani bilgan har kim hamma narsani ko'radi.
- Faqat **named tunnel + Cloudflare Access** ishlatiladi. Access oldida email OTP yoki Google SSO turadi.

Servis ataylab **o'chirilgan holda** o'rnatiladi — Access siyosati qo'yilmaguncha ishga tushmaydi.

### Qadamlar

1. **O'rnatish** (binary + systemd unit, ishga tushirmaydi):

   ```bash
   bash ~/dashboard/setup_cloudflared.sh
   ```

2. **Cloudflare tomonida** (bir marta):
   - Cloudflare akkaunti va unga ulangan domen kerak. `sammu.uz` hozir Cloudflare'da emas (DNS to'g'ridan-to'g'ri `213.230.124.63`), shuning uchun domen qo'shiladi yoki boshqa domen ishlatiladi.
   - Zero Trust → Networks → Tunnels → **Create a tunnel** → nom bering.
   - Public hostname qo'shing: masalan `faceid-review.example.uz` → Service: `HTTP` → `127.0.0.1:8080`.
   - **Zero Trust → Access → Applications → Add an application** → Self-hosted → o'sha hostname → policy: `Emails` → faqat ruxsat etilgan manzillar.
     Bu qadamni **o'tkazib yubormang** — Accesssiz sahifa ochiq internetda qoladi.

3. **Tokenni qo'yish:**

   ```bash
   nano ~/dashboard/cloudflared.env      # TUNNEL_TOKEN=...
   chmod 600 ~/dashboard/cloudflared.env
   ```

4. **Ishga tushirish:**

   ```bash
   systemctl --user enable --now cloudflared-dashboard
   systemctl --user status cloudflared-dashboard --no-pager
   ```

5. **Tekshirish:** brauzerda hostname'ni oching — avval Cloudflare Access login sahifasi chiqishi **shart**. Agar to'g'ridan-to'g'ri dashboard ochilsa, policy qo'yilmagan:

   ```bash
   systemctl --user disable --now cloudflared-dashboard
   ```

### O'chirish

```bash
systemctl --user disable --now cloudflared-dashboard
```

Dashboard'ning o'zi ishlashda davom etadi va SSH tunnel orqali ochiladi.
