# Final evaluation: analysis-time script (registration and disclosures)

RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED. Registered 2026-11-05 ~22:05 EET. 78 of 312 cells were complete at the time,
and **no score had been read**. The check mode reads only cell records, folders, the journal and the sampler.

## Script

- Location: `/home/shady/vixana-engine-work/analysis/final_eval_post.py`, sha256 `e57db0062a2566ee4500e298c1e11fc818bc36e388fb56e8a45434ae8a9d9e20`.
- Helper: `unconfined_windows.py`, sha256 `9c730cda3b7ec7c4ec45ae350622475f6c62f13b528a06eca08774b8caa2bc71`.
- Both stay outside the evaluation worktree while it runs, so no file is added under `tools/`. They move to
  `tools/research/` after the run.
- Modes:
  - `check`: no scores. Item 19, cell windows, overlap flags, library identity.
  - `analyze`: runs `final_eval.analyze(write=False)` three times: (1) item 19 only, which is the headline;
    (2) minus the registered §4 flags; (3) minus the flags including unconfined commands, a disclosure variant.

## What it implements

1. **Item 19, verbatim rule.**
   - Attempts of a dead runner come first: `interrupted_*` folders, plus `invalid_*_attempt*` folders the record
     does not explain. The folder count recurses into nested folders.
   - Then the attempts in the cell_env record.
   - Only the first 2 count.
2. **Overlap sensitivity: §4 of `engine_work_overlap_sensitivity.md` (f4c59351…).**
   - Cell window: the scope epoch suffix to the journal's stop time.
   - Engine CPU: sampler deltas, plus the §2 table. The unconfined scripts of 20:30-20:49 are counted as 20 × 2 s, an
     assumed upper bound because their number was not registered.
   - Flag: engine CPU > 0.05 × wall.
3. **Library identity per arm.** Versions, platform and source sha256 must be identical. Git metadata is reported
   apart.

## Disclosures found while writing it (after the registration)

- **D1: unconfined commands.** Housekeeping and analysis commands by Claude sessions and helper agents ran beside the
  cells, outside any `vixana-engine-*` unit, so the sampler did not see them. Examples: disk cleanup, `du`, backups,
  git commit and push, dataset linking, reviewer checks.
  - They are recovered from every session transcript active since 16:48:59: 276 commands, 407 s of total wall time
    (`unconfined_windows.json`, regenerated at analysis time).
  - Each is counted at up to one full core over its wall window. That overstates them: many were sleeps or waits.
  - Variant (3) excludes cells flagged this way. **Check at 78 cells:** registered flags 1 (23380 f2
    autogluon163gpu@raw, 28.8 s over 314 s); with unconfined commands 6.
- **D2: git metadata.** A commit at ~21:51 (owner-approved, file contents unchanged) changes `git_head` and
  `git_dirty_paths` in the `environment` record of later cells. `git_dirty_paths` had already drifted (183 → 189)
  as new docs were written. Versions, platform and source sha256 stay identical in all 78 cells, per arm.
- **D3: invalid attempt.** 23380 f2 vixana_g1_2@final attempt 1 (scope 1793906242, 21:17) was invalid: swap-out was
  135,598 pages, above the 65,536 limit. It was re-run valid as attempt 2, so item 19 gives valid. The window overlaps
  the registration writing and the helper-agent start. The cause is not established.

From now on, every command beside the evaluation is either in-process or appears in a transcript that variant (3)
reads.

## Correction 1 (reviewer, 11-05 ~22:15, before any score is read)

**Problem.** `final_eval.pair` counts every non-valid fold as memory-limited. So in variants (2) and (3), overlap
exclusions would have been reported as "memory_limited" and could have flipped `xl_not_decidable`.

**Fix in the post script; final_eval.py is untouched.** The script now wraps `pair`:
- `memory_limited` = folds where either cell is machine-limited under item 19;
- `excluded_for_overlap` = the other excluded folds, its own count per pair;
- `xl_not_decidable` is computed from machine-limited XL tasks only.

The script is now sha256 `fd1384bc891d58a9260d82666e9f201e6dff5fc882cd764576f3f16da77837f6`, and the check output is unchanged.

**D3, completed.** Activity overlapping attempt 1 of 23380 f2 G (21:17:22-~21:21):
- my registration writing and the in-process helper agent's start;
- the reviewer session's research and review agents (about 20:50-21:16, file reads and greps; just before or at the
  start of the window);
- gvfsd-metadata at 1.37 GB RSS.

The 653 MB AppImage copy had already been deleted, at ~21:11. The cause is unknown.

**Sampler.** From 22:13 the sampler also logs system MemAvailable and pswpout every 15 s, as unit `_system`. This is
logging only, outside final_eval.

