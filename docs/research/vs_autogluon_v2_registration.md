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

## 7. Amendment 1: separate fill draw (reviewer, 2026-11-10; registered before the fill draw runs)

Draw 1 left 7 classification slots empty (§6). The reviewer chose option A, with 5 conditions, over option B (keep
23 tasks). Under B, a 6-task M stratum with a 20% stop rule would let one machine-limited task nearly decide the
stratum. A keeps the registered 10/10/10 design and the stop rule the owner already knows.

### 1. Rule

- **One separate fill draw**, `python3.14 -m tools.research.vs_ag_v2 fill`, **regression only, in the short
  strata**: M gets 4 tables, L gets 3.
- **Seed 20261112.** This is a new, independent draw. It is **not** a continuation of draw 1, because draw 1's
  order cannot be replayed exactly: the OpenML listing and the local cache have both changed since.
- **Rules: those of §2**, applied by the same code (`_eligible`, `_check_target`, `gen_suite.audit`, `load_dev`):
  - the same size, class and target rules;
  - **any copy-audit flag, COPY or REVIEW, drops the candidate**.
- **Exclusion: the §2 union, recomputed when the fill runs.** It now also covers the following, since their ids
  are in `docs/research/*.json` and in the cache:
  - the 23 tasks of `vs_autogluon_v2.json`;
  - draw 1's 158 rejected candidates.
- **Splits:** the fill tasks are split with the benchmark's split seed 20261111, the same as the main tasks.
- **Pool sizes:** before drawing, the fill prints and records the regression pool size of M and of L. If either
  pool is smaller than the 171 and 149 seen in draw 1, the record says so.

### 2. Order

1. Commit this amendment text and its sha.
2. Run the fill draw once.
3. Record the fill manifest sha in §8.
4. Commit, then send both shas to the reviewer.

**No redraw for any reason.** If the pool gives fewer than 7 tables, the set keeps what it gave and there is no
second top-up.

### 3. Files

- `vs_autogluon_v2.json` stays byte-identical, sha `2ee6376c…`. The fill code refuses to run otherwise.
- The fill writes `vs_autogluon_v2_fill.json`, which carries its own sha.
- The seal covers both files.
- The analysis reads their union. Every task is labelled `part: "main"` (draw 1) or `part: "fill"`.

The `part` field appears only in the fill file. Draw 1's tasks have no field and are "main" by file.

### 4. Claim wording (replaces §5's)

- **Primary analysis: one pooled test across task types.** The per-task relative difference is unitless.
- The per-stratum gates of §5 are unchanged.
- **Wording:** "On 30 OpenML tasks never used in Vixana's development, 14 classification and 16 regression, with up
  to 100,000 rows, at a 300 s budget with 2 CPUs and a 4 GB GPU, Vixana <line> won W, lost L and tied T against
  AutoGluon 1.6.3 <preset> (median relative difference X%, Wilcoxon p = P, n = N)."
- **Reporting by type:** classification and regression are reported separately, as **descriptive only**. No claim
  is made per type.
- **The paper must state:** "The unseen mid-size and large classification pool on OpenML was exhausted after the
  copy audit. This is why the mix leans to regression."

If the fill falls short, the counts in this wording are the actual ones.

### 5. Stop rule

- The rule stays ">2 of 10 machine-limited per stratum", unchanged.
- If the fill falls short, the rule for the short stratum only is ">20% of the stratum, rounded up". It is written
  into §8 before any cell runs.

### 6. Known price of this choice

M becomes 7 regression tasks out of 10, and L becomes 6 out of 10.

That puts the MAE side, where the 43429-type losses were, at the centre of the result. This is the honest weak
spot, which suits a test. The choice was made as a design choice before any score was read. It was not made by
which arm it favours.

## 8. Fill seal record

**Fill draw.** It ran once, from 2026-11-10 09:55:02 to 10:08:14 EET, in the `vixana-v2-fill` systemd unit, with
nothing else running. Its log is `artifacts/research_runs/vs_autogluon_v2_draw/fill.log`. Draw 1's manifest was
checked byte-identical before the fill started.

- **Fill manifest** `docs/research/vs_autogluon_v2_fill.json`, **sha256
  `19e6ccf9bd23ce1436909c7470f3e9a91c7b1995dad5654169061dc3c5a177f2`**.
