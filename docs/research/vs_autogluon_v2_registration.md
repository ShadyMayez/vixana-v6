# vs_autogluon_v2: sealed fresh benchmark for the paper (registration)

RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED. Registered 2026-11-10, **before the draw**, before any G-next/CPU-next code
or cell exists. Required by compressed_cycle_plan §5.3 and §7.3-7.4. Code: `tools/research/vs_ag_v2.py`.

## 1. Owner decision (Q1)

Owner, 2026-11-10: **"30 tasks, ≤100k rows"**.

Consequences, stated in any paper that uses this set:
- **No large-table claim.** No table has more than 100,000 rows.
- The memory guard is not tested on fresh data.
- 43429-type losses (large regression tables where AutoGluon's multi-layer stacking leads) are not examined.

## 2. Draw

| Stratum | Rows | Tasks (binary / multiclass / regression) | Split | Budget |
|---|---|---|---|---|
| S | 100–999 | 10 (4 / 3 / 3) | seeded 5-fold, folds 0–2 | 300 s |
| M | 1,000–9,999 | 10 (4 / 3 / 3) | seeded 10-fold, folds 0–2 | 300 s |
| L | 10,000–100,000 | 10 (4 / 3 / 3) | seeded 10-fold, folds 0–2 | 300 s |

- **Seed 20261111.** It differs from every earlier seed (v1 20261104, gen sets 20261105-07, final_eval order
  20261105, cycle order 20261110).
- **Size, class and target rules: those of vs_autogluon_v1**:
  - 2–500 features and at most 20M cells;
  - 2–30 classes, at least 20 rows in the smallest class;
  - a regression target is numeric with more than 20 distinct values;
  - a single default target and a parquet file;
  - one table per name family, one per rows × features shape;
  - no benchmark subsamples and no `test` names.
- **Metrics:** ROC AUC (binary, minority class positive), log loss (multiclass), MAE (regression).
- The draw takes the stratum/type pools in a fixed order (S, M, L; binary, multiclass, regression). Each pool is
  sorted by OpenML id and permuted by one seeded generator. Candidates are taken in that order until the quota is
  filled.

**Unseen.** A table is excluded if it appears in any of the following, by OpenML id, by normalised-name containment
or by name family:
- (a) `gpu_unseen.used()`: dev suite, corpora, AMLB, beyondarena;
- (b) any `did` anywhere in any `docs/research/*.json`: every manifest, result, rejected draw and the reserve;
- (c) any `artifacts/research_runs/*/dev_<did>`: anything ever run;
- (d) any dataset in the local OpenML cache: anything ever downloaded, run or not.

The dry run before the draw found 585 ids and 515 names from those 4 sources: 193 from `used()`, 343 more from
the JSON files, 12 from the run folders and 37 from the cache.

**Copy audit.** Every candidate that passes the target check is audited against all 394 cached reference tables
with the registered two-tier check (`gen_suite.audit`). The checks are:
- same name;
- same shape and target;
- shared named columns;
- same creator or source;
- similar name;
- equal row count.

**Any flag, COPY or REVIEW, drops the candidate**, and the next one in the same seeded order replaces it. No
manual ruling happens between the draw and the seal, so the draw is fully mechanical.

**Sequence.**
1. Commit this registration and the code.
2. Run the draw, with nothing else running on the machine: no counted cell, no download and no audit beside it.
3. Record the manifest sha256 in §6.
4. Commit, then send the sha to the reviewer.

The manifest is never rewritten. A defect found later is recorded as an amendment that names the table. It is
never re-drawn after any result is seen.

## 3. Systems

**Vixana.** Only a line that passed the compressed cycle (§3 rule, per line: +1% median and 10/14 wins against its
own frozen arm, plus the time rule) is run:
- G-next on the GPU lane;
- CPU-next on the CPU.

If neither line passes, this set stays **sealed and unopened**: no cell runs, and the project closes on the final
evaluation result.

**AutoGluon 1.6.3, raw-strings arms** (Amendment 4: primary, fixed in advance, never the better arm per task):
- `best_quality`, CPU, `dynamic_stacking=False`;
- `extreme_quality`, GPU, `num_gpus=1`, `dynamic_stacking=False`.

The frozen Vixana arms are not run. They are not needed for the claim, and the owner set a short timeline.

## 4. Regime

These are the final evaluation's rules, unchanged unless listed here:
- **Run setup:** serial, one cell at a time, 2 CPUs per run, 1,800 s hard wall.
- **Memory cap:** 6 GiB in S and M, 8 GiB in L.
- **Gates and validity:** the gates at every cell start, the validity rules, Amendments 4-7 and items 8-19 (disk,
  machine-limited classification, own-skip at cap, overlap).
- **Cell order:** a seeded order per task and fold over the arms that run, with seed 20261111.
- **Time rule:** for Vixana, max wall ≤ 1.2 × budget and median ≤ 1.05 × budget. A cell over 1.2 × counts as a
  loss.
- **Kill records:** every cell records the cgroup `memory.events` (oom and oom_kill) and `memory.peak` at scope stop
  (reviewer note on XL), so a kill is established, not inferred.

## 5. Gates and claim wording

**Per task:** the mean over its 3 folds. A failed run takes the other system's score worsened by 10% and counts as
a failure.

**Per-pair rule, for each stratum S, M and L:** Vixana wins more tasks than AutoGluon, and the median relative
difference is positive.

A stratum is **not decidable** for a pair if more than 2 of its 10 tasks are machine-limited for that pair. A
machine-limited task is excluded from the pair, with the reason reported.

**"Vixana <line> beats AutoGluon 1.6.3 <preset> on tables up to 100k rows"** requires all of the following:
- every stratum passes the per-pair rule, and none is undecidable;
- the overall Wilcoxon p < 0.05 on the non-limited, non-tied pairs, with n reported.

For `extreme_quality`, it additionally requires the per-pair rule on the tasks extreme completed, with **at least 8
completed tasks**.

**Wording, filled in from results only:** "On 30 OpenML tables never used in Vixana's development (100 to 100,000
rows), at a 300 s budget with 2 CPUs and a 4 GB GPU, Vixana <line> won W, lost L and tied T against AutoGluon 1.6.3
<preset> (median relative difference X%, Wilcoxon p = P, n = N)."