**Worktree rule (D2).** No checkout, branch switch, stash, pull or merge in the evaluation worktree until the run
ends. Commits are allowed, and each is logged.

## Correction 2 (reviewer ruling, option A, 11-06 ~13:40; registered before any XL score is read)

**Problem.** `final_eval.AG_SKIP` also matches AutoGluon 1.6.3's warning-only line, "Warning: Potentially not
enough memory to safely train model. Estimated …", after which the model trains (`abstract_model.py`:3239). A
memory skip is only the NotEnoughMemoryError branch (:3226), "Warning: Not enough memory to safely train model.
Estimated to require X GB out of Y GB available memory".

**Effect.** XL 46654 f0 autogluon163@raw was recorded as machine-memory-limited and re-run. Both attempts had only
warning lines (5 and 8) and 0 real skips.

**Fix in the post script (sha256 `d6e831192f0491f8259fe2130ed931b51f24fc4fe42b36723c19f94da79c7932`); `final_eval.py` and the runner are unchanged.**
- Each AutoGluon attempt is re-classified from its own log: limited if a real-skip line has available < cap
  (6 GiB reserve, 12 GiB XL), or under the unchanged GPU-OOM rule.
- Item 19 then uses the first OK attempt among the first 2, and scores it from that attempt's own receipt. For
  46654 f0 that is attempt 1, in `invalid_dev_46654_fold0_autogluon163@raw_attempt1`.
- A later attempt is recorded, not used.
- The XL > 2/10 stop rule is computed after the correction. Wasted re-run time is reported.

**Check (score-free, 255 cells):**
- Reserve unchanged: 168 AutoGluon cells. 18 attempts had real skips, all at available ≥ the 6 GiB cap, so they are
  AutoGluon's own decision. 0 warning-only. **0 limited, as before.**
- XL: the 1 limited cell is re-classified valid (item 19 sequence [T, T], attempt 1 used). XL limited tasks after
  correction: none. Wasted re-run: 1,843.5 s.
- Registered overlap flags are now 2. The new one is XL 46654 f0 autogluon163, which overlaps the registered engine
  units `vixana-engine-analysis-reserve` and `vixana-engine-reserve-noise` (11:32-11:41).

**Wording until the analysis runs:** any XL machine-limited count in the runner's own records reads "pending
re-classification".

## Correction 3 (reviewer, 11-06 13:21 by `date`; registered before any XL score is read)

**Rule.** AutoGluon skips a model when required > 90% of available. A real skip makes a cell machine-limited only if
available < cap **and** required ≤ 0.9 × cap. Skips with required > 0.9 × cap are listed as "AutoGluon's own skip at
the registered cap": the model would be absent on the reference machine too, so these do not limit the cell. Script
sha256 `2e90acf1ff1b520b67b31157d8e0b7fdac7ada759ae3045a5ec7181458acba98`.

**Score-free check (256 cells; unit `vixana-engine-check-c3`, logged):**
- Reserve unchanged: 0 limited. 30 real-skip lines are own-skips at the cap.
- XL 46654 f0 autogluon163gpu@raw stays limited. TabDPT-Turbo (228.7 GB) is an own-skip, but PrepLightGBM
  (7.35-7.43 GB) and RealMLP_r9 (8.7-8.8 GB) are ≤ 10.8 GB at available < 12 GiB, so those skips are machine-caused.

**S/M/L item-15 figures under this rule (post-hoc disclosure only; the S/M/L gates are unchanged):**

| Stage | Arm | Before | After |
|---|---|---|---|
| L | extreme | 24 | **9** (15 cells had only own-skips at the 8 GiB cap) |
| L | best | 1 | 1 |
| M | extreme | 0 limited (9 skips at or above the cap) | 0 |
| S, and M best | | 0 | 0 |

## Correction 4 (reviewer, 11-07 21:31 by `date`; conservative direction)

**Problem.** Amendment 7 item 6 makes "not decidable at > 2/10 machine-limited XL tasks" part of the XL rule.
`final_eval.analyze` reported the XL rule on decidable tasks only (PASS) and let `one_regime` pass on it.

**Fix.** `_xl_stop_rule` in the post script (sha256 `08a2343a80a8db3915f0d3f752bad53169064840d1a7f1659fc5beb3063b5c4e`). Wherever the pair's stop rule fires:
- XL is relabelled **NOT DECIDABLE** in the per-pair rule, the stage gates and `one_regime`;
- `one_regime` is not established;
- the reserve+XL Wilcoxon is kept as descriptive only.

Results file `vs_autogluon_v1_final_results_post.json`, sha256 `cbc9c7fd4ce807d4b78455854043ab54689428f285b48b307bade751a26bfd8a`.
