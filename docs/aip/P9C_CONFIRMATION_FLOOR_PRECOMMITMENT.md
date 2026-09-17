# P9-c — per-dataset confirmation floors, and the harness's dead fallback path

**Written before any floor is computed, before any code changes, before any run.**

## Derivation (owner-directed): is INCONCLUSIVE a property of the data?

No. Confirmed from bytes, not assumed.

`bank-marketing.p9_v5_fold_0/benchmark_manifest.json` → `governance_thresholds.criterion_ref`
is **`null`**. Traced the consumer (`v5_pipeline.py:1435-1443`): when `criterion_ref` is `None`,
`criterion = None` is handed to `evaluate_confirmation`, which is B-1's exact signature —
`CONFIRMATION_UNCOMPUTABLE`, "no criterion registered". `backend/accuracy/confirmation_freeze.py`
already names this precisely: *"Without a criterion_ref, confirmation returns INCONCLUSIVE... B-1
must close first."*

Root cause: `p9_pipeline_benchmark_harness.py`'s `_default_pipeline_factory` never sets
`config["confirmation_criterion"]` — it only sets `decline_terminal_audit`. B-1's fix
(`dbe036e`) built the producer (`backend/governance/operator_criterion.py`), but only
`run_v5_production.py` wires it, gated behind a manual `--criterion` flag never used by P9.
**The P9 harness was built without ever registering a criterion — this is what B-1 predicted
would happen to any caller that skipped it.**

## The floor formula (already committed, not re-derived)

From `docs/confirmation_floor_preregistration.md` (bank-marketing's real registration):

```
floor = raw_pre_transform_baseline + MDE(confirmation_partition_size)
MDE(n) = (1.96 + 0.84) * sqrt(0.25 / n)          [worst-case p=.5, single-arm]
raw_pre_transform_baseline = mean accuracy, 3-fold StratifiedKFold CV,
    RandomForestClassifier(n_estimators=50, max_depth=6, random_state=42),
    on the SEARCH partition, raw features (no feature engineering) —
    the exact recipe in `V5Pipeline._run_feasibility_probe` (v5_pipeline.py:943-995).
```

Both inputs are fixed independently of any confirmation score: the probe runs on SEARCH,
confirmation never touches SEARCH; the MDE is a function of partition size alone.

`confirmation_partition_size` is NOT free-standing — it is produced by
`generate_three_way_split(df_raw, target_col, seed=self.config.get("seed", 42) or 42)`
(v5_pipeline.py:395-399), default ratios search=0.64/confirmation=0.16/holdout=0.20, called on
whatever `df_raw` the harness hands to `pipeline.run()` — for P9 that is **one fold's training
rows**, not the full dataset. Bank-marketing's original 0.7473 floor was registered against a
2,781-row production input (`confirmation_n=445`); P9's fold-0 training input is far larger
(~36k rows for bank-marketing at k=5), so the MDE — and therefore the floor — is dataset- **and
harness-context**-specific. Reusing 0.7473 for any P9 dataset, including bank-marketing itself,
would be a floor computed for an input this harness never produces.

**Design: compute the floor per dataset, from that dataset's own fold-0 training input**, by
calling the same `generate_three_way_split` (read-only import, not reimplemented) on fold 0's
`train_raw` to get the real `confirmation_n` and `df_search`, then running the identical RF
probe on `df_search`. One floor per dataset, reused across all its k folds (fold sizes vary by
at most one row under `StratifiedKFold`; immaterial to the MDE).

## The harness's own defect, unconditional on this cause (owner-directed: fix regardless)

`_score_agent_holdout`'s `pipeline_internal_val_score_fallback` path
(`p9_pipeline_benchmark_harness.py:195-212`) is unreachable whenever confirmation is not PASS,
because `V5Pipeline.run()` raises `ConfirmationFailedError` before returning any summary dict
(`v5_pipeline.py:1662-1681` — correct behavior, the terminal-partition prohibition is a working
guard, not a defect). Every existing unit test exercises the fallback through `_FakePipeline`,
which returns a dict and never raises — the real non-PASS path was never proven. A fallback
proved only against a fake that cannot exercise the condition it falls back from is not a
proved fallback.

**Fix: catch `ConfirmationFailedError` around `pipeline.run()` inside the fold loop.** A
non-PASS fold contributes no agent balanced-accuracy score (none was computed — terminal never
ran) but is recorded as first-class data: `{"fold": i, "confirmation_outcome": "INCONCLUSIVE",
"reason_code": ..., "path": "confirmation_not_pass"}`. The dataset-level artifact still reaches
`status: "COMPLETED"`; `paired_comparison` is computed only over PASS folds, and the non-PASS
fraction is a top-level field, not silently absorbed into a smaller-than-stated k.

## Closed test list

1. `derive_confirmation_floor` on a synthetic fixture with a known row count reproduces the
   exact `confirmation_n` `generate_three_way_split` itself would produce (byte-for-byte
   partition size, not re-derived by a separate formula that could drift from it).
2. `build_operator_criterion` generalized to accept `threshold_value`/`evidence_ids`; called
   with no override, it still returns bank-marketing's original 0.7473/evidence tuple —
   `run_v5_production.py`'s existing call site is unchanged in behavior (regression guard).
3. A fake pipeline that raises `ConfirmationFailedError(INCONCLUSIVE, "CONFIRMATION_UNCOMPUTABLE")`
   on fold 1 of 2: `run_measurement` does not propagate the exception, `status == "COMPLETED"`,
   fold 1 appears in a new `agent_first.non_pass_folds` list with its outcome and reason,
   `paired_comparison` is computed only from fold 0, `non_pass_fold_fraction == 0.5` is reported.
4. `run_measurement` wires `config["confirmation_criterion"]` and `config["seed"]` into every
   fold's `V5Pipeline` construction — a fake pipeline factory records the config it received and
   the test asserts `criterion_id` and `seed` are present and identical across folds.
5. Existing 8 P9 harness tests still pass unmodified — no change to their contract.

## Predicted outcome

| observed | licenses |
|---|---|
| all 5 tests pass, gate stays at baseline | land, then derive floors for the 7 binary datasets and relaunch |
| a dataset's derived floor is *below* its trivial (majority-class) floor | STOP that dataset — a floor beneath the trivial floor is not evidence, matching bank-marketing's own stated ordering constraint |
| the relaunched batch still returns INCONCLUSIVE on a dataset with a registered, non-null criterion_ref | that dataset's confirmation genuinely could not beat its own floor, or a different `reason_code` fired (e.g. `CONFIRMATION_CRITERION_INVALID`) — report per-dataset, not a license to loosen the floor |
| the relaunched batch reaches `s_terminal_eval` on any fold | STOP — Trigger 8, `decline_terminal_audit` failed to hold |

## Process fix (secondary, owner-directed)

Prior batch death: PID gone, no traceback, `dmesg` permission-denied (unread surface, named
rather than papered over), `journalctl -k` empty, no new reboot (`uptime -s` unchanged), 10GB
free. Consistent with the process group being signalled when the tracking task was stopped —
stated as probable cause, not confirmed, because one evidence source (`dmesg`) could not be
read. Fix: relaunch under `setsid ... disown`, full detachment from the controlling task. Poll
for the appearance of `summary.json` (the batch's own completion artifact) as the done-signal,
not process absence, which conflates "finished" with "gone for any reason."

## Evidence class

Floor derivation + harness fix: **GATED** (unit tests, `generate_three_way_split` and the RF
probe are pure functions of data already on disk, no network/model calls). The relaunched
batch: **UNGATED**, reported as such.
