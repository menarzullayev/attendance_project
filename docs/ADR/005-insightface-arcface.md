# ADR-005: InsightFace + ArcFace yuz tanish modeli

**Status:** ACCEPTED (qisman supersed — pastga qarang)
**Sana:** 2026-05-20
**Mas'ul:** CTO
**Qisman supersed:** [ADR-011](011-dynamic-ai-model-selection.md) — `buffalo_l` hardcoded qarori dinamik tanlash mexanizmiga (3 detection × 3 recognition) o'tkazildi. Umumiy AI stack (InsightFace + ArcFace family + ONNX Runtime + pgvector 512-D) saqlanib qoldi.

## Context

Face Recognition tizim uchun production-grade AI model kerak:
- 1000+ talaba/o'qituvchini ajrata olishi
- < 50ms inference (real-time uchun)
- 99%+ accuracy
- Self-hosted (xorijiy cloud yo'q — maxfiylik)
- GPU + CPU support
- Permissive license

Hardware: RTX 3060+ (12GB VRAM) mavjud bo'ladi.

## Decision

**InsightFace (buffalo_l) + ONNX Runtime CUDA** tanlandi.

### Stack
```
insightface==0.7.3
onnxruntime-gpu==1.17.0
opencv-python==4.10.0
numpy==1.26.0
```

### Models
- **RetinaFace** — yuz detection (~3-5ms GPU)
- **ArcFace (ResNet100)** — embedding 512-dim (~5-8ms GPU)
- **Buffalo_L** pre-trained bundle

### Pipeline
```python
from insightface.app import FaceAnalysis

app = FaceAnalysis(
    name='buffalo_l',
    providers=['CUDAExecutionProvider', 'CPUExecutionProvider'],
)
app.prepare(ctx_id=0, det_size=(640, 640))

faces = app.get(frame)
for face in faces:
    embedding = face.normed_embedding  # np.float32, shape (512,)
```

## Consequences

### Positive
- ✅ **Accuracy:** 99.83% LFW (industry-leading 2024-2025)
- ✅ **Speed:** ~10-15ms total per frame on RTX 3060
- ✅ **License:** MIT (no commercial restrictions)
- ✅ **ONNX Runtime:** CPU fallback mavjud (GPU yondisa)
- ✅ **Active development** — InsightFace tim haqiqatan ham model'larni yangilab boradi
- ✅ Embedding 512-dim → pgvector bilan ideal mos

### Negative
- ⚠ Buffalo_l model ~250MB disk
- ⚠ ONNX Runtime CUDA setup biroz nozik (CUDA + cuDNN versions match qilishi kerak)
- ⚠ Dokumentatsiya o'rta sifatda (DeepFace'dan kamroq)

### Mitigations
- Docker image versioning (CUDA 12.4 + cuDNN 9.x lock)
- Model files git-lfs yoki S3'dan download
- Internal wiki + ADR docs

## Alternatives Considered

### DeepFace (FaceNet/VGG-Face)
- ❌ TensorFlow asosida (RAM ko'p, 2-4GB)
- ❌ 1 PC stsenariy uchun og'irroq
- ❌ 97-99% accuracy (InsightFace'dan past)

### face_recognition (dlib)
- ❌ Eskirgan (2018 model)
- ❌ 99.38% accuracy (1000 talaba uchun katta xato sonini beradi)
- ❌ Modern emas

### Commercial APIs (AWS Rekognition, Face++)
- ❌ OPEX yuqori
- ❌ Talaba yuzlari xorijiy cloud'da (qonuniy muammo)
- ❌ Internet kerak
- ❌ Sizning OPEX + maxfiylik standartingizga zid

## Accuracy va Threshold

ArcFace 512-dim embedding cosine similarity:
- `> 0.65` — yuqori ishonch (auto-accept)
- `0.50 - 0.65` — o'rta (manual review optional)
- `< 0.50` — past (rejected, unknown)

Default threshold: **0.50** (industry standard).

## Quality Gates

CI pipeline'da:
1. Regression test suite — 1000 ta tasniflangan rasm
2. Accuracy >= 99% bo'lishi shart
3. Latency < 50ms p95 (CPU mode) bo'lishi shart

## Future Considerations

- **Anti-spoofing:** rasm/video orqali aldash detection (Phase B)
- **Mask detection:** yuz qoplangan (Phase C)
- **Quality scoring:** loyqa rasmlarni filter (built-in `face.det_score`)
- **Model upgrade:** InsightFace yangi versiya chiqsa, regression test → upgrade

## References
- [InsightFace GitHub](https://github.com/deepinsight/insightface)
- ArcFace paper: Deng et al., CVPR 2019
- [ONNX Runtime CUDA setup](https://onnxruntime.ai/docs/execution-providers/CUDA-ExecutionProvider.html)
- ADR-006 (pgvector for embedding storage)