- **Draw 1 manifest** unchanged, sha256 `2ee6376c7a237e1beb43bcdcf8eeb182b88811dd29c3f728600873227341ec31`.
- **Regression pools: M 95, L 101.** These are smaller than draw 1's 171 and 149. The exclusion grew from 585 to
  766 ids, because it now covers draw 1's 23 tasks and 158 rejected candidates. The extra exclusions also remove
  name families, and families seen rose from 26 to 95 excluded. Both pools were still ample.
- **Drawn: 7 of 7, no shortfall.**
  - M: 42367 treasury, 46723 Violent_Crime_by_County_1975_to_2016, 43714 1000-Cameras-Dataset,
    46772 munich-rent-index-1999.
  - L: 42821 NASA_PHM2008, 44311 Job_Profitability, 1199 BNG(echoMonths).
- **Rejections:** 151 drawn candidates.
  - 125 had no parquet or single target;
  - 11 failed the copy audit;
  - 15 had a regression target with 2 to 6 distinct values.

**Sealed set: 30 tasks.**

| Stratum | Binary | Multiclass | Regression |
|---|---|---|---|
| S | 4 | 3 | 3 |
| M | 2 | 1 | 7 |
| L | 1 | 3 | 6 |

That is 14 classification and 16 regression tasks.

- Every stratum has 10 tasks, so the §7.5 fallback stop rule does not apply. The stop rule stays ">2 of 10
  machine-limited per stratum".
- §7.4's wording counts (30; 14 / 16) hold as written.

## 9. Amendment 2: entry gate replaced after the compressed cycle failed (2026-11-11; registered before any stacking-cycle code or result)

**(1) The registered entry condition failed.** §3 runs this set only for a line that passed the compressed cycle
(+1% median and 10/14 wins against its own frozen arm, plus the time rule). Neither line passed
(`compressed_cycle_result.json`, 168 cells, 0 failures):

| Line | Won / lost / tied | Median gain | Time rule |
|---|---|---|---|
| G-next vs G-final | 7 / 5 / 2 | +0.002% | pass |
| CPU-next vs V5.7.1 | 7 / 4 / 3 | +0.001% | pass |

Under §3 as written, this set would stay sealed and the project would close on the final-evaluation result. That
record stands: **both lines failed the owner's rule.** Two of 14 reserve tasks (mushroom, cjs) are at the ceiling on
both lines; the +1% rule proved too demanding for incremental levers.

**(2) The owner chose to continue, after the failure was known.** Owner, 2026-11-11, in his words:
- "no you can go on in the accuracy enhancment cycle a little bit more so to make vixana stacking better and also
  to figure out what parts of the engine could be enhanced to be better than the current version and better than
  autoogloun"
- Asked "Use the confirmation-split gate in place of the reserve's +1% / 10-of-14 rule?", he answered: "Yes, use it".

**(3) What is replaced.** The §3 entry condition and the systems it names (G-next, CPU-next) are replaced by:
- **Systems:** at most one frozen new version per line from the stacking cycle (`stacking_cycle_plan.md`), with its
  code identity registered before its confirmation read.
- **Entry gate, per line,** on the `corpus_v1` confirmation split (57 tasks, folds 0–1, 300 s), read once, on the
  frozen combined version against its frozen predecessor:
  - Wilcoxon p < 0.05 on the 57 tasks;
  - median gain ≥ 0 within each task type (binary, multiclass, regression);
  - the time rule (max wall ≤ 1.2 × budget, median ≤ 1.05 × budget; over 1.2 × counts as a failure).
- The confirmation split is **not fresh**: it has been development data since V5.3 (`CONFIRMATION_V5_2.md`,
  `v5_3_preregistration.md`). It is a conservative gate, because the frozen arms were tuned on it. It is not called
  a generality check.
- **Cap:** at most two development rounds on the design split, then one confirmation read, then the owner decides.
- Everything else in §4–§5 (AutoGluon arms, regime, per-pair rule, Wilcoxon, wording) is unchanged.

**(4) The set is still unread.** No cell of this set has run. `artifacts/research_runs` holds only
`vs_autogluon_v2_draw`. The sha256 values are unchanged: draw 1 `2ee6376c…`, fill `19e6ccf9…`.

**(5) Disclosure.** The paper states items 1–4 in full: the failed entry rule, the owner's decision, the replaced gate
and systems, and that the set was unread when they were replaced. The stacking-cycle plan used the sealed set's
**shape counts only** (rows per stratum, task-type mix), never its tasks, names or data.

