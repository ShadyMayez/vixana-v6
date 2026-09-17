# T-079 — NN/Transformer training path is dead code

Dispatch contract, self-implemented under the 2026-09-02 Codex-outage override. Supersedes
Item 6 (GPU residency, parked) as the priority — [[t079-nn-training-is-dead-code]] /
[[active-task]]. Owner ruling 2026-09-02: fix this before anything else in the queue.

## §0 recon, derived from bytes

`backend/agents/custom_tabular_nn.py`: `_TabularNet`/`_TabularTransformerNet` are defined
inside a module-top-level `if nn is not None:` gate (line 56), with no-op stub classes in
the `else` branch (lines 174-179). `nn` is only ever set by `_ensure_torch()` (line 19),
which is called from *inside* `fit()` — module top-level code runs once, at import time,
before `_ensure_torch()` has ever run, so `nn` is always `None` there and the stub classes
win permanently. `_ensure_torch()` is called at exactly one site (`grep -rn
"_ensure_torch\b" backend/` → line 19 def, line 445 call) — inside
`VixanaTabularNNClassifier.fit()` only. `VixanaTabularNNRegressor.fit()` (line 489),
`VixanaTabularTransformerClassifier.fit()` (line 812), and
`VixanaTabularTransformerRegressor.fit()` (line 863) never call it at all — they only
check `if torch is None`, so absent a prior Classifier.fit() call in-process, `torch` stays
`None` for them too and they hit the same stub-class fallback via a different path.

**Pre-registered evidence this package needs — already failing, found before writing this
contract:** `tests/backend/test_custom_tabular_nn.py::test_pytorch_estimators_serialization_consistency`
already asserts `fit_backend_ == "torch"` / `"torch_transformer"` for all four classes and
is failing today at the very first assertion (`assert clf.fit_backend_ == "torch"` →
`sklearn_fallback_after_torch_failure`). This is in the current gate baseline
(`/tmp/gate_baseline_post_p9f_477258a.txt`) as a pre-existing failure — it already specifies
the exact behaviour this fix restores; nothing here should be read as a new requirement.

**Confirmed the reachability question the owner asked to derive first:** no artifact in
this repo (`runs/`, `backend/outputs/`, `mlruns/`) shows Stage 3 (`Stage3AdvancedLab`,
the only production caller of `_train_neural`/the four estimator classes) ever having
fired — every `stage_3_advanced_lab.json` found (`run_supervisor_test`,
`run_finalist_retry_test`, `run_learning_cycle_retry_test`, `run_lean_debate_test`) reports
`"triggered": false` (Stage 2 met target first, "stop_target_met"). Stage 3 is lazy
escalation, gated on Stage 2 failing to reach target. This does not shrink the defect —
the wiring is real, is reachable, and *will* fire on any dataset where Stage 2 plateaus —
but it means no committed accuracy result in this repo's own run artifacts is currently
known to be corrupted by it; the risk is prospective (any future Stage-3-triggering run,
and any future GPU-residency/benchmark work), not a retraction of a specific past number.

**Confirmed independent of GPU/CUDA availability** (carried over from Item 6's recon,
still true): reproduced with the project's own `.venv312` (`torch==2.12.0+cu130`,
`torch.cuda.is_available() == True`, real GTX 1650). Pure import-order defect.

## Scope — stays narrow, per owner instruction

1. **Lazy-build shape.** Make `_TabularNet`/`_TabularTransformerNet` real classes,
   constructed inside a function called after `_ensure_torch()` has succeeded — not a
   restructure of the module's lazy-torch-import handling itself. Idempotent (build once,
   cache on module globals).
2. **`_ensure_torch()` called from all four `fit()` methods**, not just the NN Classifier
   — required for the lazy-build to actually reach a torch-backed path on Regressor and
   both Transformer classes; without it those three never even try the import, independent
   of the class-construction fix. This is the same defect class, not scope creep — leaving
   3 of 4 classes on the old broken path would not close T-079.
