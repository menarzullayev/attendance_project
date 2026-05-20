# Real Dataset Evaluation

**Total images:** 1754
**Total GT heads:** 2825
**IoU threshold:** 0.3
**Hardware:** RTX 2080 Ti · GPU mode

## Overall comparison

| Model | Recall | Precision | F1 | Avg IoU | Avg ms | p95 ms |
|-------|--------|-----------|-----|---------|--------|--------|
| **buffalo_s** | 61.45% | 88.30% | 0.7247 | 0.394 | 12.2 | 20.7 |
| **buffalo_m** | 70.05% | 79.45% | 0.7445 | 0.388 | 19.2 | 34.2 |
| **buffalo_l** | 78.12% | 82.91% | 0.8044 | 0.383 | 22.2 | 38.0 |
| **antelopev2** | 78.12% | 82.91% | 0.8044 | 0.383 | 26.4 | 46.5 |
| **yolov11n-face** | 83.04% | 84.48% | 0.8376 | 0.381 | 6.4 | 7.9 |
| **scrfd_34g_gnkps** | 84.53% | 83.53% | 0.8403 | 0.381 | 21.7 | 23.8 |

## buffalo_s — per-dataset

| Dataset | Images | GT | TP | FP | FN | Recall | Precision | F1 | Avg ms |
|---------|--------|-----|-----|-----|-----|--------|-----------|-----|--------|
| pictures | 847 | 1693 | 898 | 125 | 795 | 53.04% | 87.78% | 0.6613 | 12.8 |
| pictures2 | 400 | 495 | 400 | 0 | 95 | 80.81% | 100.00% | 0.8939 | 11.4 |
| pictures3 | 507 | 637 | 438 | 105 | 199 | 68.76% | 80.66% | 0.7424 | 11.7 |

## buffalo_m — per-dataset

| Dataset | Images | GT | TP | FP | FN | Recall | Precision | F1 | Avg ms |
|---------|--------|-----|-----|-----|-----|--------|-----------|-----|--------|
| pictures | 847 | 1693 | 1067 | 244 | 626 | 63.02% | 81.39% | 0.7104 | 20.4 |
| pictures2 | 400 | 495 | 427 | 0 | 68 | 86.26% | 100.00% | 0.9262 | 16.1 |
| pictures3 | 507 | 637 | 485 | 268 | 152 | 76.14% | 64.41% | 0.6978 | 19.8 |

## buffalo_l — per-dataset

| Dataset | Images | GT | TP | FP | FN | Recall | Precision | F1 | Avg ms |
|---------|--------|-----|-----|-----|-----|--------|-----------|-----|--------|
| pictures | 847 | 1693 | 1241 | 283 | 452 | 73.30% | 81.43% | 0.7715 | 24.9 |
| pictures2 | 400 | 495 | 443 | 0 | 52 | 89.49% | 100.00% | 0.9446 | 18.4 |
| pictures3 | 507 | 637 | 523 | 172 | 114 | 82.10% | 75.25% | 0.7853 | 20.9 |

## antelopev2 — per-dataset

| Dataset | Images | GT | TP | FP | FN | Recall | Precision | F1 | Avg ms |
|---------|--------|-----|-----|-----|-----|--------|-----------|-----|--------|
| pictures | 847 | 1693 | 1241 | 283 | 452 | 73.30% | 81.43% | 0.7715 | 29.9 |
| pictures2 | 400 | 495 | 443 | 0 | 52 | 89.49% | 100.00% | 0.9446 | 21.5 |
| pictures3 | 507 | 637 | 523 | 172 | 114 | 82.10% | 75.25% | 0.7853 | 24.7 |

## yolov11n-face — per-dataset

| Dataset | Images | GT | TP | FP | FN | Recall | Precision | F1 | Avg ms |
|---------|--------|-----|-----|-----|-----|--------|-----------|-----|--------|
| pictures | 847 | 1693 | 1346 | 200 | 347 | 79.50% | 87.06% | 0.8311 | 6.1 |
| pictures2 | 400 | 495 | 459 | 1 | 36 | 92.73% | 99.78% | 0.9613 | 6.4 |
| pictures3 | 507 | 637 | 541 | 230 | 96 | 84.93% | 70.17% | 0.7685 | 6.8 |

## scrfd_34g_gnkps — per-dataset

| Dataset | Images | GT | TP | FP | FN | Recall | Precision | F1 | Avg ms |
|---------|--------|-----|-----|-----|-----|--------|-----------|-----|--------|
| pictures | 847 | 1693 | 1383 | 455 | 310 | 81.69% | 75.24% | 0.7833 | 21.6 |
| pictures2 | 400 | 495 | 452 | 1 | 43 | 91.31% | 99.78% | 0.9536 | 21.8 |
| pictures3 | 507 | 637 | 553 | 15 | 84 | 86.81% | 97.36% | 0.9178 | 21.8 |

## Debug images

Annotated samples (every 50th image) saved to:
```
test_data/real_eval/<model>/<dataset>/NNNN_<filename>.jpg
```
Green = ground-truth head box, Yellow/Red = detection (yellow if score >0.7).