**Statements required next to any claim:**
- There is no large-table claim (§1).
- The new versions were built after the reserve and its loss review were seen (plan §5.7c).
- The setup is one laptop. AutoGluon extreme is designed for large GPUs.
- AutoGluon's default portfolio was meta-learned on OpenML datasets. Whether any drawn table was among them was not
  checked. That could favour AutoGluon, never Vixana.
- 10 tasks per stratum gives low power. A failed stratum is reported as a failure, not as noise.

**One shot.** Every loss gets a case study for a later cycle, never for this claim.

## 6. Seal record

**Draw 1.** It ran from 2026-11-10 07:57:26 to 09:52:24 EET in the `vixana-v2-draw` systemd unit, with nothing else
running. Its log is `artifacts/research_runs/vs_autogluon_v2_draw/draw.log`.

- **Manifest** `docs/research/vs_autogluon_v2.json`, **sha256
  `2ee6376c7a237e1beb43bcdcf8eeb182b88811dd29c3f728600873227341ec31`**.
- **Listing:** 7,121 active OpenML datasets, of which 594 eligible families.
- **Excluded:**
  - 2,763 seen by id or name;
  - 26 seen by family;
  - 2,479 by size;
  - 120 by classes;
  - 36 as subsamples or tests;
  - 1,103 as family or shape duplicates.
- **Pools by stratum** (binary / multiclass / regression):
  - S: 55 / 10 / 185;
  - M: 10 / 8 / 171;
  - L: 2 / 4 / 149.
- **Drawn: 23 tasks.** S: 10 (4 / 3 / 3), M: 6 (2 / 1 / 3), L: 7 (1 / 3 / 3).
- **Rejections:** 158 drawn candidates. Of these, 28 failed the copy audit. The rest had no parquet or single
  target, or failed the target check.
- **Shortfall: 7 classification slots.** M binary is short by 2, M multiclass by 2 and L binary by 3. The pools
  were exhausted after the copy audit, because earlier Vixana studies consumed most unseen mid-size and large
  classification tables on OpenML.

The manifest is not rewritten. Any fill is a separate, registered supplement (Amendment 1, §7).