**Seal record clarification (§6, no rewrite).** `rejected_draws` in `vs_autogluon_v2.json` has 161 entries: the
158 drawn candidates of §6, plus 3 pool-exhaustion markers without a dataset id (M binary "pool had only 2 valid",
M multiclass and L binary "pool had only 1 valid"). Of the 158, 28 failed the copy audit, as §6 says.

**Copy-audit coverage of corpus_v1.** 141 of corpus_v1's 158 records had description and parquet in the local
cache before draw 1 started (and before the fill), so they were among the 394 / 445 copy-audit reference tables.
All 158 corpus_v1 dids are also in the id exclusion (docs json dids).

## 10. Amendment 3: four more AutoML systems (owner, 2026-11-11; registered before any v2 cell)

**Owner's words, 2026-11-11:** "we need to the benchmark to be agenst also the other 5 systems automl that we added in
the app so the benchmark be stronger in the same enviroment for all systems".

**Added systems,** run by the harness runners already used in B0 and the corpus studies (`tools/research/systems.py`),
each in its own venv:
- FLAML **2.8.0** (new venv `flaml280`; owner's choice, see "FLAML version" below): `AutoML(time_budget=300, metric=task metric, n_jobs=2)`, defaults otherwise.
- H2O AutoML 3.46.0.12 (`h2o`): `H2OAutoML(max_runtime_secs=300)`, `nthreads=2`, defaults otherwise.
- LightAutoML 0.4.2 (`lightautoml`): `TabularAutoML(timeout=300, cpu_limit=2)`, AMLB defaults.
- MLJAR 1.3.2 (`mljar`): `AutoML(mode=…, n_jobs=2)`, defaults otherwise; **mode pending, see "MLJAR mode" below**.
With AutoGluon 1.6.3 (best_quality and extreme_quality, §3) these are the five comparator systems of the app.

**Same environment for every system:**
- the same 30 sealed tasks;
- the same seeded splits;
- 300 s budget and 2 CPUs;
- one cell at a time, under the final-evaluation gates (9 GiB memory, disk, power state, GPU free, two attempts);
- a seeded per-task and per-fold arm order;
- the same independent scorer;
- the same failure, machine-limit and time rules as §4–§5.

FLAML, H2O, LightAutoML and MLJAR are CPU systems and get no GPU.

**Source of the list:** the app's comparator registry, `backend/automl/comparison/comparators.py` on the main
checkout: `autogluon163`, `flaml270`, `h2o`, `lightautoml`, `mljar`. "Five systems" is AutoGluon plus these four.

**FLAML version:** PyPI's latest is FLAML 2.8.0 (released 2026-11-06); the harness venv has 2.7.0. The owner was asked
on 11-11 whether to run 2.8.0, in a new venv `flaml280` with 2.7.0 left untouched. **Owner, 11-11: "Yes, use 2.8.0".**
- The benchmark runs FLAML 2.8.0, although the app's registry (`comparators.py`) still lists `flaml270`. The owner
  asked for the latest release of every comparator, and the benchmark is a claim about current systems. The app
  registry is updated separately; the paper names the version run.
- `flaml280` mirrors `flaml270` except for FLAML itself: Python 3.12; lightgbm 4.7.0, xgboost 2.1.4, scikit-learn
  1.9.1, numpy 2.5.4, pandas 3.1.0, scipy 1.18.1 pinned to the 2.7.0 venv's versions (`flaml[automl]` extras), so only
  FLAML differs.
- It is built after stage A of the stacking cycle (nothing runs beside counted cells). It passes item 4's smoke
  before the v2 code identity; if it fails there, 2.7.0 is used and the failure is recorded. The other three are the latest PyPI releases on 11-11: H2O 3.46.0.12,
LightAutoML 0.4.2, MLJAR 1.3.2. AutoGluon 1.6.3 is also the latest.

**Analysis (reviewer (a)):**
- **Primary family:** the two AutoGluon pairs (best_quality, extreme_quality), exactly as registered in §5, with
  their own tests and no correction across the added systems.
- **Secondary family:** the four added pairs per Vixana line, each under §5's per-pair rule and stratum stop rule.
  Their overall Wilcoxon p-values are **Holm-corrected across the 4** per line. A claim against one of them needs
  corrected p < 0.05. Uncorrected and corrected p are both reported.
- **"All five systems":** this statement needs every one of the line's pairs to pass its own rule. A claim that
  requires all pairs needs no further correction.
- **Wording:** one wording lists every pair, wins and losses alike. No system is dropped after results are seen.

**MLJAR mode (reviewer (b)): decided on development data, not by guess.**
- Compete and Perform run at 300 s on ≥ 12 `corpus_v1` design-split tables, fold 0, covering binary, multiclass and
  regression and the S / M / L size bands. They run through the v2 harness path, after rounds 1–2, with the
  machine quiet (about 2 h).
- The mode with more wins is used; a tie goes to Compete (the AMLB convention).
- The choice is registered here before the v2 code identity.

**H2O memory (reviewer (c)):** the runner's default heap is 2,560 MB, sized for 4 GiB cells (`systems.py:1142`). In
v2 the options set `h2o_heap_mb` to about two thirds of the cell cap: **4,096 MB in S and M (6 GiB cap), 5,376 MB in L
(8 GiB cap)**. The JVM is a child of the cell, so the cgroup cap covers it.

**Same environment (reviewer (d)):**
1. **Input form per system,** fixed before v2:

   | System | Nominal columns given as | Reason |
   |---|---|---|
   | Vixana | the bundle's values, with its own prep | as frozen |
   | AutoGluon best / extreme | raw strings (`ag_raw_strings`) | Amendment 4: AutoGluon's own date and text detection |
   | MLJAR | raw strings | its CatBoost fails on unseen NaN categories otherwise (runner note) |
   | LightAutoML | **raw strings (`lama_raw_strings` on)** | to match AutoGluon's primary arm; its reader types columns itself |
   | FLAML | pandas categorical dtype | the runner's form; FLAML's estimators take categories natively |
   | H2O | H2OFrame with the training schema reused for test | the runner's form; H2O types columns itself |
2. **Machine-limited rule for the four:** a cell is machine-limited if the cgroup shows `oom_kill > 0`, or the
   system's own log shows an out-of-memory error. Every other failure is a failure. AutoGluon keeps item 15.
3. **Failures:**
   - Wins by comparator failure are reported apart from wins by score.
   - The extreme rule applies to each added pair: a claim also needs the per-pair rule on the tasks that comparator
     completed, with **≥ 8 completed tasks**.
   - A failure caused by our runner (label mapping, dtype conversion, harness) is a **runner fault**. That task is
     excluded from the pair and reported, never counted as a win.
4. **Smoke before v2:** each added system runs 2 design tables per task type through the exact v2 path at the v2
   caps, before the v2 code identity.
5. **Time:** comparators are not held to the 1.2 × rule, only to the 1,800 s wall. The wording says so, and each
   system's wall-time distribution and share of cells over 1.2 × are reported.
6. **Hardware:** the four run on CPU. The same-hardware pairs are those of the CPU line. G-line pairs against them
   carry the note "Vixana used the GPU; this system ran on CPU".
7. **Environment record:** `pip freeze`, Python version and (for H2O) Java version of every venv, saved before v2.
8. **Odds:** six pairs per line, and "all five systems" needs all of them. The owner's odds estimate states the
   lower joint odds.

**Code timing:** the runner and options changes (LightAutoML flag, H2O heap, machine-limit and runner-fault
classification, the MLJAR mode check) change `tools/`. They are made after rounds 1–2, because a `tools/` change during
a round breaks that round's registered code identity. They go into the v2 code identity.

**Not changed:**
- the task set, splits, budget and strata;
- the Vixana entry gate (Amendment 2);
- the AutoGluon arms.

**Cost:** 4 systems × 30 tasks × 3 folds = 360 more cells, about 33 h serial. The whole v2 run becomes about 2.5–3 days.

**State at registration:**
- No v2 cell has run; `artifacts/research_runs` holds only `vs_autogluon_v2_draw`.
- Sealed manifests unchanged: draw 1 `2ee6376c…`, fill `19e6ccf9…`.

## 11. Amendment 4: v2 runs the frozen finals (owner, 2026-11-11; registered before any v2 cell; reviewer-vetted)

**(1) Why.** Amendment 2 (§9) replaced the §3 systems with "at most one frozen new version per line from the stacking
cycle". The stacking cycle kept nothing (round 1, commit 329f2c1; no round 2 by the registered rule). No new version
exists, so under Amendment 2 as written v2 has no Vixana system.

**(2) Owner's choice, 2026-11-11 (~18:50), in his words.** Asked "Vixana v2 benchmark (sealed, unread, 30 tasks): run
it with the frozen finals (G-final + CPU V5.7.1) against AutoGluon 1.6.3, FLAML 2.8.0, H2O, LightAutoML and MLJAR (~3
days serial), or close now on the final-evaluation result with v2 left sealed?", the owner chose: **"Run v2
(Recommended)"**.

**(3) Systems.** The Vixana systems of v2 are the two final-evaluation versions, unchanged:
- GPU line: **G-final** = `vixana_g1_2@final`;
- CPU line: **V5.7.1**, options key `vixana_core_v5_7_1`.

Both were frozen 2026-11-05 (commit 4863698), before v2 was drawn (2026-11-10). They are the versions evaluated in
`vs_autogluon_v1`.

**(4) The chain of rule changes (all before any v2 cell; no Vixana score on v2 existed at any point).**

| Step | Date | Trigger | Rule | State of v2 |
|---|---|---|---|---|
| §3 original | 2026-11-10 | registered before the draw | run G-next and CPU-next only if each passes the compressed cycle (+1% median, 10/14); frozen arms not run; "If neither line passes, this set stays sealed and unopened … the project closes on the final evaluation result." | drawn, unread |
| Amendment 2 (§9) | 2026-11-11 | compressed cycle failed both lines | confirmation-split gate for at most one new version per line from the stacking cycle | unread |
| Amendment 4 (§11) | 2026-11-11 | stacking cycle kept nothing | the frozen finals run, no entry gate | unread |

Amendment 4 is the **second reversal** of the §3 sentence quoted above. Amendment 2's entry gate (§9 item 3) is not
deleted; it is not applied, because no new version exists.

**(5) What is unchanged.** Task set, splits, strata, budget, caps, regime (§4), per-pair rule, stop rule, Wilcoxon,
AutoGluon arms (§3, §5), the Amendment 3 systems and analysis families (§10), and every §10 pre-v2 item.

**(6) Identity (the v2 code identity must record these and check them).**
- `core_g1_final_freeze.json` sha256 `2e211414460476b9938c12ba82c45ef094be1ae06aca2601036399e8eaeebead`;
- `core_v5_7_1_final_freeze.json` sha256 `d79c3e85075f6b6a8a3969462b038370f22be9bb2c18dbbdf213c35711e13d33`;
- `final_eval_options.json` sha256 `e4c2b50444b721327a0314161202e6a95d4209527eee31bae4eeeb43d5588d66`;
- `backend/automl` tree `265377f63ec53ccfa0f647da5cd98787e63aec0b`, equal to its tree at 4863698 (`git diff 4863698..HEAD -- backend/automl` is empty);
- the options blocks `vixana_g1_2@final` and `vixana_core_v5_7_1` are copied **verbatim** into the v2 options file; the identity includes a diff check.
- `tools/` changed by 19 additive lines in final_eval.py, run_fold.py and systems.py since 11-05 (compressed and stacking cycles); each added line is recorded in the identity. One dev-table cell per finals system runs through the v2 path as a smoke before the v2 identity.

**(7) Line mapping.** G-final pairs with AutoGluon `extreme_quality` (GPU) and `best_quality`; V5.7.1 pairs with
`best_quality` and the CPU comparators. The four added systems are CPU; G-line pairs against them carry the §10 item 6
note ("Vixana used the GPU; this system ran on CPU").

**(8) Statements required next to any claim (added to §5's list; the old "new versions were built after the reserve was seen" sentence is replaced by these):**
- "The Vixana versions are the frozen final-evaluation versions (frozen 2026-11-05, unchanged). v2 was drawn on 2026-11-10 and no cell of it had run when they were chosen."
- "v2 was registered on 2026-11-10 as the test of newly built versions. The compressed cycle (2026-11-10) and the stacking cycle (2026-11-11) both failed their registered rules. The owner then chose to run v2 with the frozen finals. Each change of the entry rule (Amendments 2 and 4) was registered after the preceding failure and before any v2 cell, and no Vixana score on v2 existed at any of those points."
- "The final evaluation concluded that 'Vixana beats AutoGluon 1.6.3' was not established (XL not decidable). v2 is a fresh-table replication of the same two versions, not a test of a new method."
- "Never used in Vixana's development" covers: the exclusion list `used()` ∪ every did in `docs/research/*.json` ∪ `research_runs` development folders ∪ the cache. The pretraining data of the foundation models in G-final (Kumo-Tabular, TabICL in the lane) is not known, so overlap with OpenML tables cannot be excluded.
- The finals ran v1 under Python 3.14.8 and the old kernel and driver. After the Fedora 45 upgrade they are not bit-reproducible (`compressed_cycle_control.json`: scores within 1e-12 on 26 of 28 cells; task 312 G-final 3.5e-4, task 45038 G-final 1.3e-3). v2 uses the same code in the new environment, so v1 per-task numbers will not be reproduced exactly.
- The finals lack the memory-aware guard registered after v1 (46684 and 46697 OOM on XL). v2 has no table above 100k rows, but its L stratum holds tables of 83,943 and 88,588 rows under an 8 GiB cap. A memory failure of a final counts as a failure under §5, never as machine-limited, unless the cgroup shows `oom_kill`; the same rule applies to every comparator.

**(9) One shot, stronger.** v2 is spent by this run. No later version, including anything from a further cycle, may use
v2 as its fresh test. If a final loses a stratum or a pair, the paper reports it in the same wording, with no further run.

**(10) Expectations.** The reserve and v1 numbers do not appear as predictions in the paper. Reserve G +0.57% vs best
(p 0.008) and CPU +0.40% (p 0.11) are contaminated by the loss review; v1 S/M/L margins were inflated by the four-lane
contended regime. The owner's odds estimate uses them with that caveat and a wide band, states that "all five systems"
needs 6 pairs per line to pass, and notes: "the L stratum has 6 tables above 30k rows, and the finals have no stack or
fill there, but the wall time sits close to the limit" (V5.7.1 ran 355.5 s against the 360 s limit on a 50,000-row table
in the stacking cycle).

**(11) State at registration.** No v2 cell has run; the only v2 folder in `artifacts/research_runs` is
`vs_autogluon_v2_draw`. Sealed manifests unchanged: draw 1 `2ee6376c…`, fill `19e6ccf9…`. backend/ tree `2d1d719d…`,
tools/ tree `97578318…`. The sha256 of this file at the Amendment 4 commit is given in the commit message and the log.

### Amendment 4 addendum 1 (reviewer, 2026-11-11; registered before any MLJAR-check result was read and before any v2 cell)

**MLJAR mode counting rule** (§10 "MLJAR mode"). Tables: the 12 corpus_v1 design tables of `v2_run.design_rows()` (smallest
sha256(did) per band; none is in the sealed set). Fold 0 only, 300 s, through the v2 path (`v2_run mljar-check`,
output folder `artifacts/research_runs/vs_autogluon_v2_mljar/`, dev only). Per table, a mode **wins** when its task-metric
score is better by a relative difference above 1e-6; a failed or invalid cell is a loss for that mode; ties go to
Compete. The result file's sha256 is recorded in the log before the options file is regenerated. No cell of the check
had been read when this rule was committed (the unit had started; only its log existed).

**Runner-fault rule (replaces `V2_RUNNER_FRAMES` and the scoring-error clause).** A cell is a runner fault only if
the innermost frame of the child's traceback is in `tools/research/` (our harness: `_ordered`, `_frames`, the `run_*`
wrapper code after the library call returns), never in site-packages. Everything else, including a scoring error on a
system's own delivered predictions, is a failure of that system. The same rule applies to both finals: a scoring error
on a final's predictions is a loss, never an exclusion.

