# kumo_ft_v1: registration (DRAFT, for the reviewer's review and the owner's approval)

RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED. Written 2026-11-17. **Status: frozen inputs recorded, awaiting the reviewer's sign-off. No training has run. v2's tables
are untouched.**

The plan, its reviews and the owner's answers are in `kumo_ft_v1_plan_DRAFT.md` (revisions 1–5 and §12). This file
fixes what runs, in what order, and what decides.

## 1. Owner decisions (2026-11-17, given directly)

- **Kumo fine-tune first**, before E1.
- **Q1 (b):** research pool, research-only weights.
- **Q2:** the claim rests on fresh_source_v1; v2 is gate B only.
- **Q3:** OpenML benchmark sets stay out of the fine-tuned model's tests.
- **Relayed by the reviewer:** "add whatever raises the chance". Plan §12 adopted that.
- **Open:** Q1b (share-alike) matters only for a later shippable retrain. The scheduling option (§6) is the owner's.

## 2. Frozen inputs

| Item | Value |
|---|---|
| Pool manifest | `docs/research/kumo_ft_v1_pool.json`, sha256 **`3f6e49e60aaabc170551d060fcf64b640c30bd9d6a906a8edb190828b8a5f96c`** (built with the quality filter, §3) |
| Training code | `tools/research/kumo_ft_train.py` and `tools/research/kumo_ft_pool.py` at commit **`4d2828633ca12c8574fe4da0fc4ea7ee05de4a0e`**. Training runs from a clean checkout of this commit (a detached worktree, as budget_fill_v1), so later edits cannot change it. |
| Base weights | `small/classifier.pt` sha256 `1ff91f484e19021aaf7d9eff6cc07e6d95a60b4aaad473e83e2ab2c3bfd2b617`; `small/regressor.pt` sha256 `fc672f536501d64356036050ac2acea7e46927f7b9ad38366abe048f88e7d423` |
| Library | structured-data-models (sdm) 0.2.1, torch 2.13.0+cu126, GTX 1650 4 GB |

## 3. Pool (from the frozen manifest)

Candidates, licence classes, rules, copy guard, row-hash guard, dedup and the three-way family split are as plan §2–§3.
In addition, the quality filter of plan §12 drops:
- near-constant targets;
- tables a quick 3-fold LightGBM solves at balanced accuracy or R² ≥ 0.995.

| Part | Tables |
|---|---|
| train | 242 (90 binary / 61 multiclass / 91 regression; by rows: 56 under 1k / 64 at 1–4k / 31 at 4–8k / 91 at 8k or more) |
| validation-select | 46 (18 / 15 / 13; **15 with 8k rows or more**, at least 8 required) |
| gate-A holdout | 20 (8 / 6 / 6; rows 310–73,558; **18 with 1k or more, 10 with 4k or more**; the reviewer required at least 12 and at least 5) |

- **Pool:** 308 tables.
- **Licences:** public_default 220, cc_by 45, cc0_pd 37, cc_by_sa 3, dbcl 2, odbl_sa 1. Shippable without share-alike: 84.
- **Dropped (177),** among them:
  - the copy guard: 1 (43079 against v2 test 43078);
  - the quality filter: 24 (16 trivial or leaky, 8 near-constant targets).

**Training excludes classification tables with more than 10 classes.** Kumo runs 8 ECOC passes per step for them,
which does not fit 4 GB with gradients (measured in the smoke run). They stay in validation.

## 4. Training (per head: classification, regression)

**Command:**
```
artifacts/venvs/gpu/bin/python -m tools.research.kumo_ft_train --task <head> --steps 20000
```

| Setting | Value |
|---|---|
| Optimiser | AdamW, lr 1e-5 |
| Schedule | 500-step warm-up, cosine decay |
| Regularisation | grad clip 1.0; L2-SP 1e-3 (mean squared distance to the original weights) |
| Precision | fp16 autocast with GradScaler |
| Episodes | tables drawn ∝ √rows; context + query 256–2,048 rows (log-uniform), capped at rows × columns ≤ 40,960; query 25%; random feature order; column dropout p ~ U(0, 0.3) |
| Recipe | NVIDIA's training recipe (`ShuffleCategories(shift)`, `Standardize`, `Identity` output), one estimator per step |
| Losses | classification: cross-entropy; regression: pinball over 999 levels plus 1.0 × the \|q500\| term, divided by the episode's target standard deviation |
| Validation | every 1,000 steps on validation-select at 1k / 4k / 8k context, 512 query rows, 4 estimators, seeded (repeats exactly, checked); metric: log loss or MAE of q500 relative to the target's std |
| Checkpoint | the best median relative gain over the original at the **largest context that has tables** (8k) |
| WiSE-FT | α ∈ {0, 0.25, 0.5, 0.75, 1}; α = 0 keeps the original |

