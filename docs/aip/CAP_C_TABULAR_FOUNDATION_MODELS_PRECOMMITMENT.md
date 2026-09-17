# Competitive Accuracy Plan, Phase C — tabular foundation models (TabPFN/TabICL)

Dispatch contract, written during the Codex outage (see [[P9G]]). **Reclassified from
verify-and-measure to wiring**, per the owner's explicit exercise-check instruction.

## §0 recon, derived from bytes — decisive, not a hypothesis

- `import tabpfn` in the production `.venv312` environment → `ModuleNotFoundError: No
  module named 'tabpfn'`. Not installed, despite code in `backend/brain/v5/
  stage3_advanced_lab.py`, `stage2_model_council.py`, `model_registry.py`,
  `external_adapter.py`, and `feature_flags.py` all referencing TabPFN with real
  feasibility-gating logic.
- Grepped 4 production `runs/` directories for any TabPFN artifact or log entry — **zero**
  hits. TabPFN has never executed in production, ever, reachable-but-never-reached — same
  shape as [[agent-loop-unused-ceiling]].
- TabICL: **no implementation at all**, metadata/config references only, no executable
  training/inference path anywhere in `backend/`.

**Reachability is not exercise** (standing project rule). Phase C's actual first
deliverable is proof of one real execution, not a benchmark against existing models.

## Scope

1. Install `tabpfn` in the production dependency set (this is a dependency-management
   change — Codex proposes the pin, owner/CI approves the actual install per normal
   dependency-change process, this is NOT a silent `pip install`).
2. Trace the existing feasibility-gating logic in `stage3_advanced_lab.py` /
   `stage2_model_council.py` end to end and confirm it actually calls TabPFN's fit/predict
   once the dependency exists — if the gating logic itself has a defect that would still
   prevent it firing even with the module installed, that is the finding, and this
   contract's job is to surface it, not silently patch around it.
3. TabICL: **descoped from this package** — it has zero implementation, which is a
   materially larger build than "install a missing dependency." Report it as its own
   gap, do not fold it into this contract (trigger 9, scope enlargement, if attempted).

## Closed test list

1. `test_tabpfn_importable` — GATED, the actual smoke test this package exists to make
   pass: `import tabpfn` succeeds post-dependency-change.
2. `test_tabpfn_feasibility_gate_fires_for_a_real_eligible_dataset` — construct a dataset
   shape TabPFN's existing gating logic should accept (small n, per the gating code's own
   thresholds), assert the gate returns eligible=True (GATED, no real model call needed to
   test the gate itself).
3. **First real execution** (UNGATED) — one real TabPFN fit/predict call on a real small
   eligible dataset from the existing P9 cohort, reporting whether it completes, its score,
   and wall-clock. This is the actual acceptance bar: "TabPFN has executed in production at
   least once, with a result," which has never been true before this package.

## Predicted gate outcome

Failing set unchanged, 2 new gated tests passing. Test 3 is UNGATED, reported separately.

## Stop conditions

If test 2's gate does NOT fire for an eligible dataset even with the dependency installed
— stop, the gating logic itself is broken, this is a different and larger defect than
"missing dependency" and needs its own escalation before proceeding.
