# v2_fair_v1 amendment kumo_v1: rerun the failed Kumo-Tabular-alone cells with a working memory step-down

Status: registered before any counted cell of this amendment. Owner: agreed 2026-12-04 ("kumo_only rerun amendment right
after p4"); 2026-12-08 "Run it before D0". Reviewer: see §7.

## 1. Why

In v2_fair_v1, 40 of the 300 Kumo-alone cells produced no valid prediction: `kumo_only` on 45913 and 46026 (10 cells), and
`kumo_only@full` on 40922, 42345, 42821, 43078, 45913 and 46026 (30 cells). 30 were killed at the 8 GiB cell cap
(labelled machine-memory-limited by the harness; failures under v2_fair_v1 §4, as the reviewer recompute and the paper
count them), and 10 failed with an uncaught CUDA error (failures). The paper's
coverage figure (G-final 149 of 150, Kumo alone 140 and 120) and the G-final-against-Kumo pairs rest partly on these
cells. If they come from a weak harness rather than from Kumo, the comparison favours G-final. This amendment tests that.

## 2. Diagnosis (uncounted profile, 2026-12-08; training features only, nothing scored)

Table 46026, fold 0, `kumo_only`, 8 GiB cap, the v2_fair_v1 code:
- context 8,000 rows, 20 classes: GPU out of memory on the 4 GB card; the step-down catches it and halves to 4,000;
- the failed attempt's GPU memory is not released (the exception still holds the model when `empty_cache` runs), so the
  4,000-row attempt runs on a nearly full card, and host memory grows by about 1.6 GB every few seconds
  (1.7 → 7.8 GB) until the cgroup kills the cell at 8 GiB.
The cells that "failed" (42345 and 46026 `@full`) end in `torch/cuda/streams.py`: a CUDA out-of-memory error that is not
a `torch.OutOfMemoryError` is not caught, so the context is never halved.

## 3. The change (tools/research/fm_only.py only; backend/ unchanged, so G-final's code is byte-identical)

Option `fm_stepdown: "process"`, default off (the counted v2_fair_v1 cells are unchanged):
1. each attempt runs in a fresh process, so a failed attempt's GPU and host memory are fully released;
2. every CUDA out-of-memory class (`torch.OutOfMemoryError`, or any error whose message says out of memory) halves the
   context, as the lane's step-down intends;
3. a watchdog reads the cell's anonymous memory (`anon` in the cell cgroup's `memory.stat`, as the D0 sampler reads it)
   every 0.2 s and kills an attempt above 85% of the cell cap, then halves the context. Page cache (model weights, data
   files) is not counted, since the kernel can reclaim it (reviewer §7 item 1). Each attempt's context rows, outcome and
   anon peak are in the cell's notes.
The floor (500 rows), the seeded subsample, the model call, the budget deadline and the first context size are the
lane's, unchanged.

Uncounted checks (no receipts were kept; the counted controls of §4 replace them as evidence): (a) 46026 fold 0 (training features only): 8,000 → GPU out of memory → 4,000 → watchdog → 2,000
done, cell peak 5.95 GiB (was killed at 8 GiB). (b) Equality on two design tables (40984, 4534; not v2 tables): the
prediction with the option on and off differs by exactly 0.0, so a cell that did not fail is unchanged.

## 4. Cells (`tools/research/v2_fair_kumo_run.py`, label `v2_fair_v1_kumo`)

Controls first (reviewer §7 item 2; label `v2_fair_v1_kumo_control`): 10 cells that were valid in v2_fair_v1, 5 per arm,
the first by sha256 of `kumo_v1_control:<did>:<fold>:<arm>`, rerun with the option on. `plan` lists them:
`kumo_only` 42585/0, 965/3, 41972/4, 42090/0, 40601/0; `kumo_only@full` 1498/3, 497/1, 42125/0, 1115/0, 497/2. Each must
reproduce its v2_fair_v1 prediction (`child_output.json`) to a largest absolute difference of at most 1e-6 (0
expected; the uncounted check found 0.0). The result is written to `controls.json`. If any control fails, the runner stops
before the first rerun cell and nothing of this amendment is used.

Exactly the 40 cells of §1, read from the v2_fair_v1 records (`plan` lists them). Same tables, folds, seeds (derived as in
v2_fair_v1), arms, caps (8 GiB, swap off), budget (300 s), wall limit and validity rules. Run one at a time, nothing
heavy beside them, under systemd. The original cells are kept unchanged.

## 5. Analysis (fixed now)

1. Report both: the original v2_fair_v1 results (as published) and the results with the rerun cells in place of the
   failed ones. Neither replaces the other in the paper.
2. Recompute with the reviewer's `fair_recompute.py` rules: G-final against `kumo_only` and `kumo_only@full`
   (complete case and imputation 0/5/10/20%, Holm over the same 21 pairs), and coverage for both Kumo arms.
3. A rerun cell that is still killed or fails is reported as such: "exceeds the cap even with the step-down", never as a
   loss or a win.
4. The context rows of every rerun cell (in its notes) are reported: a cell that succeeds at a halved context is Kumo
   with less context, and the paper says so.
5. The paper's "the AutoML layer adds coverage" claim is restated from the outcome: if the reruns close the coverage
   gap, the claim becomes "a fixed fallback gives the same coverage as a correct step-down", and the paper says so.

## 6. Not in scope

G-final@tb's one machine-memory-limited cell in v2_fair_v1 (45913 fold 2; reviewer §7 item 4: its 46026 fold 0 cell is
valid) is not rerun here: it is G-final's own lane under its own frozen code, and the 11.5 GiB runs (p3) already report
G-final on that table. No other arm is rerun. The paper says that this rerun gives Kumo alone a harness fix that
G-final's own lane does not get.