Seed 20261118; steps 20,000 per head, about 6 h each at about 1.1 s per step, plus validation.

**Smoke runs (2026-11-17, 50 steps, 3 + 3 tables):**
- classification: peak 3.03 GiB, 0 failures;
- regression: peak 2.73 GiB, 0 failures, normalised loss about 0.4–0.5.

These are run checks only, not evidence of gain.

## 5. Decisions

**Model level (validation-select), per head.**
- **Stop** if the chosen checkpoint's (after WiSE-FT) 8k-context median relative gain is ≤ 0, or if α = 0 is chosen.
- **Stop** if the gain is positive only at 1k context and not at 4k or 8k.
- Model-level results are reported separately from the gates (plan §12, item 8).

**Noise floor.** The original G-final runs on 5 validation-select tables, twice each, at 300 s. Per-metric floors =
the largest |run 2 − run 1| relative difference. They are recorded here before gate A.

**Gate A** (gate-A holdout, 20 tables, fold 0, 300 s). G-final with the original small weights against G-final with
the fine-tuned (WiSE-FT) weights, paired and interleaved, on the GPU lane. Keep rule (plan §6):
- non-tied median ≥ +0.5%;
- non-tied wins ≥ 2 × losses;
- no task below −1% beyond the floor (−3% under 1k rows);
- 0 failures;
- the time rule (max ≤ 1.2 × budget, median ≤ 1.05 × budget).

**Gate A fails:** stop. v2 is not opened.

**Gate B** (v2's 30 tables, 29 scored, as v2, 300 s). The same two arms, paired and interleaved, the same rule, read
once, one candidate. It is reported as *"second use of a spent set, pre-specified rule, no training decision used
it"*.

**Claim:** fresh_source_v1, under its own registration.

**The gate runner's code** (G-final reading the fine-tuned checkpoints from a mirror models folder) is committed and
its identity recorded here as an amendment **before the first gate cell**.

## 6. Scheduling (owner to choose)

Training and gates never overlap counted cells (budget_fill_v1). budget_fill_v1's launcher waits for 10.5 GiB of
free memory; none of its cells has run.

- **A:** budget_fill_v1 first (the owner frees memory: Docker/Coolify and AnyDesk need sudo), then training.
- **B:** pause budget_fill_v1's launcher, train both heads (one long night), then resume budget_fill_v1.

## 7. Limitations (stated in any paper that uses this result)

- **Research-only weights.** 237 of the 329 pool tables carry only OpenML's "Public" default. A shippable retrain
  (about 87 tables) is likely weaker and is tested only on fresh_source_v1.
- **No OpenML benchmark tasks** (AMLB, TabArena) can test the fine-tuned model: the pool contains them (owner Q3).
- **v2 is a second use** of a spent set (gate B).
- **Training views are limited.** At most 2,048 rows per step, and classification tables with more than 10 classes
  are not trained on. The 8k-context validation rule covers the context-length shift.
- **One laptop GPU** (GTX 1650 4 GB) and Kumo small only.

## 8. Freeze record (filled before training)

- pool manifest sha;
- code commit;
- base weight sha;
- after training: the trainer's `summary.json` (steps, failures, best step, α, sha256 of best and WiSE weights) and
  `log.jsonl`;
- the weights' sha added to the model-file audit.

## 9. Reviewer sign-off and amendments (2026-11-17)

**Sign-off.** The reviewer signed off on starting training after verifying four things:
- the pool sha;
- that the code at HEAD is byte-identical to 4d28286;
- the base weight shas;
- the full training loop.

**Training started** 2026-11-17 under `systemd-run --user --unit=vixana-kumo-ft-v1`:
- from the detached clean worktree `/home/shady/Vixana-V6-automl/.local-worktrees/kumo-ft-v1` at 4d28286 (clean
  `tools/`, `backend/` and pool file; pool sha checked again at launch);
- classification first, then regression, 20,000 steps each;
- no other GPU job and no counted cell running; budget_fill_v1's launcher is stopped (owner: "Train first"; none of
  its cells had run);
- log at `artifacts/research_runs/kumo_ft_v1_train.log` in that worktree.