**Runner-fault policy.** A runner fault means: stop, fix the runner, rerun only the faulty cells, keep the original
receipts, and report the count per system. More than 2 fault cells per system and stratum makes that pair undecidable,
as for machine limits. The first runner-fault cell goes to the reviewer before any rerun.

**Kill record.** A missing record (`kill_record_missing`) counts as unknown, never as zero kills; the report lists the
number and the cells. Every machine-limited cell records `memory.peak` and the cap. H2O heap out-of-memory cells are
listed separately. The report gives, per system, the number of cells excluded as machine-limited.

**Analysis before cells.** The v2 analysis script (`docs/research/analysis/v2_analysis.py`) is written and its sha256
registered before any v2 cell; it is dry-run on the smoke and MLJAR dev cells.

### Amendment 4 addendum 2 (2026-11-12; registered before any v2 cell)

- **MLJAR mode: Compete.** The 12-table design check (rule of addendum 1, committed before any cell was read) gave
  6 wins each, so the tie goes to Compete. Result file `docs/research/v2_mljar_mode_check_result.json` sha256
  `673dc00572b2271a44ae7bd85d24b785295fb2cd486b9b4c205a3f52ebc4b71e`. `vs_autogluon_v2_options.json` carries
  `"mljar_mode": "Compete"`.
