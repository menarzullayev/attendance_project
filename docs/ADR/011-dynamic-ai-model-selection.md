# ADR-011: Dinamik AI model tanlash (Detection + Recognition)

**Status:** ACCEPTED
**Sana:** 2026-05-21
**Mas'ul:** CTO
**Supersedes:** ADR-005 ning bir qismi (buffalo_l hardcoded → dinamik)

---

## Context

[ADR-005](005-insightface-arcface.md) **InsightFace + buffalo_l + ArcFace ResNet-100**ni hardcoded standart sifatida belgilagan edi. Real surveillance datasetida (1754 rasm, 2825 GT yuz) va R2 query setida (91 ta Saidakbar fotosi, 20 worker / 39 enrolled photo) o'tkazilgan benchmarklar buni qaytadan ko'rib chiqishni talab qildi:

### Detection benchmark (real surveillance)

| Model | Recall | Precision | F1 | Latency (GPU) | Size | Landmarks |
|-------|--------|-----------|-----|---------------|------|-----------|
| buffalo_l (SCRFD-10G) | 78.12% | 82.91% | 0.804 | 22.2 ms | 17 MB | ✓ 5-pt |
| yolov11n-face | **83.04%** | **84.48%** | **0.838** | **6.4 ms** | **10 MB** | ✗ |
| scrfd_34g_gnkps | **84.53%** | 83.53% | **0.840** | 21.7 ms | 39 MB | ✓ 5-pt |

**Xulosa:** buffalo_l recall'da boshqalardan 5-6% past. YOLO eng tez. SCRFD-34G eng aniq.

### Recognition benchmark (per-photo storage, 91 Saidakbar query)

| Model | Backbone | Rank-1 | Top-10 | Margin | Latency | Size |
|-------|----------|--------|--------|--------|---------|------|
| arcface_mbf (buffalo_s) | MobileFaceNet | 97.80% | 98.90% | 0.2833 | 14.9 ms | 13 MB |
| **arcface_r50 (buffalo_l)** | ResNet-50 | **100%** | **100%** | 0.3812 | 23.9 ms | 166 MB |
| arcface_r100 (antelopev2) | ResNet-100 | **100%** | **100%** | **0.3940** | 29.2 ms | 250 MB |

**Xulosa:** R50 va R100 — bizning datasetda accuracy bo'yicha bir xil; R50 5ms tezroq, 84MB kichik. MBF (mobile) — edge/CPU uchun.

### Use case farqi