**The classification run's data event:**
- 143 training tables; 8 tables with more than 10 classes excluded (6, 184, 201, 307, 1483, 1509, 40499, 46737);
- 33 validation tables, 11 of them with at least 8k + 512 rows.

**Amendments, binding before the first gate cell:**

1. **Input mismatch, a stated limitation.** Training reads raw OpenML columns:
   - numerics as floats;
   - categoricals as codes;
   - object columns with more than 200 levels dropped;
   - no date or text expansion.

   G-final feeds Kumo the Vixana-prepared table:
   - dates expanded;
   - text features;
   - numeric text parsed;
   - the LightGBM-gain column cut.

   §4's "Vixana's prepared table" is corrected to that. The gates test the real inference path, so this is a risk to
   the gain, not to validity.
2. **Heads.**
   - If only one head passes its model-level stop rule, gate A runs the fine-tuned head with the **original** other
     head, and the claim is labelled by head.
   - If neither head passes: stop.
3. **Gate A minimum evidence.** At least 8 of the 20 tasks must be non-tied. Fewer means "undecided", not a pass.
4. **Same loading path for both arms.** Both gate arms load Kumo through the same mirror-folder code path; the
   original arm uses a mirror of the original files. The mirror contents' shas and the gate runner's code identity
   are recorded here before the first gate cell.
5. **Noise floor reporting.** All ten |run 2 − run 1| values are reported with the floors. The max rule stays as
   registered.

**Freeze record at the end of training:**
- `log.jsonl` and `summary.json` of each head are copied to `docs/research/kumo_ft_v1_freeze/`;
- each head's `summary.json` goes to the reviewer before gate A.

## 10. Classification result and amendment 6 (2026-11-18, before any gate cell)

**Classification head: stopped by the registered rule.** Freeze record in `docs/research/kumo_ft_v1_freeze/classification/`
(commit 94f25d4); the reviewer confirmed it from the committed files.
- 20,000 steps; 17 failed steps were skipped.
- Best step 0, gain 0.0; α = 0. The original, best and WiSE weights have the same state sha (`8164bbaa…`).
- The 8k-context gain (11 tables) was negative at all 20 checks. At step 20,000: 8k −0.68%, 4k −1.04%, 1k −0.03%.
- Training loss stayed flat at about 0.42.
- Not retuned, not rerun. Listed in `docs/research/paper_negative_results.md`.

**Regression head (reviewer rulings, stated before its result):**
1. Selection at 8k rests on **4 validation tables**, as registered.
2. The model-level stop rule is applied literally: the 8k gain must be > 0 and α ≠ 0, otherwise the head stops.
3. A model-level pass only earns gate A. It is not evidence of improvement: the 4 tables and a checkpoint picked as
   the best of 20 checks carry a winner's curse. This is stated in the freeze record and in the paper.
4. The regression `summary.json` goes to the reviewer with:
   - the per-table 8k gains of the 4 tables;
   - the 1k and 4k gains;
   - the number of checks with an 8k gain > 0.

**Amendment 6: gate A for a regression-only head.**
- Under amendment 2 the original classification head stays.
- Gate A is scored on the **regression subset** of the 20 gate-A tables only. The classification tables are
  unchanged by construction and are not counted as ties.
- Amendment 3 (at least 8 non-tied tasks) is evaluated on that subset.
- **The subset has 6 tables** (dids 42730, 43462, 44212, 46131, 46161, 47248). At least 8 non-tied tasks is
  impossible, so **gate A for a regression-only head is "undecided" and is not run.**
- kumo_ft_v1 therefore cannot reach gate A or gate B. Its outcome is the model-level result of each head, reported
  as such.

**Regression head: stopped by the owner (2026-11-18, about 02:10 local).** Owner, directly: "Stop it now".
- **Reason:** amendment 6 made gate A undecidable. The remaining run could only add a model-level entry, and the owner
  chose to free the machine for budget_fill_v1 and release 6.2.0.
- **What it left:** the run had started at about 01:58 and trained about 12 minutes, **fewer than 1,000 steps**.
  - **No validation check was reached.**
  - **There is no model-level regression result**, and no partial gain exists or is reported.
- **Kept** in `docs/research/kumo_ft_v1_freeze/regression/`:
  - the partial `log.jsonl` (data event and baseline only);
  - the sha of `best.pt`, which is the step-0 save of the original weights.
- **kumo_ft_v1 is closed** with no shippable or claimable result.
