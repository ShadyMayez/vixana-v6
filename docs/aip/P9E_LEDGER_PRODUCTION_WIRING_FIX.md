# P9-e correction — the ledger's actual production call site

## Premise, re-derived from bytes

P9-e (`4dc9259`) claimed "`ExperimentLedger` gets its production callers." Re-checking
after landing: `AgentGuidedHPOExecutor` gained the capability to accept and use a
`ledger=`, and the unit/integration tests exercised that capability directly — but the
**one real production call site**, `Stage2ModelCouncil._train_with_agentic_hpo`
(`backend/brain/v5/stage2_model_council.py:1408`, pre-fix), constructed
`AgentGuidedHPOExecutor(self.run_dir, self.hpo_execution_config)` with no `ledger=`
argument at all. Default `None` short-circuits the filter. `ExperimentLedger` still had
**zero live callers** after P9-e landed — the exact "capability built but never
connected" pattern this project has hit repeatedly, reproduced by the package meant to
close it.

Caught before reporting P9-e's close, while beginning Item 4 recon (Item 4 depends on
tier state that only matters if the ledger is actually reached in production).

## Fix

`Stage2ModelCouncil.__init__` now constructs `self.experiment_ledger = ExperimentLedger()`
once. `V5Pipeline` constructs one `Stage2ModelCouncil` per pipeline run
(`backend/brain/v5/v5_pipeline.py:170`) and reuses it across every `loop_num` in the
`for loop_num in range(start_loop, 4)` S1<->S2 loop — so this instance attribute persists
in-memory for the acceptance scenario P9-e itself named ("proved on a run where the loop
re-enters Stage 2"). Disk persistence (crash-resume across process restarts) is
explicitly out of scope here — that is Item 1/4 checkpoint territory, not this fix.

`_train_with_agentic_hpo` now passes `ledger=self.experiment_ledger` at construction.

## Closed test list

1. `test_stage2_model_council_passes_its_own_ledger_to_the_executor` — monkeypatches
   `AgentGuidedHPOExecutor` with a capturing stub at the `stage2_model_council` module
   level, calls `_train_with_agentic_hpo` once, and asserts the captured `ledger` kwarg
   `is council.experiment_ledger` (identity, not just non-None). This tests the wiring
   gap specifically; the dedup mechanism itself is already proven by P9-e's own
   `test_stage2_hpo_skips_already_evaluated_suggestions_on_reentry`.

## Predicted gate outcome

Failing set unchanged from the P9-e baseline (`gate_baseline_post_p9e_4dc9259.txt`, 9
named failures) plus 1 new test passing. `test_v5_stages_modular.py::TestStage4CodeLabAndSandbox::test_sandbox_executor_runs_safe_code`
failed once during a combined-file run and passed both isolated and at clean HEAD in
isolation — pre-existing test-order pollution unrelated to this change, controlled for,
not counted as a new failure.

## What each outcome licenses

- Predicted outcome holds: land.
- A new failure elsewhere: the `ExperimentLedger` import or the constructor change had a
  side effect on an unrelated caller — stop, diagnose, do not land.

## Stop conditions

Any new failure outside `test_config_ledger_wiring.py`, not reproduced as pre-existing by
an isolated control run.
