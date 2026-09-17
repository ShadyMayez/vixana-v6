---
name: cap-e-multilayer-stacking-landed
description: Competitive Accuracy Plan Phase E (Multi-layer Stacking & Overfitting Protection) landed — 2-layer meta-model stacking on [X_raw || Layer-1 OOFs] with exact fold-mapping preservation and improbable improvement overfit detection
metadata: 
  node_type: memory
  type: project
  originSessionId: 7cd53711-5a8e-4559-8993-22d3993e5469
---

Competitive Accuracy Plan **Phase E LANDED** — Multi-layer Stacking & Overfitting Protection.

**Architectural Implementation:**
1. **2-Layer Meta-Model Stacking**: Extended stacking in `v5_pipeline.py` (`_build_layer2_meta_candidates`) to construct Layer-2 meta-models (`Layer2_LightGBM`, `Layer2_RandomForest`) trained on `[X_raw || Layer-1 OOF predictions]`.
2. **Strict Custody & Fold Mapping**: Evaluated Layer-2 meta-models out-of-fold using the **EXACT SAME `fold_mapping`** as Layer 1, preventing data leakage across layers.
3. **Overfitting Protection (`detect_overfitting`)**: Added `detect_overfitting` to `VixanaEnsembleSelector` to flag improbable score jumps relative to candidate spread before accepting a stack.
4. **Feature Flag**: Controlled via `stage2_multistack_enabled` in `feature_flags.py` (default `True`). When `False`, falls back to 1-layer greedy ensembling.
5. **Gated Results**: 5/5 tests in `tests/backend/test_cap_e_multilayer_stacking.py` passing (meta-features construction, flag disablement, fold-mapping preservation, overfit detection, single-layer applicability).
