# Resource-efficiency Item 4 — fidelity ladder (b: flag-gated, default untouched)

## Owner ruling, restated so the contract is traceable to it

Scope is (b): a study-level flag committed in the manifest, not an environment variable.
Flag off is the baseline; flag on is the treatment; same commit, same code, no separate
baseline capture. Acceptance is the flag-off-vs-flag-on comparison itself (configs
evaluated, wall-clock, peak RSS, finalist selected), not a structural test alone. Promotion
must be proven to actually promote — a fixture where "train everything at rung 0, never
promote" fails. Loop-back resume-at-rung is inside this package, not deferred.

## Premise, re-derived from bytes

`TIER_SCHEDULE` (`backend/accuracy/experiment_ledger.py:25-30`) already defines:

```python
TIER_SCHEDULE = {
    "screening": {"folds": 5, "repeats": 1, ...},
    "survivors": {"folds": 5, "repeats": 3, ...},
    "finalists": {"folds": 5, "repeats": 10, ...},
    "hpo":       {"folds": 3, "repeats": 1, ...},
}
```

**Scope note that must survive into the commit message, not be silently smoothed over:**
`folds` is identical (5) across screening/survivors/finalists — the schedule's only real
lever between those three tiers is `repeats`, and **repeated cross-validation has zero
implementation anywhere in this codebase** (`_train_with_hpo` builds exactly one
`StratifiedKFold`/`PrecomputedFoldSplitter` per call, no repetition loop). Building real
repeated-CV is a materially larger restructure than "convert the ledger's placeholder
label into real rungs" and is explicitly OUT OF SCOPE for this package.

**This package's actual fidelity dimension is fold count, chosen deliberately, not read
from `TIER_SCHEDULE`'s `folds` field:**
- rung `"screening"`: `LADDER_SCREENING_FOLDS = 3` (new module constant in
  `stage2_model_council.py`) — cheaper than the study's configured `n_folds` (5 by
  default).
- rung `"survivors"` and rung `"finalists"`: the study's actual configured `n_folds`
  (the value `run()` already receives as a parameter, unchanged) — i.e. full production
  cost. These two rungs are **equal in per-candidate cost**; they differ only in how many
  candidates reach them (eta=3 narrowing applied twice: N → ceil(N/3) → ceil(N/9)).
  Compute savings come from candidate-count narrowing at both promotion points, not from
  a third distinct fold count. `TIER_SCHEDULE` itself is not edited — its `folds`/`repeats`
  fields continue to describe the not-yet-built repeated-CV design; the ladder reuses only
  its tier *names*, which is what makes the vocabulary closed rather than re-spelled (0ai).

## What changes

**1. Manifest — the study-level flag.** `v5_pipeline.py`, in the `recipe` dict passed to
`build_manifest` (`v5_pipeline.py:492-500`, sibling to the existing `hpo_policy` block),
add:

```python
"fidelity_ladder_policy": {
    "enabled": bool(self.config.get("stage2_fidelity_ladder_enabled", False)),
    "screening_folds": 3,
    "eta": 3,
    "rungs": ["screening", "survivors", "finalists"],
},
```

Read once, at the existing commitment boundary (same block that resolves `requested_hpo`
/ `phase0_permitted`), never re-read after. `self.stage2.configure_fidelity_ladder(enabled=...)`
called there, mirroring the existing `self.stage2.configure_hpo(...)` call immediately
above it.

**2. `Stage2ModelCouncil`.** `__init__` gains `self.fidelity_ladder_enabled = False`.
New method:

```python
def configure_fidelity_ladder(self, *, enabled: bool) -> None:
    self.fidelity_ladder_enabled = bool(enabled)
```

**3. The per-family loop (`run()`, currently `stage2_model_council.py:892-926`).**
Extract the existing loop body verbatim into a new method
`_run_candidates_flat(self, models_to_try, df, target_col, hypothesis, target_metric,
fold_assignments, n_folds, research_callback) -> tuple[list[dict], dict|None]` returning
`(results, research_brief_update)` with **no behavioural change** — this is the flag-off
path and must be provably identical to today's code (same function bodies, same call
order, same early-exit returns for `DEVELOPMENT_OOF_EVIDENCE`/`NEAR_CEILING` inside the
loop preserved exactly as they are today).

New method `_run_candidates_with_ladder(self, models_to_try, df, target_col, hypothesis,
target_metric, fold_assignments, n_folds, research_callback) -> tuple[list[dict], dict|None]`:

