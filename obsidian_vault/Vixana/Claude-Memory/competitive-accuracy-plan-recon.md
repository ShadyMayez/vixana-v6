---
name: competitive-accuracy-plan-recon
description: "§0 recon for Competitive Accuracy Plan Phases A-F, run during a Codex outage. Phase B (diverse defaults) and Phase D (post-hoc ensembling) already fully implemented and exercised in production -- no build needed. Phase C (tabular foundation models) is wiring, not verify-and-measure: TabPFN never installed/executed despite Stage 3 wiring, TabICL has zero implementation. Phase A (bagged OOF) and Phase E (multi-layer stacking) have real, confirmed gaps."
metadata:
  node_type: memory
  type: project
  originSessionId: 96616875-ed36-49f0-ba94-94358d0971e3
---

# Competitive Accuracy Plan — §0 recon, all phases (2026-09-02)

Run during the Codex outage (blocked until Sep 27 2026 11:17 AM, confirmed genuine via
both MCP and plain CLI paths — see [[active-task]]), per owner instruction to use
implementer-blocked time on read-only recon rather than wait idle. This is the "capability
built, declared, never connected" check (§0/Q2 of the vixana-loop skill) applied to every
remaining phase before any dispatch contract is written, so contracts target what's
actually missing rather than what the plan assumed.

## Phase A — bagged OOF: real gap confirmed

Multi-seed OOF averaging exists at the **meta-learner / stacking layer** (the
`_attempt_stacking()` path — see Phase D/E below) and in Stage 3's neural seed-blend, but
**not for base-model configs** — a single candidate model in Stage 2 trains on one fold
assignment, one seed, no bagging. `stability_check.py` exists and does closely-related
repeated-seed evaluation but is **test-only, unwired to any production call site**. Phase A
needs real implementation: either wire `stability_check.py` in, or build base-model-level
bagged OOF fresh. Not a wiring-only phase — the gap is genuine.

## Phase B — diverse defaults: ALREADY DONE, exercised in 100% of runs

`WARM_STARTS` (`backend/brain/v5/hpo_spaces.py`) defines diverse default hyperparameter
sets per model family; `stage2_hpo.py`'s `_suggestions()` guarantees 4 baseline warm-start
trials before any search-driven suggestion, for **every** Stage 2 HPO run, unconditionally.
This is not a gap — Phase B likely needs **no new implementation**, only a
verification/measurement contract confirming the existing mechanism meets whatever
acceptance bar the plan intends (e.g. that the diversity is measured/reported, not that it
exists).

## Phase C — tabular foundation models: RECLASSIFIED, wiring not verify-and-measure

The owner's explicit instruction was to check exercise, not just reachability, for TabPFN
("wired into Stage 3, but reachability is not exercise... if Stage 3 is conditional and
never triggers, Phase C is not verify-and-measure — it's wiring"). Checked directly:

- `import tabpfn` → `ModuleNotFoundError: No module named 'tabpfn'` — the package is not
  even installed in the production environment despite Stage 3 code paths that reference
  it with real feasibility gating.
- Grepped 4 production `runs/` directories for any TabPFN artifact/log entry — **zero**
  hits. TabPFN has never executed in production, ever, despite being wired.
- TabICL has **no implementation at all** — metadata/config references only, no executable
  path.

This is decisive: Phase C is not "verify an existing integration performs well," it's
"install the dependency and prove the wired path actually fires end-to-end for the first
time." Changes the shape of Phase C's contract substantially — first deliverable is
existence proof of one real execution, not a benchmark.

## Phase D — post-hoc ensembling: ALREADY DONE, exercised in production

`ensemble_selector.py` implements Caruana-style greedy selection and weighted selection,
called unconditionally from `_attempt_stacking()` at 3 production call sites. Fully
implemented and exercised. One loose end: a feature flag exists in the code but is never
actually checked/gated anywhere — noted, not acted on. Phase D likely needs **no new
implementation**, same shape as Phase B (verification/measurement contract only).

## Phase E — multi-layer stacking + overfitting detection: real gap confirmed, partial

Single-layer stacking with correctly cross-fitted OOF construction is fully wired and
exercised (same `_attempt_stacking()` code as Phase D). A basic overfitting gate exists
(`stack_val_score >= best_candidate["val_score"]`) but there is **no stacking-specific
anomaly/overfitting detection** beyond that one inequality, and **no actual multi-layer
stacking** (deeper than one base→meta layer) anywhere in the codebase. Both sub-parts of
Phase E are genuine gaps requiring new implementation.

## Phase F — agents vs strengthened baseline: NOT YET RECON'D

Not touched this session. Recon still pending before any dispatch contract can be written.

## Items 5–6 (resource-efficiency, sequenced before the Competitive Accuracy Plan)

**Item 5 (streaming folds + dtype reduction):** both sub-gaps real. Fold materialization is
eager (`.iloc`-based, whole array in memory), no generator/streaming pattern exists
anywhere in the fold-iteration code. Dtype reduction: isolated tactical `float32` casts
exist in a few places, but no general reusable dtype-reduction utility — real gap, smaller
scope than it sounds.

**Item 6 (GPU residency):** `VRAMResourceLock` is real and exercised (confirmed via a
parallel recon agent, not a no-op). GPU routing for boosting model families
(`gpu_available()`, `_gpu_boosting_params()`) is real and conditional. Inconsistency noted:
neural-network device selection is **unconditional**, with no eviction-poll matching the
boosting path's discipline — worth flagging in the dispatch contract as something to
either fix or explicitly scope out. No GPU-vs-CPU benchmark at dataset scale exists
anywhere in the repo — genuine gap for the measurement half of Item 6.

## What this changes about dispatch order

Phases B and D need no build — likely just short measurement/report contracts, cheap to
dispatch first once Codex returns. Phase C's contract must lead with dependency
installation and a first-execution proof, not a benchmark design. Phases A and E, and
Items 5–6, need real implementation contracts of the shape already used for Item 4
([[p9e-config-ledger-landed]]'s successor, `P9F_FIDELITY_LADDER_PRECOMMITMENT.md`). Phase F
recon is the one piece still outstanding before the full phase set has a scoped contract.

See also [[active-task]], [[p9-memory-attribution]].