3. **Narrow the blanket `except Exception` in all four `fit()` methods to `except
   RuntimeError`.** `TypeError`/`AttributeError`/`NameError`/`ImportError` from a bug in
   this module's own code must propagate, not be silently redirected to the fallback —
   that blanket catch is what made this defect invisible for the file's entire life.
   `RuntimeError` (CUDA OOM, cuDNN failures, the explicit "fit completed without
   initializing model_" consistency check) remains a legitimate fallback trigger. The
   fallback path itself is unchanged.
4. **No change to `_resolve_device()`'s cuda-vs-cpu decision logic, `_fit_neural`'s
   training loop internals, or `_fit_transformer`'s training loop internals** beyond what
   referencing the now-lazily-built classes requires.

## Closed test list

1. `test_nn_classifier_trains_via_real_torch_class` — fit `VixanaTabularNNClassifier` on a
   synthetic classification fixture; assert `fit_backend_ == "torch"` AND
   `type(model.model_) is custom_tabular_nn._TabularNet` (class-identity, not just a string
   field — a string could be wrong independent of what actually ran). On today's code this
   fails via the same path `test_pytorch_estimators_serialization_consistency` already
   fails through — proves the fixture discriminates against the current, broken
   implementation.
2. `test_nn_regressor_trains_via_real_torch_class` — same for `VixanaTabularNNRegressor`,
   which additionally proves the `_ensure_torch()` fix (this class calls it today: never).
3. `test_transformer_classifier_trains_via_real_torch_class` — same for
   `VixanaTabularTransformerClassifier`, checks `_TabularTransformerNet`.
4. `test_transformer_regressor_trains_via_real_torch_class` — same for
   `VixanaTabularTransformerRegressor`.
5. `test_fit_does_not_swallow_class_construction_typeerror` — monkeypatch
   `custom_tabular_nn._TabularNet` to a class requiring an incompatible constructor
   signature (reproducing the exact shape of the real historical bug) and assert
   `VixanaTabularNNClassifier().fit(...)` **raises** `TypeError`, not falls back silently.
   This is the direct proof the invisibility mechanism is closed.
6. `test_fit_still_falls_back_on_runtime_error` — monkeypatch `_fit_neural` to raise
   `RuntimeError` (same shape as the pre-existing
   `test_tabular_nn_classifier_falls_back_to_sklearn_when_torch_path_fails`) and assert the
   fallback still fires with `fit_backend_ == "sklearn_fallback_after_torch_failure"` —
   proves the narrowing didn't remove the legitimate fallback path.
7. **Pre-existing tests must flip green, not be edited**:
   `test_pytorch_estimators_serialization_consistency` (currently failing, asserts
   `fit_backend_` for all four classes — the strongest pre-registered signal this fix is
   correct) and `test_tabular_nn_classifier_falls_back_to_sklearn_when_torch_path_fails`
   (currently passing, must stay passing — it forces a `RuntimeError` from `_fit_neural`
   directly, independent of class construction).

## Predicted gate outcome

Fresh baseline: `/tmp/gate_baseline_pre_t079_5052a9b.txt` (full gate at HEAD `5052a9b`,
run before any T-079 edit). Predicted: failing set shrinks by exactly 1
(`test_pytorch_estimators_serialization_consistency` flips to pass), 6 new tests added and
passing, no other test's outcome changes.

## Stop conditions

Any change required to `_resolve_device()`'s routing logic, to `_fit_neural`/
`_fit_transformer`'s numerical training behaviour (loss values, architecture), or to
Stage 3's escalation trigger — out of scope, report rather than absorb. Any gate failure
outside the one predicted flip. Any new failure in `test_pytorch_estimators_serialization_consistency`'s
sibling assertions (pickling round-trip / prediction consistency) — those exercise the
`__setstate__` path this fix also touches, and a divergence there is a real regression, not
noise.