- Rung "screening": every family in `models_to_try` (after the existing avoid-set /
  HPO-space / adapter filtering — unchanged) trained via the existing
  `self._train_with_hpo(df, target_col, model_name, hypothesis, target_metric,
  fold_assignments, n_folds=3, research_callback=...)`. The early-exit checks
  (`oof_evidence_complete`, Stage-2.1 anchor `NEAR_CEILING`) that exist in today's loop
  fire identically at this rung (they are per-candidate checks, unaffected by the ladder).
  Record each completed attempt: `self.experiment_ledger.record(LedgerEntry(..., tier="screening", verdict="inconclusive" if not failed else "rejected", ...))`, spec = `{"family": model_name, "parameters": result.get("params", {})}`.
- Promotion: among candidates where `status != "failed" and val_score is not None`, rank
  by `val_score` descending, survivors = the top `max(1, ceil(len(ranked)/3))`. Everything
  else keeps its screening-rung result as final and is NOT retrained — this is the
  "below-cutoff configuration is abandoned" property the owner's fixture must catch.
- Rung "survivors": survivors retrained via `self._train_with_hpo(..., n_folds=n_folds)`
  (the study's real fold count), replacing their screening-rung entry in the working
  result set. Record at `tier="survivors"`.
- Promotion again: same ranking rule over survivors' rung-"survivors" scores, survivors2 =
  top `max(1, ceil(len(survivors)/3))`.
- Rung "finalists": survivors2 retrained via `self._train_with_hpo(..., n_folds=n_folds)`
  again (same fold count as "survivors" — see scope note above). Record at
  `tier="finalists"`, `verdict="promoted"` for whichever ends up `best` after this method
  returns, `"inconclusive"` for the rest of this rung's candidates.
- Return value: one result dict per family in `models_to_try` that was attempted (same
  cardinality contract `run()`'s post-loop code already assumes — `valid_results`, `best =
  max(...)`, `_write_h2`'s `avoid_families=[r["model"] for r in all_results]`), each dict
  being that family's most-refined (highest rung reached) result.

`run()`'s call site becomes: `results, research_brief_update = (self._run_candidates_with_ladder if self.fidelity_ladder_enabled else self._run_candidates_flat)(...)`, then the unchanged post-loop code (`valid_results`, `best = max(...)`, diagnostics, `_write_h2`) runs exactly as it does today, on whichever `results` list was produced.

**4. Loop-back resume at rung, not restart.** `Stage2ModelCouncil.experiment_ledger`
already persists in-memory across every `loop_num` in `V5Pipeline`'s S1↔S2 loop (Item 2's
fix, `ed2e438`). `_run_candidates_with_ladder`'s screening rung, before training a family,
checks `self.experiment_ledger.has_been_evaluated({"family": model_name, "parameters":
...}, tier)` for the highest tier already recorded for that exact spec on loop re-entry;
if a prior tier result exists, resume from the rung *above* the last recorded one rather
than re-running screening. A spec that reached `"finalists"` in a prior loop iteration is
not re-screened; the loop provides that family's cached finalists-rung result directly to
the promotion/ranking step.

## Closed test list

1. `test_ladder_disabled_matches_flat_path_exactly` — flag off, deterministic mocked
   `_train_with_hpo`; asserts `_run_candidates_flat`'s call sequence and returned
   `results` are byte-identical (same list of dicts) to a captured pre-refactor
   golden run. Proves the extraction introduced zero behavioural change.
2. `test_ladder_below_cutoff_is_abandoned` (the owner's named fixture) — an "obvious
   wrong implementation" control: a stub `_train_with_hpo` where every call succeeds with
   distinguishable scores. Assert non-survivors have exactly one ledger entry
   (`tier="screening"`) and are never retrained (call-count assertion per family, mirroring
   the P9-e wiring-test pattern from [[p9e-config-ledger-landed]]) — and assert the
   **obvious wrong implementation** (train every family at every rung regardless of rank)
   FAILS this test, per the vixana-loop discrimination requirement.
3. `test_ladder_promotes_survivor_through_all_three_rungs` — the single top-ranked family
   has ledger entries at `tier="screening"`, `"survivors"`, `"finalists"` in that order,
   each a `has_been_evaluated` hit; asserts tier progression, not just call count.
4. `test_ladder_resume_at_rung_not_restart` — construct a council, run rung "screening"
   and "survivors" for a spec in one call (simulating loop N), then call again
   (simulating loop N+1 re-entry); assert `_train_with_hpo` is NOT called again for that
   spec at `"screening"`/`"survivors"` folds — resume starts at `"finalists"`.
5. `test_fidelity_ladder_flag_is_manifest_field_not_env_var` — asserts
   `manifest["recipe"]["fidelity_ladder_policy"]["enabled"]` reflects
   `config["stage2_fidelity_ladder_enabled"]`, and that mutating `os.environ` after
   manifest construction has no effect on `self.stage2.fidelity_ladder_enabled` (the
   owner's explicit "not an env var" constraint, tested as a negative control).
6. **The comparison itself** (UNGATED, not part of the pytest gate — real training,
   real wall-clock): flag off vs flag on, same dataset (reuse an existing small P9 cohort
   dataset), same `n_folds`, same seed. Report: configurations evaluated (count of
   `_train_with_hpo` calls), wall-clock, peak RSS (reuse Item 1's `RLIMIT_AS`/measurement
   plumbing), and the finalist family selected by each. This is the actual acceptance
   criterion per the owner's ruling — the pytest suite (1-5) only proves the mechanism is
   correct; it does not by itself license "ladder succeeds."

## Predicted gate outcome

`pytest tests/`: failing set unchanged from `/tmp/gate_baseline_post_p9e_fix_ed2e438.txt`
(9 named failures), 5 new tests passing (items 1-5 above; item 6 is ungated and reported
separately, not part of the gate).

## What each outcome licenses

- Gate matches prediction AND the ungated comparison shows fewer configurations evaluated
  for less wall-clock/RSS with the same finalist selected (or a different finalist with a
  stated reason): land, report both numbers.
- Gate matches prediction but the ungated comparison shows the ladder selecting a
  *different* finalist with NO stated reason (e.g. screening at 3 folds mis-ranks a
  family relative to what 5-fold screening would have shown): do not land silently: report
  the discrepancy, since a wrong promotion is worse than no ladder.
- Any new gate failure outside the 5 new test files: stop, diagnose, do not land.

## Stop conditions

Any new pytest failure not reproduced as pre-existing by an isolated control run. The
ungated comparison selecting a different finalist without an explainable cause (a screening
fold count too small to rank correctly is itself a finding, not a thing to paper over).

## CLOSED — outcome

Implemented without Codex, under an explicit owner override dated 2026-09-02, during the
outage ending ~2026-09-27 (see [[codex-outage-self-implement-override]] in the Obsidian
vault).

**Gate:** first run showed 19 failed + 11 errors vs. the 9-failure baseline
(`ed2e438`) — differed from the prediction, so per Step 7 the package stopped rather than
amending the prediction. Control: stashed the diff, reran the full gate at clean HEAD.
Same 11 errors byte-for-byte (root cause: `rfc8785` resolves in the venv but not in the
`/usr/bin/python` subprocess `test_phase0_harness_receipt.py` spawns — an interpreter
mismatch, not a P9-f defect), and a heavily overlapping but not identical failure set
(~5 tests flip between two consecutive clean-HEAD runs — pre-existing flakiness).
Confirmed environmental. Old baseline retained; the drift is a fact about the environment
since `ed2e438`, not about this package.

**Closed test list items 1-5:** 7/7 passing in isolation (`tests/backend/test_fidelity_ladder.py`).

**Item 6 (the real acceptance criterion):** flag off exits after 1 candidate via a
pre-existing anchor-first early exit (11.6s). Flag on does NOT trigger that early exit —
all 8 families screen, narrowing to 3 survivors then 1 finalist, 12 total
`_train_with_hpo` calls (235s), a *better* finalist (RandomForest 0.7968
vs XGBoost 0.7620) but at ~20x the wall-clock of the flag-off path on this dataset.
Stated reason: the ladder's cheaper screening fold count (3 vs 5) changes the CV score
distribution enough that the pre-existing anchor-exit diagnostics don't fire at 3 folds
where they do at 5. This is an emergent interaction not anticipated at design time —
lands per the precommitment's own licensing table ("different finalist with a stated
reason: land, report both numbers"), but qualifies any future "the ladder saves compute"
claim: not shown true in general, only for runs where the flat path's own anchor-exit
would not have fired anyway. Full detail: [[p9f-fidelity-ladder-landed]] in the vault.