## 7. Reviewer

Review session local_dcf81214, 2026-12-08, against commit 40f630d: **not yet GO; four changes required.**

Verified: `plan` lists exactly the 40 cells of §1 (10 `kumo_only`, 30 `kumo_only@full`, all at 8 GiB, each with
`fm_stepdown: "process"`), read from the v2_fair_v1 records; the backend tree is 2d1d719d at 29fcac2, b5d9c96 and
40f630d, so G-final's code is unchanged; the runner refuses a dirty tree, a backend change or changes outside
tools/research and docs/research; the option is off by default, so no counted v2_fair_v1 cell changes.

Required:
1. **Watchdog on anonymous memory.** The watchdog reads cgroup `memory.current`, which includes page cache (model
   weights, the dataset files) and the parent's own copy of the data. A kill there halves Kumo's context for memory the
   kernel could reclaim, which handicaps the comparator. Read `anon` from `memory.stat`, as the D0 sampler does, and keep
   85% of the cap; record each attempt's anon peak and context rows in the notes.
2. **Equality controls in the counted run.** The two equality checks and the 46026 check have no receipts
   (`artifacts/research_runs/v2_fair_kumo_diag` holds only empty folders). Add 10 control cells, run first: 5 per arm,
   chosen by sha256 among v2_fair_v1 Kumo cells that were valid, rerun with the option on. Each must reproduce the
   original prediction exactly (largest absolute difference 0, or ≤ 1e-6 if the GPU is not bit-stable, stated now); if
   any does not, the runner stops and nothing of this amendment is used.
3. **§1 wording.** The 30 cap kills are labelled machine-memory-limited by the harness, but under v2_fair_v1 §4 a memory
   kill is a failure of that system, and the reviewer recompute and the paper count them so. Write "labelled
   machine-memory-limited by the harness; failures under §4", not "so excluded".
4. **§6 cells.** G-final@tb has one machine-memory-limited cell in v2_fair_v1: 45913 fold 2. Its 46026 fold 0 cell is
   valid. Correct the list.

Agreed as registered: §5 analysis (both results side by side; recompute with fair_recompute rules, Holm over the same 21
pairs; a rerun cell still killed is reported as such; context rows of every rerun cell; the coverage claim restated from
the outcome). For the paper: the rerun gives Kumo a harness fix that G-final's own lane does not get; say so.

## 8. Response to §7 (2026-12-08)

1. Watchdog on `anon` of `memory.stat`, 85% of the cap; each attempt's context rows, outcome and anon peak in the notes
   (`fm_only.py`, `_cgroup_anon`, `predict_stepdown_process`).
2. Controls added and run first (§4), tolerance 1e-6 stated before any cell; the runner stops on any failure.
3. §1 wording corrected.
4. §6 corrected; the paper note on the asymmetric harness fix added there.

## 9. Reviewer GO

Review session local_dcf81214, 2026-12-08, against commit 68a0921: **GO.** All four §7 items are done. The backend tree is
still 2d1d719d; the watchdog reads `anon` from `memory.stat`; `plan` lists 10 controls (all with an original
`child_output.json` prediction) and the same 40 cells; the runner stops before the first rerun cell if any control
differs by more than 1e-6 or has no prediction. The uncounted 46026 fold 0 log at 68a0921 ends at context 2,000 with anon
peaks of 1.32–1.37 GiB. The controls are small tables, so they test that the first attempt is unchanged, not the
step-down itself; the step-down's effect is what the 40 cells report, with their context rows (§5.4).

## 10. Reviewer recompute of the kumo_v1 results

Review session local_dcf81214, 2026-12-09, from receipts at 0f2114a (label v2_fair_v1_kumo). Scripts and outputs are
`fair_recompute_kumo_v1.py`, `fair_out_kumo_v1.json` and `fair_ranks_kumo_v1.json` in secondary-memory/reviewer_recompute/.

- Controls: 10/10 have a maximum absolute difference of 0.0. Code identity: the backend tree is 2d1d719d, not dirty, and
  0f2114a differs from 68a0921 only in this file.
- Cells: 10 pass (46026, both arms, all folds). Context rows are 2,000 for the lane settings and 3,600 for full context,
  with anon peaks of at most 1.37 GiB. The other 30 cells were killed twice by the cgroup OOM killer (oom_kill 1, peak
  8 GiB). The kill came at the first context for every full-context cell, and at 4,000 rows for 45913 with the lane's
  settings.
- Coverage: the lane settings go from 140 to 145 scored runs and full context from 120 to 125. The full-context
  "error after GPU out-of-memory" class is now empty: 42345 is a memory kill, and 46026 is scored.
- Reporting rule for the 30 cells (§5.3): they are machine-limited because the cgroup killed the attempt before the 0.2 s
  anon watchdog acted, and the registered code does not halve the context after a host kill. They do not show that Kumo
  exceeds the cap at every context size. So the paper must call Kumo's coverage gap a limit of this harness on this
  machine, not of the model.
- Changed conclusion: with the reruns in place, CPU V5.7.1 against Kumo alone with the lane's settings goes from Holm
  p = 0.024 to Holm p = 0.088 (n 29, 7/19/3, median -2.25% [-5.86, -0.05]). It is no longer significant after correction.
  G-final against both Kumo arms still does not pass. CPU V5.7.1 against full context stays significant (Holm 0.0085).
- Not required: kumo_v2. No claim in the paper needs it. If the owner wants it, it needs its own registration, with a
  cgroup kill treated as a halving signal and the same controls.