- **Smoke (item 4):** 22 cells, all PASS and valid (design tables only). The first H2O cell failed (no loopback in the
  network namespace, a runner fault, fixed in 887096c; the failing cell is kept in `quarantine_h2o_no_loopback/`).
- **Kill-record proofs** (`docs/research/v2_classification_proofs.json`): (a) a 600 MB cap on LightAutoML/46955 gives
  `oom_kill` 1, peak 629,145,600 B, classed machine-limited; (b) an injected wrong class label on FLAML/1063 is classed
  a runner fault (innermost frame in tools/research/systems.py). The first run of (a) had no record because systemd's
  default `OOMPolicy=stop` stopped the scope with the recording shell; v2 cells now set `OOMPolicy=continue`. That
  first run is kept in `vs_autogluon_v2_proofs_quarantine_oomrecord_missing_run1/`.
- **Environment record:** `docs/research/v2_env_record/` (pip freeze of every venv, Python, Java 25.0.4.1, machine),
  `SHA256SUMS` sha256 `27a7604292e6021e4e01c7f3b435527e0ad46e9dd8408559eb666ea4fb8c24da`.

### Amendment 4 addendum 3 (reviewer, 2026-11-12; registered before any v2 cell)

1. **Task-level exclusion.** If any fold of a task is machine-limited or a runner fault (after rerun) for a pair, the
   whole task is limited for that pair and counts toward the ">2 of 10" stop rule. No fold is dropped on its own, so a
   final's OOM kill on one fold cannot vanish from its mean.
