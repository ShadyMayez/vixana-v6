---
name: p9e-config-ledger-landed
description: "Item 2 LANDED `4dc9259` then CORRECTED `ed2e438` -- the executor accepted ledger= but the one real call site never passed one, so ExperimentLedger still had zero live callers after 'landing'. Fixed same session, before reporting close. Baseline gate_baseline_post_p9e_fix_ed2e438.txt, identical failing set to P9-d throughout."
metadata:
  node_type: memory
  type: project
  originSessionId: 96616875-ed36-49f0-ba94-94358d0971e3
---

# Resource-efficiency Item 2 — configuration ledger wired (LANDED, then CORRECTED)

Commit `4dc9259` on `claude/quirky-wiles-0f77d6`, `/srv/vixana` — then `ed2e438`, same
session, before this item was reported closed.

## ⛔ The gap `4dc9259` shipped and `ed2e438` fixed

`4dc9259`'s own precommitment said "`ExperimentLedger` gets its production callers,"
verified only by a unit test that constructed `AgentGuidedHPOExecutor(ledger=...)`
directly. The one real production call site,
`Stage2ModelCouncil._train_with_agentic_hpo` (`stage2_model_council.py:1408`),
constructed the executor with **no `ledger=` argument** — default `None` disabled the
filter. `ExperimentLedger` had zero live callers after the package that was supposed to
give it one. Caught while starting Item 4 recon (Item 4 depends on tier state reaching
production), before P9-e was reported as closed to the owner.

Fix (`ed2e438`): `Stage2ModelCouncil.__init__` now builds one `ExperimentLedger()` and
keeps it as `self.experiment_ledger`; `V5Pipeline` constructs one `Stage2ModelCouncil`
per run and reuses it across every `loop_num` in the S1<->S2 loop
(`v5_pipeline.py:170`, `for loop_num in range(start_loop, 4)`), so the instance persists
in-memory across exactly the re-entry scenario P9-e's own acceptance criterion named.
`_train_with_agentic_hpo` now passes `ledger=self.experiment_ledger`. Disk persistence
across process restarts is explicitly NOT covered — that's Item 1/4 checkpoint
territory. New test: `test_stage2_model_council_passes_its_own_ledger_to_the_executor`
(monkeypatches the executor class, asserts identity of the captured `ledger` kwarg).

**Lesson, stated so it doesn't recur:** a test proving a capability works when driven
directly is not evidence the capability is reached in production. The reentry test in
`4dc9259` was itself methodologically sound (Step 5a-compliant: it traced call counts,
not just return shapes) — it just tested the capability's mechanism, not its wiring.
Both need checking, and neither substitutes for the other. This is the same failure
shape as [[agent-loop-unused-ceiling]] and the standing TabPFN-Phase-C instruction
("reachability is not exercise") — recurring in this project regardless of who catches
it.

## What changed

`ExperimentLedger` (`backend/accuracy/experiment_ledger.py`) gained
`has_been_evaluated(specification, tier) -> LedgerEntry | None` — finds a prior
entry at a given tier under **any** verdict, not just `rejected` (distinct from
`assert_not_previously_rejected`). Raises `LedgerError` on an unrecognized tier
rather than returning a false `None`.

`AgentGuidedHPOExecutor` (`backend/brain/v5/stage2_hpo.py`) gained an optional
`ledger=` constructor arg and a validated `tier: str = "screening"` param on
`run()`. When a ledger is passed, suggestions already evaluated at that tier are
filtered **before** the trial loop runs — a hit costs zero compute, not reduced
compute. Every completed trial gets recorded (`verdict="inconclusive"` — Stage2
renders no promotion judgment, that's downstream). Filtered hits surface in the
return dict as `skipped_ledger_hits`.

**Scope, stated explicitly and held to:** only the deterministic warm/random
suggestion path is wired. The Optuna TPE path already has its own study-native
fingerprint dedup and was left alone.

## The closed-set ruling

Owner instruction: key the ledger on `(spec_hash, fidelity_label)` where the
label is "a closed set from the start, even if it has one member today... an
unvalidated free string is how a vocabulary drifts." Rather than inventing a new
field, this package reused the pre-existing `TIERS = ("screening", "survivors",
"finalists", "hpo")` tuple already defined and validated in `experiment_ledger.py`
— it was already a closed vocabulary, just unconsumed. Item 4 (fidelity ladder,
still open) will give `TIER_SCHEDULE`'s fold/repeat counts real teeth; this
package only reused the label.

## Gate

Predicted: failing set unchanged from the P9-d baseline (9 named failures), new
tests passing, 0 fixed, 0 new failures.

Happened: **identical**, confirmed byte-for-byte (`diff` against
`/tmp/gate_pre_containment_2.txt`'s FAILED lines — clean) both at `4dc9259` and again
at the `ed2e438` correction. Baselines retained at
`/tmp/gate_baseline_post_p9e_4dc9259.txt` and `/tmp/gate_baseline_post_p9e_fix_ed2e438.txt`
(superseded baseline files kept, not overwritten in place).

One discrepancy, reported rather than absorbed: the pre-commitment's closed test
list named 4 tests; 5 landed (`test_stage2_hpo_without_ledger_is_unaffected` was
written beyond the closed list, as an extra safety check that `ledger=None`
preserves existing behaviour). All 5 pass.

## Bug caught during development

The acceptance test's second `run()` call initially came back `status="complete"`
instead of `"failed"` — not a filter bug. The Optuna TPE path (correctly, per its
own pre-existing dedup) filled the trial budget the ledger filter had emptied
with genuinely new configurations, since this package's own pre-commitment scoped
TPE out. Fixed by monkeypatching `stage2_hpo.optuna = None` in the test to isolate
the path actually under test — documented inline with a comment pointing at the
precommitment's Scope section, so a future reader doesn't mistake it for an
unrelated hack.

See also [[p9d-containment-landed]] (Item 1) and [[p9-memory-attribution]] (Item 3,
closed same session).
