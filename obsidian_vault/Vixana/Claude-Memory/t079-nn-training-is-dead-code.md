---
name: t079-nn-training-is-dead-code
description: "T-079 CLOSED `928e405` — every neural-network model this pipeline had ever trained in production was actually a plain sklearn MLP; module-import-order defect, fixed via lazy class-build + identity-keyed cache"
metadata:
  node_type: memory
  type: project
  originSessionId: 96616875-ed36-49f0-ba94-94358d0971e3
---

# T-079 — the NN training path is dead code

## ✅ CLOSED `928e405`, self-implemented under [[codex-outage-self-implement-override]]

Owner ruling: "T-079 is the largest defect this project has found. Fix it, before
anything else in the queue." Fix shape per owner instruction: lazy-build
`_TabularNet`/`_TabularTransformerNet` inside a function called after `_ensure_torch()`
succeeds (not a restructure of the module's import handling), narrow the blanket
`except Exception` in all four `fit()` methods to `except RuntimeError`, call
`_ensure_torch()` from all four (only the NN Classifier did before). Acceptance was
behavioural: `type(model.model_) is m._TabularNet`, not just a string field or "no
exception raised" — a fixture (`_BrokenTabularNet`, no-arg stub reproducing the exact
historical bug shape) proves it discriminates.

**Reachability question the owner asked to derive before scoping:** no artifact in this
repo's `runs/`/`backend/outputs/`/`mlruns/` shows Stage 3 (`Stage3AdvancedLab`, the only
production caller) ever having fired — every found `stage_3_advanced_lab.json` reports
`"triggered": false`. The wiring is real and reachable, will fire on any dataset where
Stage 2 plateaus, but the defect's blast radius on this repo's own committed results is
prospective, not retroactive — no specific past accuracy number is known-corrupted by it.

**Bonus in-scope fix:** `_BaseVixanaTabularTransformer._fallback_fit` was missing a
`sample_weight` parameter entirely — the Transformer classes' own fallback safety net
(which the owner said "can stay") was itself broken and would `TypeError` if ever
exercised. Fixed as a direct dependency of the narrow scope, not creep.

**Gate:** clean pre-fix baseline 15 failed (`/tmp/gate_baseline_pre_t079_5052a9b_clean.txt`)
→ post-fix 9 failed (`/tmp/gate_baseline_post_t079_928e405.txt`). Byte-for-byte diff: the
6 T-079-scoped tests (5 new RED + `test_pytorch_estimators_serialization_consistency`)
flipped green, the other 8 pre-existing failures unchanged, zero new failures — exact
match to the pre-committed prediction in `docs/aip/T079_NN_DEAD_CODE_PRECOMMITMENT.md`.

## A second false-green, caught by self-review before landing (not by the closed test list)