2. **OOMPolicy=continue is a regime change from v1.** v1 cells ran under systemd's default OOMPolicy=stop (the first
   kill ends the scope). v2 cells set `OOMPolicy=continue`, so the recording shell survives the kill and `memory.events`
   is read. The kernel kills one process; a system may then hang until the 1,800 s wall or fall back to a weaker model.
   This applies to all eight arms equally, and differs from v1 for the finals and AutoGluon. The paper's environment list
   states it. The analysis reports, per system, the cells with `oom_kill` >= 1 and how many still finished with a score.
   Proof (a)'s second run (600 MB cap, 30 s budget) ran **338 s** wall, not 6 s; the worst case for an OOM cell is the
   1,800 s wall, which the cost estimate carries.
3. **The time rule is part of "beats".** `time_rule_pass` of the Vixana line (max wall <= 1.2 x 300 s and median <= 1.05 x
   300 s over all its v2 cells) is required in `beats`. The analysis gives no verdict (`beats` null, `complete` false)
   while any task is unfinished.
4. **Runner-fault originals.** Before a faulty cell is rerun, its `cell_env` record and cell folder are moved to
   `artifacts/research_runs/vs_autogluon_v2_run/runner_fault_originals/` (never deleted), and the analysis lists them
   per system with their paths, so the count survives a rerun replacing the verdict.
5. **Environment notes.** H2O 3.46.0.12 runs on Java 25.0.4.1, newer than the range H2O's documentation lists; its smoke
   cells passed. A JVM startup failure on it is a comparator environment failure, not a runner fault. The owner is told.
   The MLJAR mode rule (Compete, tie-break) was fixed in advance; in the check Perform led on all four binary tables
   (pc4 +3.0%, polish +2.6% AUC) and Compete on 6 of the 8 others. The paper says the mode was not chosen to weaken MLJAR.
   The smoke covered one design table per Vixana arm: a harness check, not evidence about v2.

### Amendment 4 addendum 4: owner's go (2026-11-12; registered before any v2 cell)

The owner saw `docs/research/v2_odds_estimate.md` (commit 0ede604: G-final beats all five systems 10-20%, CPU V5.7.1
4-10%; about 3 days with the machine quiet; counting rules, the L-stratum time risk, the 1,800 s OOM worst case, Java 25
for H2O; the 9 GiB gate stops cells while heavy apps are open) and was asked "Start the v2 run?". Owner, 2026-11-12:
**"Start v2"**, with the choice text "Register the code identity and run all 720 cells now, serial, in a systemd unit. I
will keep Brave and heavy apps closed."
