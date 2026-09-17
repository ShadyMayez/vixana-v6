# Resource-efficiency Item 6 — GPU residency enforcement

Dispatch contract, written during the same Codex outage as [[P9G]]. Sequenced after
Item 5.

## §0 recon, derived from bytes

`VRAMResourceLock` (`backend/brain/v5/model_router.py:20`) is real and exercised, not a
no-op: `evict_vram()` (line 29) issues a real eviction command to the local Ollama host
before ML training, and `acquire()` (line 60) is a context manager wrapping training
blocks. GPU routing for boosting model families is real and conditional on GPU presence.
**Recon correction (derivable, not escalated):** `gpu_available()` / `_gpu_boosting_params()`
are NOT in `model_router.py` — confirmed via `grep -rn "^def gpu_available\|^def
_gpu_boosting_params" backend/` they live in `backend/agents/__init__.py:217` and `:244`.
Also confirmed this session: this sandbox has a real GPU (`nvidia-smi` reports a GTX 1650),
and the project's own venv (`backend/.venv312`) has `torch==2.12.0+cu130` with
`torch.cuda.is_available() == True` — a system-python `torch` outside that venv reports
`False`, which would have been a false "no GPU" recon if checked with the wrong
interpreter. The benchmark (item 4, scope below) is a real GPU-vs-CPU comparison, not a
"GPU unavailable" null result.

**Confirmed inconsistency:** `backend/agents/custom_tabular_nn.py`'s `_resolve_device()`
(now line 268, mirrored at line 632 for the Transformer base — shifted from the original
recon's 235/595 by the T-079 fix, structurally unchanged) picks CUDA unconditionally
whenever `torch.cuda.is_available()` — `"cuda" if bool(torch.cuda.is_available()) else
"cpu"` — with **no call into `VRAMResourceLock`, no eviction-poll, no acquire() wrapping**.
The boosting path's GPU discipline (evict-then-acquire) is not applied to the neural
network path at all. This is a real, confirmed gap, not a hypothesis.

**Re-derived 2026-09-02 post-T-079 (`928e405`):** the gap is now live for the first time.
Model construction + `.to(resolved_device)` happens at line 372 (`_TabularNet`/NN base)
and line 744 (`_TabularTransformerNet`/Transformer base) — both now reachable through the
real torch path (`_ensure_nn_classes()`), not the old permanent stub-class fallback. Item
6's premise ("wrap an existing call in a lock") is true again now that the call is real.

No GPU-vs-CPU benchmark at dataset scale exists anywhere in the repo — the measurement
half of Item 6 is a genuine gap too.

## Scope

1. **Close the NN device-selection gap.** `custom_tabular_nn.py`'s device resolution must
   go through the same `VRAMResourceLock.acquire()` discipline the boosting path already
   uses — evict any resident LLM before claiming the GPU for NN training, release after.
   Do not change `_resolve_device()`'s cuda-vs-cpu decision logic itself, only wrap its use
   in the existing lock.
2. **GPU-vs-CPU benchmark.** One measurement harness that runs a representative model
   family (pick one boosting family already GPU-routed, e.g. via `_gpu_boosting_params()`)
   on the same dataset/fold assignment with GPU forced on vs off, reporting wall-clock and
   peak VRAM/RSS. UNGATED — real hardware, real timing.

## Closed test list

1. `test_nn_training_acquires_vram_lock` — mock `VRAMResourceLock.acquire`, assert
   `custom_tabular_nn`'s training entry point calls it exactly once per training call
   (call-count assertion, not return-shape — the P9-e wiring-test lesson from
   [[p9e-config-ledger-landed]] applies directly here: constructing the NN class with a
   lock passed in would prove the constructor accepts one, not that training calls it).
2. `test_nn_training_evicts_before_claiming_gpu` — asserts eviction happens before the
   `.to(device)` call, not after — ordering matters, a lock acquired after the tensor move
   already claimed VRAM is not a real guard.
3. `test_gpu_cpu_benchmark_runs_both_paths` — GATED structural test: the benchmark harness
   itself executes without error and produces both a GPU-forced and CPU-forced result
   record (does not assert GPU is actually faster — that's the UNGATED finding, not a gate
   assertion).
4. **The benchmark itself** (UNGATED) — actual wall-clock/VRAM numbers, GPU vs CPU, same
   dataset/fold/seed, reported inline with model/dataset/commit/n per the evidence-class
   rule.

## Predicted gate outcome

Failing set unchanged from the baseline active at dispatch time (re-derive fresh — see
[[active-task]]), 3 new gated tests passing.

## Stop conditions

Any change to `_resolve_device()`'s cuda-vs-cpu decision itself (out of scope — this
package only adds the lock, not new routing logic). The benchmark showing GPU training is
*not* faster for the tested family — report as a finding, don't suppress it, but don't let
it block landing the lock-wiring fix, which is independently correct regardless of the
benchmark's outcome.