The first fix version cached the lazily-built classes on "already built, not None" —
correct under real usage (torch's own `nn` module is a process-lifetime singleton) but
wrong under test: `test_custom_tabular_nn.py::test_tabular_nn_classifier_falls_back_to_sklearn_when_torch_path_fails`
monkeypatches this module's `nn` name to a fake `types.SimpleNamespace(Module=DummyModule)`
to exercise the fallback path. If that test's `fit()` call reached
`_ensure_nn_classes()` before any real one did, the real `_TabularNetImpl(nn.Module)`
got built against the **fake** base class and cached globally — permanent, for the rest
of the process, even after monkeypatch teardown restored the real `nn`. Invisible in an
isolated per-file test run (order happened to be fine); surfaced only as a **full-suite
gate mismatch**: 4 of 6 new T-079 tests red in the gate, green standalone
(`AttributeError: '_TabularNetImpl' object has no attribute 'to'` — the fake
`DummyModule` base has no real `nn.Module.to()`). Fixed by keying the cache on the `nn`
object's *identity*, not just "already built" — a restored real `nn` forces a rebuild.

**Standing lesson:** an idempotent build-once cache on a module-level name that a test
suite legitimately monkeypatches is a fresh injection surface for exactly the same class
of defect T-079 itself was — "worked in isolation, broke under real ordering" is why
Step 7 of the vixana-loop insists on the *full* gate, not a scoped one, before landing.

---

# Original finding (pre-fix)

Found 2026-09-02 while attacking [[p9h-item6-gpu-residency]] (GPU residency enforcement,
parked — see below). Orthogonal to GPU residency; discovered via the closed test list's
own ordering test catching a false green from the call-count test sitting next to it.

## The defect

`backend/agents/custom_tabular_nn.py` defines the real torch-backed `_TabularNet` /
`_TabularTransformerNet` classes inside a module-top-level `if nn is not None:` gate
(lines ~56, ~86), with no-op stub classes (`class _TabularNet: pass`) in the `else`
branch (lines ~174-179). The module-level `nn` name is only ever set by `_ensure_torch()`
— and `_ensure_torch()` is called from *inside* `fit()`, only on
`VixanaTabularNNClassifier` (line 447). The Regressor and both Transformer `fit()`
methods don't even call it — they just check `if torch is None`.

Module top-level code runs exactly once, at import time, before `_ensure_torch()` has
ever been called by anything. `nn` is therefore always `None` at that moment, the `else`
branch always wins, and `_TabularNet`/`_TabularTransformerNet` are **permanently bound to
their argument-less stub classes for the life of the process** — regardless of whether
torch/CUDA are actually available, and regardless of any later `_ensure_torch()` call.

This is a pure module-import-order defect, structurally different from (and more severe
than) an ordinary lazy-import miss: gating class *definition* at module top level on a
runtime condition that only becomes true later, inside a method, can never self-correct.

## Consequence in production

Every real `.fit()` call on `VixanaTabularNNClassifier`, `VixanaTabularNNRegressor`,
`VixanaTabularTransformerClassifier`, `VixanaTabularTransformerRegressor` hits
`TypeError: _TabularNet() takes no arguments` (or `_TabularTransformerNet`) inside
`_fit_neural`/`_fit_transformer`. This is caught by a blanket `except Exception` in each
class's `fit()` and silently redirected to `_fallback_fit` — plain sklearn
`MLPClassifier`/`MLPRegressor`, CPU-only, none of the batch-norm/label-smoothing/
FT-Transformer architecture the class advertises. `fit_backend_` is set to
`"sklearn_fallback_after_torch_failure"` on every call, but nothing in production or the
gate asserts or surfaces that field — it is a silent, permanent substitution that has
apparently been true unconditionally since this file was written.

**Any accuracy conclusion in this project that credits `VixanaTabularNNClassifier`/
`Regressor` or the FT-Transformer variants with a real neural-network result should be
re-read as "plain sklearn MLP, CPU-only" instead.** Not re-auditing prior AIP/accuracy-
program results here — flagging so it is not rediscovered, and so anyone citing a
"neural network" result checks `fit_backend_` first.

## Confirmed 100% reproducible, independent of environment

Verified in a fresh process using the project's own `.venv312`
(`torch==2.12.0+cu130`, `torch.cuda.is_available() == True`, real GTX 1650 present via
`nvidia-smi`). The bug is not about GPU/torch availability at all — a system-python
`torch` outside that venv would also report `False` for CUDA and produce a different,
unrelated false negative, but that is not what's happening here. Reproduction sequence:
1. Calling `_TabularNet`/`_TabularTransformerNet` directly without `_ensure_torch()`
   first raised `AttributeError` on `None.manual_seed` — expected, not the real bug.
2. `.fit()` on `VixanaTabularTransformerClassifier` surfaced a separate, unrelated,
   pre-existing bug in the fallback path itself (`_fallback_fit() got an unexpected
   keyword argument 'sample_weight'`) — not fixed, not filed separately, implicitly
   covered by the note below about the blanket except-Exception hiding failures.
3. Definitive repro: `import backend.agents.custom_tabular_nn as m; m._ensure_torch()`
   then calling `_fit_transformer`/`_fit_neural` directly surfaced the real root cause —
   `TypeError: _TabularNet() takes no arguments` / same for `_TabularTransformerNet`.
4. `grep -rn "_ensure_torch\b" backend/` confirmed only 2 hits total: the `def` (line 19)
   and exactly one call site (line 447, inside `VixanaTabularNNClassifier.fit()` only).

## The false-green lesson (worth keeping on its own)

A call-count test (`with VRAMResourceLock().acquire(): model =
_TabularNet(...).to(device)`) passed even though `_TabularNet(...)` immediately raised,
because `acquire()` fires on `__enter__` regardless of whether the `with` body succeeds.
Only the *ordering* test (assert `.to(device)` is actually reached, and reached after
eviction) caught it. Same shape as the P9-e wiring-test lesson the P9H contract itself
cited going in — call-count alone is not sufficient without an ordering/completion
assertion downstream of the call. See [[p9e-config-ledger-landed]].

## Fix shape (not designed — deferred, see below)

Make `_TabularNet`/`_TabularTransformerNet` real, reachable classes regardless of import
order — e.g. build them lazily inside `_fit_neural`/`_fit_transformer` after
`_ensure_torch()` has run, instead of gating class *definition* on `nn` at module top
level. Also worth fixing in the same package: the blanket `except Exception` in all four
`fit()` methods, which is what let this run silently since the file was written; and the
Regressor/Transformer `fit()` methods not calling `_ensure_torch()` at all (only the NN
Classifier does).

## What happened to Item 6 (GPU residency) because of this

Item 6's own scope ("wrap the existing `.to(device)` call in `VRAMResourceLock`, don't
touch `_resolve_device()`'s decision logic") assumed a live code path — it isn't one.
Fixing T-079 is a bigger, unrelated restructuring of how the module handles lazy torch
imports, not "add a lock around an existing call" — scope enlargement per the
vixana-loop's Trigger 9 (§6). Asked the owner via `AskUserQuestion`; owner ruling
2026-09-02: **stop Item 6 entirely, escalate the stub-class bug first.** All in-progress
Item 6 code was reverted (`git checkout -- backend/agents/custom_tabular_nn.py`, test
file deleted) — the working tree is clean of Item 6 artifacts. `custom_tabular_nn.py` is
untouched; `docs/aip/P9H_GPU_RESIDENCY_PRECOMMITMENT.md` retains one derivable recon
correction (function-location citation) made before the stop, harmless to leave in place.

No further action on T-079 or Item 6 without further owner instruction. See
[[active-task]] for current sequencing. Ticket entry: [[tickets]] T-079.