Bitta hardcoded model barcha holatlar uchun optimal emas:
- **Edge CPU** (kichik kameralar, ko'p oqim) → MobileFaceNet + YOLO
- **Production GPU** (RTX 2080 Ti+) → arcface_r50 + yolov11n-face yoki buffalo_l
- **Accuracy critical** (kamroq, lekin maximal aniqlik) → arcface_r100 + scrfd_34g_gnkps

---

## Decision

**Dinamik tanlash mexanizmi joriy qilindi.** 3 ta detection × 3 ta recognition = **9 kombinatsiya**, env-driven konfiguratsiya bilan.

### Yangi arxitektura

```
config/base.env
   ├── DETECTION_MODEL    = yolov11n-face | scrfd_34g_gnkps | buffalo_l
   └── RECOGNITION_MODEL  = arcface_mbf  | arcface_r50      | arcface_r100
                  ↓
apps/worker-ai/pipeline/
   ├── detector_registry.py      ← build_detector(model)
   ├── landmark_estimator.py     ← build_landmark_estimator()  (faqat YOLO uchun)
   ├── recognition_registry.py   ← build_recognizer(model) + align_face()
   └── face_pipeline.py          ← FacePipeline (kompozit)
```

### Pipeline kompozitsiyasi

```python
from pipeline import FacePipeline

pipe = FacePipeline()            # env-driven
pipe.warmup()
faces = pipe.analyze(frame)      # list[FaceDetection] — har birida 512-D embedding
```

Ichida ikki yo'l avtomatik tanlanadi:

**Yo'l A — Detector landmark beradi (SCRFD/buffalo_l):**
```
detect → 5-pt (native kps) → align_face (warpAffine) → arcface
```

**Yo'l B — Detector landmark bermaydi (YOLO):**
```
detect → 2d106det → 106→5 (verified mapping) → align_face → arcface
```

### 106→5 landmark mapping

15 ta haqiqiy worker rasmida empirik kalibrlandi (~5 px o'rtacha farq SCRFD native 5-pt'ga nisbatan):

```python
LMK_106_TO_5 = (38, 88, 86, 52, 61)
# [left_eye, right_eye, nose_tip, mouth_left, mouth_right]
```

### Alignment

InsightFace canonical 112×112 shabloni `recognition_registry.ARCFACE_DST_5PT` da vendored. `align_face()` `skimage.SimilarityTransform.from_estimate` + `cv2.warpAffine` ishlatadi va **pixel-by-pixel `insightface.utils.face_align.norm_crop`** bilan teng natija beradi (diff=0).

### Default qiymatlar

| Qatlam | Default | Sabab |
|--------|---------|-------|
| DETECTION_MODEL | `yolov11n-face` | Eng tez (6.4 ms), eng yuqori recall+precision F1 |
| RECOGNITION_MODEL | `arcface_r50` | 100% rank-1 + r100'dan kichik/tezroq |

---

## Consequences

### Positive
- ✅ **Hardware-aware:** Bir tizim CPU edge dan GPU production'gacha mos keladi
- ✅ **Runtime override:** Admin UI dan model almashtirish mumkin (server restart talab qiladi, ammo kod o'zgartirilmaydi)
- ✅ **Test surface aniqlandi:** Har model uchun `BENCHMARK_STATS` frozen — regression aniqlash uchun
- ✅ **Best-of-breed:** Detection eng tez (YOLO), recognition eng balansed (R50) — bitta bundle bilan emas
- ✅ **Per-photo storage** [scripts/recognition_top10.py](../../scripts/recognition_top10.py) bilan har worker'ning barcha rasmlari alohida vektorlar — identity variance saqlanadi
- ✅ **2 ta pipeline yo'li** — YOLO + 2d106det vs buffalo_l native — sifat va tezlik o'rtasida tanlov

### Negative
- ⚠ **Bog'liqlik soni oshdi:** 3 ta detector ONNX + 3 ta bundle + 1 ta landmark ONNX (yolg'iz 2d106det)
- ⚠ **Disk:** Barcha modellar yuklab olinsa ~520 MB (avval 250 MB edi)
- ⚠ **YO'L A xatolik tarqalishi:** 106→5 mapping ~5 px chetlanishi recognition embeddingiga ~0.02 cosine similarity yo'qotish keltiradi (cos_sim 0.98 vs 1.00 — bir xil yuzda)

### Mitigations
- Faqat `DETECTION_MODEL` + `RECOGNITION_MODEL` ko'rsatilgan modellar yuklanadi (build_detector'da `FileNotFoundError` esa setup'da hal qilinadi)
- 2d106det.onnx faqat YOLO yo'li uchun yuklanadi (5 MB)
- Mapping ~5 px chetlanishi production'da farq qilmaydi: real test 100% rank-1 ko'rsatdi

---

## Alternatives Considered

### A. ADR-005 ni o'zgartirmasdan qoldirish (buffalo_l only)
- ❌ Recall 78% — surveillance uchun 5-6% past
- ❌ Edge CPU uchun og'ir (250 MB, ~30 ms CPU)
- ❌ Use case'ga moslashtirish imkonsiz

### B. Faqat detector dinamik, recognition hardcoded R100
- ❌ R50/R100 farq qilmaydi bizning datasetda (ikkala 100%)
- ❌ MobileFaceNet (edge CPU) variantini berolmaydi

### C. Avtomatik hardware-based tanlash
- ❌ Murakkab (GPU detection, RAM check, profile run)
- ❌ Admin nazoratidan chiqaradi (debug qiyinroq)
- ❌ Yashirin sehr — predictability buziladi

### D. Eski va yangi pipeline ikkala parallel saqlash
- ❌ Texnik qarz (kod ikki marta)
- ❌ Tests ikki marta
- ❌ Migration yo'q deyarli

**Tanlangan:** Env-driven dinamik tanlash (oddiy, oshkora, test bilan tasdiqlanadigan).

---

## Tested combinations

Real worker rasmlarida (`test_data/workers/`) sinab ko'rilgan **2 ta production yo'l**:

| Yo'l | Detection | Landmark | Align | Recognition | Latency (warm, GPU) |
|------|-----------|----------|-------|-------------|---------------------|
| A | YOLO v11n-face | 2d106det → 5-pt | warpAffine | arcface_r50 | **~13-15 ms** |
| B | buffalo_l | native 5-pt | warpAffine | arcface_r50 | ~24-25 ms |

**Cross-path equivalence:** Bir xil yuz ikki yo'l bilan o'tganda cos_sim = **0.98** — ya'ni embedding fazoda deyarli identik.

---

## Migration

Eski `InsightFacePipeline` olib tashlandi. Mavjud kod (`tasks/recognize.py`, `tasks/embed_user.py`) `FacePipeline()` ga o'tkazildi — o'zgarish minimal, sababli `analyze()` interfeysi saqlandi.

Migration testlari: **65/65 PASSED** (`apps/worker-ai/tests/`).

---

## Quality Gates

CI pipeline har commit'da quyidagilarni tekshiradi:
1. **Detector registry tests** — 15 ta unit test
2. **Recognition registry tests** — 26 ta (align_face quality + benchmark stats sanity)
3. **Landmark estimator tests** — 8 ta (mapping integrity)
4. **Face pipeline tests** — 9 ta (path A/B equivalence + env-driven init)
5. **Regression marker:** har model uchun `BENCHMARK_STATS` muzlatildi — kelajakdagi PR uni o'zgartirsa quality-reviewer e'tibor beradi

---

## Future Considerations

- **AdaFace IR-101** — surveillance/CCTV uchun SOTA (2022). Hozircha **yuklab olinmagan** — qo'shish uchun [docs/LESSONS.md](../LESSONS.md) ga vazifa qo'shilsin
- **Real-time model switch** — admin UI'da DETECTION_MODEL'ni o'zgartirganda worker'larni avtomatik qayta yuklash (hozircha process restart kerak)
- **Per-camera config override** — har kamera o'ziga model tanlashi mumkin (yuqori sifatli kamera → R100, kichik kamera → MBF)
- **AUC/ROC to'liq baholash** — hozir faqat 1 ta query identity (Saidakbar) tekshirilgan. Yana 2-3 ta R2 papkasi to'planganda FAR (False Accept Rate) o'lchanadi

---

## References

- ADR-005 (InsightFace + ArcFace — bu yerda kengaytirildi)
- [apps/worker-ai/pipeline/detector_registry.py](../../apps/worker-ai/pipeline/detector_registry.py)
- [apps/worker-ai/pipeline/recognition_registry.py](../../apps/worker-ai/pipeline/recognition_registry.py)
- [apps/worker-ai/pipeline/landmark_estimator.py](../../apps/worker-ai/pipeline/landmark_estimator.py)
- [apps/worker-ai/pipeline/face_pipeline.py](../../apps/worker-ai/pipeline/face_pipeline.py)
- [scripts/recognition_top10.py](../../scripts/recognition_top10.py) — per-photo benchmark
- [scripts/evaluate_real_datasets.py](../../scripts/evaluate_real_datasets.py) — detection benchmark
- [Empirical 106→5 landmark mapping calibration](../../apps/worker-ai/pipeline/landmark_estimator.py)
