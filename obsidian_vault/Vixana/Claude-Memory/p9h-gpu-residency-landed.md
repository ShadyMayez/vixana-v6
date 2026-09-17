---
name: p9h-gpu-residency-landed
description: "Item 6 (GPU residency) LANDED `0b880c4` — VRAMResourceLock now wraps the real NN/Transformer training path opened by T-079; a real circular import caught and fixed; first UNGATED GPU-vs-CPU number for this path"
metadata:
  node_type: memory
  type: project
  originSessionId: 96616875-ed36-49f0-ba94-94358d0971e3
---

# Resource-efficiency Item 6 — GPU residency, LANDED `0b880c4`

Same-session follow-on to [[t079-nn-training-is-dead-code]]: Item 6's original premise
("wrap the existing `.to(device)` call in `VRAMResourceLock`") was false when first
attempted, because the call it needed to wrap was permanently dead code. Once T-079
closed (`928e405`) and made the torch path real, Item 6 became landable as originally
scoped — no restructuring needed, the contract (`docs/aip/P9H_GPU_RESIDENCY_PRECOMMITMENT.md`)
only needed its line-number citations re-derived against the shifted file.

## What was wired

`VRAMResourceLock().acquire()` now wraps model construction + `.to(resolved_device)` in
both `_fit_neural` and `_fit_transformer` (`backend/agents/custom_tabular_nn.py`) — the
same evict-then-acquire discipline the boosting path (Stage 2, `v5_pipeline.py`) already
used, now extended to the neural path for the first time in the file's life.

**Ordering, not call-count, is the assertion** — a spy on `_TabularNet.to()` /
`_TabularTransformerNet.to()` confirms eviction happens *before* the tensor claims the
device. Same shape as the P9-e wiring-test lesson and directly relevant to
[[t079-nn-training-is-dead-code]]'s own false-green lesson: a call-count assertion on
`acquire()` alone would pass even if the lock fired after the GPU claim.

## Real bug caught before landing: circular import

A module-top-level `from backend.brain.v5.model_router import VRAMResourceLock` created a
genuine cycle: `backend.agents` → `custom_tabular_nn` → `backend.brain.v5.model_router` →
`backend.brain.__init__` (pulls in `advanced_lab` → `branch_executor`) →
`backend.agents.CLASSIFICATION_MODELS` (not yet defined at that point in
`backend.agents.__init__`'s own execution) → `ImportError`.

**This is order-dependent** — it only failed depending on which package a caller imports
first. It passed in one test file (`test_p9h_gpu_residency.py`, which happened to import
`backend.brain.v5.model_router` before `backend.agents.custom_tabular_nn`) and failed in
another (`test_p9h_gpu_cpu_benchmark.py`, which imported a `backend.agents` submodule
first, triggering `backend.agents.__init__` before `CLASSIFICATION_MODELS` was defined).
Fixed with a per-function lazy import inside both `_fit_neural` and `_fit_transformer`,
matching the pattern `backend/brain/v5/v5_pipeline.py` already uses for the same class —
not a new idiom, an existing one this module hadn't followed.

**Standing lesson, same family as T-079's:** "worked when I tested it, failed on a
different caller" is not evidence of correctness — it's evidence the test didn't exercise
enough import orderings. Caught here by running two independent test files that happened
to import in different orders, not by any single test predicting it.

## UNGATED benchmark

`backend/agents/gpu_cpu_benchmark.py` (item 2 of scope) — synthetic 5000-row/30-feature
fixture, 50 epochs, `device="cuda"` vs `device="cpu"` forced on the same
`VixanaTabularNNClassifier`. Result at commit `928e405`, `.venv312`
(`torch==2.12.0+cu130`): **GPU 5.97s vs CPU 11.06s, ~1.85x faster.** n=1, one dataset
shape, one seed — reported as a finding per the evidence-class rule, not a general claim
about all dataset shapes or the boosting path. The gate itself only exercises the
harness's structure (`test_gpu_cpu_benchmark_runs_both_paths`), not this comparison.

## Gate

Predicted: failing set unchanged from the T-079 post-fix baseline (9 failed,
`/tmp/gate_baseline_post_t079_928e405.txt`), 4 new gated tests passing. Actual
(`/tmp/gate_baseline_post_p9h_0b880c4.txt`, 9 failed): exact byte-for-byte match.

## What's now unblocked

Competitive Accuracy Plan resumes per the dispatch order in [[active-task]]: Phases B/D
(cheap verification, already implemented+exercised) land first, then A/C/E (real builds),
Phase F last (needs A/C/E landed).
