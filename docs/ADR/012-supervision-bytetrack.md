# ADR-012: `supervision` paketi (ByteTrack multi-object tracker)

**Status:** ACCEPTED
**Sana:** 2026-05-21
**Mas'ul:** CTO

---

## Context

Hozirgi `pipeline/tracker.py` (`SimpleTracker`) — greedy IoU asosida ishlovchi sodda implementatsiya. Bu Phase 1 da MVP sifatida kiritilgan va kodda ham aniq belgilab qo'yilgan ("For production, swap with BYTETrack" — SAS-T-0230).

Production talabalari:

1. **Multi-frame voting**: bir kishi 25 fps oqimda ~50-125 kadrda ko'rinadi. Har kadrda alohida ANN search bekorchilik — kerakli ish: track tugaganda **bitta** identity qarori chiqarish. Bunga avval **barqaror track ID** kerak.

2. **Occlusion handling**: Attendance — ofis sharoiti. Inson kameradan o'tib qisman yopilishi normal. SimpleTracker IoU < 0.4 bo'lsa darhol yangi track yaratadi → kishining ID si o'zgaradi → 1 ta kishi 5 ta event yozadi.

3. **Low-confidence detections**: YOLO score 0.3-0.5 oralig'idagi detections odatda real yuzlar (yon profil, masofa). SimpleTracker bularni "yangi track" deb tashlaydi. ByteTrack ularni **eski track'larga associate** qiladi (yangi track yaratmaydi).

4. **MOT17 benchmark farqi**: IoU tracker MOTA ~60%, ByteTrack ~80%. IDF1 (identity preservation) farqi yanada katta — 55% vs 77%.

## Decision

**`supervision==0.27.0`** (Roboflow) paketi worker-ai dependency'siga qo'shiladi. Asosiy ishlatilish: **`supervision.ByteTrack`**.

