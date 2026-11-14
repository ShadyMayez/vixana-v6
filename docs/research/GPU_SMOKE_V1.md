# GPU smoke test v1 — commercial-clean tabular foundation models (2026-11-03)

RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED. **Not a benchmark**: toy and synthetic data, one split, default settings.
The question was only whether each model loads from a local checkpoint, fits in the GTX 1650 (4 GB, Turing) and
predicts sensibly. Script: `tools/research/gpu_smoke.py`; rows: `gpu_smoke_v1.jsonl`; venv `artifacts/venvs/gpu`
(torch 2.13 cu126); checkpoints in `artifacts/models/` (ignored).

Metrics: ROC AUC for breast_cancer (higher is better), log loss for digits and syn_cls_10k (lower), MAE for diabetes and
syn_reg_10k (lower). The 10k sets have 10,000 training rows (50 and 30 features). Each cell shows: score (fit +
predict seconds, peak GPU memory).

| Model | breast_cancer | digits | diabetes | syn_cls_10k | syn_reg_10k |
|---|---|---|---|---|---|
| lightgbm | 0.9855 (0 s, 0 MB) | 0.0615 (1 s, 0 MB) | 48.4602 (0 s, 0 MB) | 0.2513 (2 s, 0 MB) | 0.9166 (0 s, 0 MB) |
| kumo:small | 0.9950 (12 s, 219 MB) | 0.0123 (3 s, 478 MB) | 45.1797 (1 s, 171 MB) | 0.0391 (28 s, 1468 MB) | 0.7998 (17 s, 1443 MB) |
| kumo:medium | 0.9943 (14 s, 508 MB) | 0.0069 (9 s, 942 MB) | 44.7690 (2 s, 345 MB) | 0.0375 (58 s, 2477 MB) | 0.7971 (45 s, 2372 MB) |
| kumo:large | 0.9937 (14 s, 1078 MB) | 0.0078 (11 s, 1487 MB) | 45.2173 (2 s, 923 MB) | 0.0330 (88 s, 2380 MB) | 0.7972 (74 s, 2268 MB) |
| tabicl | 0.9952 (5 s, 542 MB) | 0.0115 (13 s, 1588 MB) | 44.2865 (2 s, 258 MB) | 0.0421 (97 s, 3084 MB) | 0.8038 (84 s, 2604 MB) |
| tabdpt | 0.9935 (4 s, 481 MB) | 0.0235 (2 s, 489 MB) | 44.7048 (2 s, 489 MB) | 0.0788 (8 s, 589 MB) | 0.8046 (53 s, 589 MB) |
| nori | n/a | n/a | 44.8245 (29 s, 213 MB) | n/a | OOM (3430 MB) |

## Licences checked (files shipped with the checkpoints)

| Model | Version | Weights licence | Commercial use |
|---|---|---|---|
| Kumo-Tabular S/M/L | v1.0.1 (NVIDIA) | OpenMDW-1.1 | Yes; keep licence and notices when redistributing |
| TabICLv2 | 2026-02-12 classifier and regressor | BSD-3-Clause | Yes |
| TabDPT | 1.3 (Layer 6) | Apache-2.0 | Yes |
| Nori-30M | Synthefy | Apache-2.0 (model card) | Yes |

## Findings

1. All four foundation-model families run on the 4 GB card for small tables. On every dataset the best of them is
   better than default LightGBM, often by a large margin; on the two multiclass tables, the best log loss is 8–9× lower.
2. Kumo-Tabular is best on 3 of the 5 tables: digits (medium), syn_cls_10k (large, 0.033) and syn_reg_10k (medium).
   TabICLv2 is best on the other 2: breast_cancer and diabetes. The two families are close, so an ensemble of both
   is the natural start.
3. Memory on the 4 GB card:
   - Kumo large fits 10k rows only if predictions are made 500 rows at a time. Turing has no memory-efficient
     attention kernel, so attention is computed in full.
   - Nori-30M runs out of memory at 10k rows, even with its CPU-offload memory policies.
4. Adapter notes for integration: TabDPT's `fit()` returns None, so call fit and predict separately. Kumo
   classification returns one column per class label.
5. On this card, timing is roughly 10–90 s per 10k-row fit and predict. A 24 GB card is needed for real benchmarks
   and for the Large model on bigger tables.
