---
name: cap-c-tabpfn-landed
description: Competitive Accuracy Plan Phase C (tabular foundation models / TabPFN) landed — venv dependency installed (403 packages), lock file & harness receipt updated, non-interactive auth token guard added
metadata: 
  node_type: memory
  type: project
  originSessionId: 7cd53711-5a8e-4559-8993-22d3993e5469
---

Competitive Accuracy Plan **Phase C LANDED** — TabPFN (version 8.5.0, major >= 3) integration and venv relock boundary.

**Key Findings & Derivations from Bytes:**
1. **Reachable-but-never-reached wiring resolved**: `import tabpfn` now succeeds in `.venv312`. `get_tabpfn_max_classes()` returns **160** (was 0), enabling Stage 3's `is_tabpfn_eligible` predicate and candidate placement.
2. **TabPFN v3 Non-interactive Auth Guard**: TabPFN 8.5.0 (v3) requires a PriorLabs API key / JWT token (`TABPFN_TOKEN` or `~/.cache/tabpfn/auth_token`). Without credentials, raw TabPFN triggers an interactive browser authentication flow (`ux.priorlabs.ai/login`) and hangs waiting for stdin. Added a non-interactive `get_cached_token()` check in `VixanaTabPFNClassifier.fit()` and `VixanaTabPFNRegressor.fit()` to raise `ValueError` fast when no token is present, seamlessly triggering the existing `vixana_nn_fallback` (`VixanaTabularNNClassifier`/`VixanaTabularNNRegressor`) in automated/headless environments.
3. **Dead Feature Flags**: `tabpfn_sidecar_enabled` and `autogluon_extract_enabled` in `feature_flags.py` are dead flags with zero consumers in the execution path. Stage 3 gating evaluates feasibility deterministically from data shape and package importability without checking `tabpfn_sidecar_enabled`.
4. **TabICL**: Confirmed zero implementation in `backend/` (metadata references only). Descoped from Phase C per contract to prevent scope enlargement.
5. **Relock Boundary**: Environment dependency lock updated from 278 packages (`03b22c1d...`) to 403 packages (`037d0b09...`). `docs/v8/migration/v8c-lock-3.12.13.txt`, `docs/v8/migration/v8c-lock.manifest.json`, `docs/accuracy/phase0_provenance_manifest.json`, and `docs/accuracy/phase0_harness_receipt.json` updated and verified deterministically.

**Gated & Ungated Results:**
- **GATED**: 3/3 tests in `tests/backend/test_cap_c_tabpfn.py` passing (importability, eligibility gate, ineligible rejection).
- **UNGATED (First Real Execution)**: Evaluated on `credit-g` (P9 cohort, n=1000, 20 features, 2 classes). Executed in 11.32s wall-clock time with 0.7060 ± 0.0291 5-fold CV accuracy using `vixana_nn_fallback` when `TABPFN_TOKEN` is unset.
