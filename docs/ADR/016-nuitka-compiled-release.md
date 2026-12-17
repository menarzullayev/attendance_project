# ADR-016: Serverga faqat kompilyatsiya qilingan kod (Nuitka modul rejimi)

**Status:** ACCEPTED
**Sana:** 2026-12-17
**Mas'ul:** CTO
**Qaror jurnali:** `E:\sammu\DECISIONS.md` 0008 (owner, birma-bir muhokama); taqqoslash: `RPT-7-nuitka-taqqoslash`

## Context

Davomat kodi universitet serverida (`faceid.sammu.uz`) `.py` holida turardi. Serverda 6 ta foydalanuvchi bor,
`ai` sudo huquqiga ega: root darajasidagi har kim AI pipeline, tracker, ovoz berish va chegaralar mantiqini
o'qiy oladi va nusxalay oladi. Owner qarori (0008.H1, H2): server adminlaridan himoya qilish, hozircha faqat
mantiqni o'qish va o'zgartirishni yopish; nusxani boshqa joyda ishlatishni to'xtatish (qurilmaga bog'lash)
keyinroq.

Ko'rilgan variantlar (RPT-7): manba + venv (himoya yo'q), PyInstaller (`.pyc` bir necha daqiqada tiklanadi),
Nuitka standalone (deploy yo'li butunlay o'zgaradi, GB hajm), Cython (har modul uchun sozlash), Nuitka modul rejimi.

## Decision

**Nuitka modul rejimi** (0008.H3), yangi build vositasi: `nuitka==4.4.3` (faqat CI build konteynerida,
production venv'ga kirmaydi).

- Bizning paketlar (`analysis`, `config`, `domain`, `infrastructure`, `pipeline`, `workers`) va
  `apps/backend` ning yuqori darajadagi modullari, dashboard `app` — har biri bitta `.so` ga aylanadi
  (`--python-flag=no_docstrings`, `.pyi` o'chiriladi). Tashqi kutubxonalar venv'da `uv.lock` bo'yicha qoladi.
- Ochiq qoladi: `alembic/` (faqat sxema), dashboard `static/` (brauzerga baribir boradi), deploy skriptlari.
  `tests/` va `scripts/` relizga kirmaydi.
- **Build joyi** (0008.H4): GitHub CI, `ubuntu:22.04` konteyneri (server glibc 2.35), uv'ning CPython
  3.12.13 (serverdagi aynan shu build, ABI bir xil). `deploy/release/build-compiled.sh`.
- **Smoke test** (`deploy/release/smoke-compiled.sh`): har modul import qilinadi va `__compiled__` tekshiriladi,
  server preflight'i (`import runner`, `verify_fixes.main()`), backend unit testlari va dashboard testlari
  kompilyatsiya qilingan modullarga qarshi ishlaydi.
- **Nashr:** tegda CI barcha tekshiruvlardan keyin `attendance-<tag>-compiled.tgz` (+ `.sha256`) ni tegning
  GitHub release'iga qo'yadi. `deploy.sh` va `deploy-dashboard.sh` faqat shu faylni (sha256 bilan) serverga
  yuboradi; release fayli bo'lmasa deploy rad etiladi. `drift-check.sh` shu faylga solishtiradi.
- **Ishga tushirish:** `python -m` kompilyatsiya qilingan modulni ishga tushira olmaydi (loader'da `get_code`
  yo'q), shuning uchun unit'lar va `activate.sh` `python -c "import X; X.main()"` ishlatadi. Bu ko'rinish
  manba relizlarida ham ishlaydi, shuning uchun eski relizga rollback buzilmaydi.
- `uv sync --no-install-project`: kompilyatsiya qilingan relizda hatchling quradigan manba yo'q; modullar
  `PYTHONPATH` orqali topiladi.

## Consequences

**Ijobiy:**
- Serverda bizning mantiq `.py` yoki `.pyc` ko'rinishida yo'q; docstring'lar ham binary'da yo'q.
- Deploy yo'li (preflight, DB checkpoint, health check, auto-rollback) o'zgarmadi.
- Har deploy qilingan binary CI'da qurilgan, testlangan va tegdan qayta qurilishi mumkin.

**Salbiy / xavflar:**
- Root admin `.so` relizni nusxalab boshqa joyda ishga tushira oladi (qurilmaga bog'lash keyingi bosqich).
- Mashina kodi qayta tahlil (reverse engineering) qilinishi mumkin, lekin `.py`/`.pyc` dan ancha qiyin.
- Tegdan deploy CI'ning kompilyatsiya ishi tugashini kutadi (~3–5 daqiqa qo'shiladi).
- Traceback'larda manba qatorlari ko'rinmaydi (fayl va qator raqami qoladi): diagnostika repo bilan solishtirib qilinadi.
- GitHub repo ommaviy turgan davrda xuddi shu kod GitHub'da o'qiladi (0008.H1, owner keyinroq yopadi).

**Litsenziya:** owner tekshiradi (Nuitka: https://github.com/Nuitka/Nuitka).