> **Diqqat — versiya tanlash:** Roboflow `supervision==0.28.0` da `ByteTrack`ni
> **deprecate** qildi (alohida `trackers` paketiga ko'chirildi). Ammo yangi
> `trackers==2.4.0` paketi `numpy>=2.0.2` talab qiladi, bizning butun stack
> (insightface, onnxruntime, opencv) esa `numpy==1.26.4` da pin'langan.
> NumPy 2.x ga ko'tarish — har bir AI deps'ni qayta sinash demakdir → katta
> regression riski. Shu sababli **0.27.0 (oxirgi non-deprecated ByteTrack)** ni
> qabul qilamiz. Migration: 2027 da NumPy 2.x bazada barqarorlashganda,
> `trackers` paketiga o'tamiz (ADR amendment bilan).

### Paket xususiyatlari

- License: **MIT** (commercial OK)
- Active development (2024-2026, ko'p commit)
- Production-grade — ByteTrack reference implementation
- Bog'liqliklari: 3 tagina yangi (defusedxml, pydeprecate, supervision). Asosiy CV deps (numpy, opencv, scipy, matplotlib) bizda allaqachon bor
- Yangi paketdan **faqat ByteTrack** ishlatiladi (Annotator, Detections converter — ehtimol foydaliroq deb topilsa keyin)

### Integratsiya

Yangi `pipeline/face_byte_tracker.py` quyidagilarni qiladi:

```
FaceByteTracker
    ↓
supervision.ByteTrack (vendor implementation)
    +
ArcFace embedding-based re-identification (qaytalanma kirish uchun)
```

Asosiy farq SimpleTracker'dan:
- **Past confidence detections** ham track'larga ulanadi
- **Lost tracks 30 frame** (1.2s @ 25fps) ushlab turiladi → kishi qaytib kelsa eski ID tiklanadi
- **IoU + embedding cosine** birgalikda matching — bu bizning use-case uchun BoT-SORT'ga teng aniqlik

### Versiya muzlatilishi

```toml
# apps/worker-ai/pyproject.toml
"supervision==0.27.0"  # ByteTrack stable, NOT 0.28+ (deprecated)
```

Bump (0.27 → har qanday) holatida: ADR amendment + integration test PR'da
tekshirilishi shart. 0.28+ ga avtomatik ko'chish — TAQIQLANGAN (ByteTrack
deprecated).

---

## Consequences

### Positive

- ✅ **MOT17 MOTA 60% → 80%** kutilmoqda (vendor benchmark'iga ko'ra)
- ✅ **IDF1 55% → 77%** — bir kishi bitta ID saqlab turadi → bitta event
- ✅ **Multi-frame voting uchun zarur asos** (`Track.embeddings: list[]` to'plash → tugagach pgvector query)
- ✅ **Production-tested** — Roboflow community, Ultralytics ham ishlatadi
- ✅ **Minimal qo'shilish** — 3 ta yangi paket, ~5 MB

### Negative

- ⚠ **Dependency surface oshdi** (3 ta yangi)
- ⚠ **API stability** — supervision 0.x major version, breaking changes kelishi mumkin
- ⚠ **Bizning needs > ByteTrack** — face embedding-based re-ID supervision'da yo'q. Manual qo'shamiz (`FaceByteTracker` wrapper'da)

### Mitigations

- Versiya PIN (`==0.28.0`) — random upgrades blocked
- Faqat `supervision.ByteTrack` import qilamiz — boshqa modullari ishlatilmaydi → API surface kichik
- Wrapper'imiz (`FaceByteTracker`) supervision API'ni izolyatsiya qiladi → kelajakda boshqa tracker'ga ko'chish oson

---

## Alternatives Considered

### A. SimpleTracker'ni saqlash
- ❌ MOTA 60% — production'ga yetmaydi
- ❌ Occlusion holatida ID o'zgaradi → bitta kishi N event yozadi
- ❌ Phase 5 pilot'da ofis kuzatuvi muvaffaqiyatsiz bo'ladi

### B. ByteTrack'ni sof Python'da custom yozish (~200 LOC)
- ✅ Yangi dependency yo'q
- ❌ Bug surface yuqori (Kalman filter, Hungarian matching o'z qo'limizda)
- ❌ Test coverage ko'p ish — vendor'da allaqachon mavjud
- ❌ Yangi versiyalardagi fix'lar bizda yo'q

### C. DeepSORT (`deep-sort-realtime` paket)
- ❌ MOTA 65% — ByteTrack'dan past
- ❌ Tashqi appearance modeli yuklab oladi — bizda ArcFace allaqachon bor
- ❌ Maintained slabroq

### D. Ultralytics tracker (YOLO bilan keladi)
- ❌ `ultralytics` paketi katta (PyTorch deps) — bizda pure ONNX YOLO
- ❌ Faqat YOLO bilan birga ishlaydi — SCRFD/buffalo detector'larimiz bilan ishlatib bo'lmaydi

### E. BoT-SORT ([BoT-SORT GitHub])
- ✅ ByteTrack'dan +1-2% yaxshi
- ❌ Standalone paket yo'q — kodni nusxalash kerak
- ❌ Lisenziya muammosi (research code)

**Tanlangan: supervision + custom face-aware wrapper.** ByteTrack mantiqini standart kutubxonadan olib, ArcFace embedding'larini wrapper'da qo'shamiz.

---

## Quality Gates

1. **Unit tests** — `test_face_byte_tracker.py`: 8+ ta test (IoU matching, ID persistence across occlusion, lost-track re-acquire via embedding, max-age expiration)
2. **Integration test** — live RTSP demo: 1 kishi kameraga kiradi/chiqadi → 1 ta track ID barqaror
3. **Regression** — agar yangi `supervision` versiyasi MOTA'ni pasaytirsa CI alert

---

## Future Considerations

- **Multi-camera tracking** (Phase 6+): bitta kishini turli kameralarda kuzatish — ReID with face embedding cross-camera matching
- **Trajectory analytics**: kishilarning ofis ichidagi yo'llarini xaritalash
- **Re-ID database**: faqat enrolled emas, balki "tanish noma'lum" — kim qachon kelgan ekanini saqlash
- **Crowd handling**: 10+ kishi bir vaqtda kadrga kirsa — ByteTrack haligacha yaxshi tutadi, faqat threshold tuning kerak

---

## References

- [ByteTrack paper (2022)](https://arxiv.org/abs/2110.06864) — Zhang et al.
- [supervision GitHub](https://github.com/roboflow/supervision)
- [supervision.ByteTrack docs](https://supervision.roboflow.com/latest/trackers/)
- [ADR-005](005-insightface-arcface.md) — ArcFace (embedding'lar manbai)
- [ADR-011](011-dynamic-ai-model-selection.md) — Dynamic detection (tracker bilan integratsiya)
- [pipeline/tracker.py](../../apps/worker-ai/pipeline/tracker.py) — eski SimpleTracker (saqlanadi backward compat uchun)
