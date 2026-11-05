# External benchmark beyondarena_v1 — pre-registration (2026-11-01)

RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED. Written before any system ran on these datasets (smoke runs on three
of them with 30–60 s budgets only checked that each system starts and returns predictions; their scores are not
results and are not used).

## Purpose

One clean comparison of the frozen Vixana Core V5.5.1 (`core_v5_5_1_freeze.json`) with the latest versions of
five AutoML systems, on data Vixana never saw during development. Owner decision (2026-11-01): one benchmark,
5-minute budget, not the multi-week AMLB run.

## Data

BeyondArena (Purucker, Tschalzev, Erickson, … Varoquaux, Hutter; arXiv:2606.30410, June 2026; TabArena team),
142 curated datasets, Hugging Face `TabArena/BeyondArena` revision `2ecfe882ccfb814fc27c4de10a64ceefd5d7655c`.
Selection rule (fixed in `beyondarena_v1.json` with the reason for every exclusion):

1. **Unseen:** not in corpus_v1 (OpenML-CC18, OpenML-CTR23, TabArena-v0.1), corpus_fe_v1 or B0 — 60 excluded.
2. **Licence clearly allows research use** (CC BY / BY-SA, CC0, public domain, ODC, MIT, GPL, research-use);
   non-commercial, Kaggle competition rules and missing licences excluded — 33 excluded.
3. **Same size rule as corpus_v1:** 500–200,000 rows, ≤ 1,000 features, ≤ 20 M cells, and files ≤ 100 MB —
   26 excluded.

Result: **23 datasets** — 10 binary, 4 multiclass, 9 regression; 10 IID, 7 grouped, 6 time-ordered. Several have
dates, free text and high-cardinality strings; every system receives the same table (dates as ISO strings).

**Splits:** the benchmark's own first three splits per dataset (repeat 0 folds 0–2, or repeats 0–2 for
time-ordered tasks with one fold per repeat). Grouped and time splits are respected by the outer split only;
each system does its own internal validation.

**Metrics** (the protocol's, as in every earlier comparison): binary ROC AUC with the minority class positive,
multiclass log loss, regression MAE. BeyondArena's official metric is recorded per dataset (mostly RMSE for
regression) but is not the primary metric.

## Systems (all CPU only)

| System | Version | Settings |
|---|---|---|
| Vixana Core | V5.5.1 (frozen) | frozen config; soft limit 1.2 × budget |
| AutoGluon | 1.6.3 | best_quality; dynamic stacking off, sequential fold fitting (as in all corpus_v1 comparisons) |
| FLAML | 2.7.0 | defaults, metric set to the protocol metric |
| H2O AutoML | 3.46.0.12 | defaults, sort metric = protocol metric, JVM 3 GiB |
| LightAutoML | 0.4.2 | TabularAutoML defaults, metric = protocol metric |
| mljar-supervised | 1.3.2 | Compete mode, metric = protocol metric |

Each in its own venv (Python 3.12 for the four new ones; AutoGluon 3.12; Vixana 3.14), recorded in every receipt.

## Resources and budget

300 s framework budget per cell, 2 CPUs, 4 GiB RAM (cgroup, no swap), no network (H2O gets loopback only),
1,800 s hard wall limit. 4 cells run at a time on disjoint CPUs. 23 × 3 × 6 = 414 cells, about 10 hours.
AMLB uses 8 CPUs and 1 h; this is a reduced, fast-AutoML setting and every claim will say so.

## Analysis (fixed now)

- Per dataset, the mean over the three splits. A failed or timed-out cell gets the worst score any system
  recorded on that split and is also reported as a failure count per system.
- Headline: **average rank** of the six systems over the 23 datasets (lower is better), with the
  Friedman test; and pairwise Vixana vs each system: datasets won/lost, median relative difference, Wilcoxon
  signed-rank p-value.
- Broken down by task type (binary / multiclass / regression) and by split regime (IID / grouped / time).
- Mean wall time and failures per system.
- A claim of "best" needs the best average rank; "significantly" needs Wilcoxon p < 0.05 against that system.

## Known limitations

23 datasets from one benchmark; 3 splits; 5-minute budget and 2 CPUs per run; the soft limit lets Vixana run up
to 1.2 × budget (wall times are reported); research result only, no production or Gate 6 claim.

## Amendment 1 (2026-11-01 20:05, after 12 cells, before any H2O score existed)

H2O's first cell (emscad, split 0) was killed by the 4 GiB cgroup (kernel OOM, exit -9): a 3 GiB JVM heap plus
JVM overhead and the Python side exceed 4 GiB. That is an adapter setting, not H2O's behaviour, so the heap is
set to 2,560 MB (about 2/3 of the cell, the usual H2O rule) from the next H2O cell on; the receipt records the
heap used. The failed cell is kept in `beyondarena_v1_quarantine_h2o_oom/` and re-run with the fixed setting in
a fill pass after the four lanes. No other change.

## Amendment 2 (2026-11-01 20:10, still before any H2O score existed)

H2O's second cell (anes_voting_2026, split 0) failed while scoring: H2O typed column `VCF0107` as categorical in
the training frame and as numeric in the separately parsed test frame. The adapter now builds the test frame with
the training frame's column types (AMLB avoids this the same way, by giving both frames one schema); checked on a
case with an all-missing test column. The failed cell moves to the same quarantine folder and is re-run in the
fill pass.

## Amendment 3 (2026-11-01 22:00)

H2O's cell on cardiotocography (split 0) failed after training: the class labels are the strings "1.0" … "10.0",
which H2O re-parses as numbers and turns into levels "1" … "10", so the adapter could not match its probability
columns to the protocol's classes. The adapter now passes classes to H2O as neutral tokens (`k0`, `k1`, … by
protocol class order) and maps the columns back by token; a class absent from a training split gets probability 0.
Checked on synthetic data with float-like labels and one class missing from training (log loss 0.005, accuracy 1.0).
No other system is affected. The failed cell is quarantined and re-run in the fill pass. H2O scores already
recorded on other datasets used the old mapping only where labels survived H2O's parsing unchanged, so they stand.

## Note (2026-11-01 22:45, not an amendment)

mljar timed out on early_learning_predictors split 2 (1,800 s hard wall). Its own files show it finished five
models by 22:10, then started its Golden Features step at 22:11 and wrote nothing more for 26 minutes. mljar's
feature-generation step does not respect its total time limit. This is the system's own behaviour, not the
adapter, so the cell stays as a counted failure (the worst score on that split, as fixed above). The same
dataset's splits 0 and 1 passed in 392 s and 421 s.

## Amendment 4 (2026-11-01 23:20)

mljar's cell on mutual_funds_india (split 0) crashed at prediction (CatBoost: NaN in a categorical feature). The
raw data has no missing values there; the shared adapter frame turns test categories not seen in training into
missing values, and mljar's CatBoost model cannot score a missing value in a column that had none in training.
A user's file would give mljar the unseen strings, so mljar now receives nominal columns as the raw strings
(missing values stay missing). Checked on synthetic data where every test category is unseen (test MAE 0.72 vs
0.79 for the mean). The other systems keep the shared frame (they handle missing categories). mljar cells that
already passed stand. The failed cell is quarantined and re-run in the fill pass.

## Result (2026-11-02 06:05) — final, analysis as pre-registered

All 414 cells have receipts (the 4 quarantined cells re-ran and passed in the fill pass). Setting: 300 s budget,
2 CPUs, 4 GiB, CPU only, no network, 3 official splits, 23 unseen BeyondArena datasets. Full numbers:
`beyondarena_v1_results.json` (from `tools/research/beyond_arena_report.py`).

| System | Avg rank | Datasets 1st | Failed cells | Mean / max wall (s) |
|---|---|---|---|---|
| AutoGluon 1.6.3 | **2.17** | 8 | 0 | 374 / 1,182 |
| Vixana Core V5.5.1 | 2.39 | 6 | 0 | **282 / 373** |
| H2O AutoML 3.46.0.12 | 3.78 | 1 | 0 | 342 / 422 |
| FLAML 2.7.0 | 3.91 | 2 | 0 | 331 / 551 |
| mljar-supervised 1.3.2 | 4.13 | 4 | 1 | 442 / 1,801 |
| LightAutoML 0.4.2 | 4.61 | 2 | 0 | 236 / 466 |

Friedman p = 6e-06. Vixana pairwise (won/lost, median relative difference, Wilcoxon p): AutoGluon 10/13, −0.11%,
0.36; FLAML 16/7, +5.2%, 0.002; H2O 20/3, +1.8%, 0.001; LightAutoML 19/4, +3.8%, 0.001; mljar 18/5, +2.1%, 0.010.

By group (average rank): binary — AutoGluon 2.30, Vixana 2.60; multiclass — **Vixana 1.50**, AutoGluon 2.00;
regression — AutoGluon 2.11, Vixana 2.56; grouped splits — Vixana 2.00 = AutoGluon 2.00; IID — AutoGluon 1.70,
Vixana 1.90; time-ordered — FLAML 2.17 … Vixana 3.67 (5th).

**Reading by the fixed rules:** Vixana Core V5.5.1 is significantly better than FLAML, H2O, LightAutoML and
mljar; against AutoGluon 1.6.3 the difference is not significant and AutoGluon has the better average rank, so
"best" cannot be claimed. AutoGluon exceeded the 300 s budget on average (374 s; up to 1,182 s); Vixana stayed
within its 1.2× soft limit on every cell.

**Status after this result:** this is the pre-registered V5.5.1 record. Owner decision (2026-11-02): improve
Vixana; any improved version is developed on development data only and confirmed on a new unseen benchmark.
Re-running an improved version on BeyondArena is allowed but must be labelled as run after these results were seen.

## Follow-up run plan (owner, 2026-11-02) — labelled "run after the V5.5.1 results were seen"

After the V5.7 freeze: V5.7 on all 23 datasets × 3 splits (69 cells) and AutoGluon 1.6.3 re-run on the 9 regression
datasets (27 cells, label `beyondarena_v1_rerun`); same splits, budget and resources. The four other systems keep
their existing results. Reported separately from the pre-registered V5.5.1 result above.
Options: `beyondarena_rerun_options.json` (= `beyondarena_options.json` + the frozen `vixana_core_v5_7` key).
**Adapter caveat to report with it:** every system except mljar receives nominal and string columns as pandas
categories, so AutoGluon's (and the others') own text and date features are not used; V5.7 parses dates and text
itself. This applied to the pre-registered result above too.

## Re-run amendment (2026-11-02 10:00, owner: "Yes, make it fair") — before any re-run cell existed

Core V5.7 parses dates and text itself, while the shared adapter gives AutoGluon nominal/string columns as pandas
categories, so AutoGluon's own date and text features cannot run. In `beyondarena_v1_rerun` AutoGluon 1.6.3 receives
those columns as the raw strings (`ag_raw_strings`, as mljar since Amendment 4; checked on synthetic data: AutoGluon
then types the columns as datetime/text and MAE drops from 1.10 to 0.09). AutoGluon is re-run on the 9 regression
datasets and on the 4 classification datasets with dates or text (emscad, ghanas_indigenous_intel,
hotel_booking_demand, kick); found by a column check, 9 of the 23 datasets have dates or free text. Its other 10
classification cells keep the original result. The receipt records `raw_strings` and the columns AutoGluon typed as
date or text. FLAML, H2O, LightAutoML and mljar keep their original results (their adapters unchanged).

## Re-run amendment 2 (2026-11-02 10:45, owner: "Yes, add it") — before any re-run cell existed

LightAutoML's reader can type date columns itself from raw strings, so it is re-run with nominal/string columns as
raw strings (`lama_raw_strings`) on the 9 datasets with dates or text (receipt records its column roles; synthetic
check: MAE 2.62 → 0.91). FLAML and H2O keep their original cells (H2O ignores free-text string columns, so raw
strings would only remove information; FLAML treats strings as categories either way); mljar already had raw strings.

## Re-run note (2026-11-02 12:30, not a change of settings)

AutoGluon 1.6.3's cell on 5g_energy_consumption (split 2, raw strings) failed after 232 s with "No models were
trained successfully during fit()" (405 CPU-seconds used; peak RSS 0.95 GB). Splits 0 and 1 passed; the
pre-registered run of the same split passed. The adapter ran AutoGluon at verbosity 0, so the reason was not
recorded. Likely cause: AutoGluon sizes models by the machine's free memory (`psutil`), not by the cell's 4 GiB
limit, and four cells share the machine. AutoGluon now writes its log to `autogluon_log.txt` in each cell folder
(verbosity 2; logging only, no training setting changed). The failed cell is in
`beyondarena_v1_rerun_quarantine_ag_nomodels/` and the cell is re-run once, first in the queue. If it fails again
with the same cause, it stays a counted AutoGluon failure and the log is reported. The same rule applies to any
system: one re-run for a failure with no recorded cause.

**Outcome of that re-run (12:40):** the cell passed (MAE 4.41, 451 s), so it is not a failure.

## Re-run note 2 (2026-11-02 13:45) — AutoGluon on sf_permit_time with raw strings

AutoGluon 1.6.3's cell on sf_permit_time (split 0) failed after 411 s with "No models were trained". This time the
log records the cause. Given the raw strings, AutoGluon typed `Description` as text and built 2,660 n-gram features,
and it typed `Lot` as a date. Feature engineering took 71 s on 60,784 rows. After that, LightGBMXT and LightGBM
(8-fold bagging, sequential, 2 CPUs) stopped at iteration 1 with "Time limit exceeded", and RandomForest was
skipped (expected 14,988 s). No setting failed: this is AutoGluon's own behaviour with its text features under a
300 s / 2-CPU budget. As with mljar's timeout (note of 2026-11-01 22:45), the cell stays a counted AutoGluon
failure (worst score on the split); a re-run would fail the same way, so none is made. The AutoGluon settings are
not changed after the fact.

**Sensitivity analysis, reported next to the main table:** `v5_7_report.py beyondarena_fallback` uses AutoGluon's
(or LightAutoML's) original result, with categories as input, for any raw-strings re-run cell that fails. That
way the fairness re-run cannot count against the system it was meant to help.

## Re-run amendment 3 (2026-11-02 14:45) — LightAutoML test-frame types

LightAutoML 0.4.2's cell on early_learning_predictors (split 1, raw strings) failed at prediction after 420 s:
its reader typed `pri_fees_amount_2_3` as numeric from the training rows, and the test rows contain the code ".b",
which the reader could not cast ("could not convert string to float"). This is the same train/test type mismatch
as H2O's (Amendment 2). The adapter now gives the test frame the training types: a column the reader typed numeric
is parsed with `pandas.to_numeric(errors="coerce")`, so codes like ".b" become missing. When every value parses,
this changes nothing. Reproduced and checked on synthetic data (crash without the fix, predictions with it). The
failed cell (and split 2 if it fails the same way) is in `beyondarena_v1_rerun_quarantine_lama_numeric/` and is
re-run first. LightAutoML cells that already passed stand.

**Correction (15:00):** the first version of the fix only re-parsed columns that LightAutoML typed `Numeric`. Here the
reader typed the column as a category stored as float32, so the re-run failed in the same way. The adapter now
re-parses every column whose LightAutoML role has a numeric dtype (numeric, or a category of numbers). Reproduced
with a mostly-missing column of number strings and a test value ".a" (crash before, predictions after). The
re-run cells move to `beyondarena_v1_rerun_quarantine_lama_numeric_2/` and the cell is re-run again, first in the
queue.

## Re-run result (2026-11-02 15:55) — run after the V5.5.1 results were seen

All re-run cells have receipts (V5.7 69, AutoGluon 39, LightAutoML 27). The LightAutoML early_learning_predictors
cells passed on the corrected fix. AutoGluon's 3 sf_permit_time cells are counted failures (Re-run note 2).
FLAML, H2O, mljar and the other cells are from the pre-registered run. Numbers: `v5_7_beyondarena_results.json`
and `v5_7_beyondarena_fallback_results.json` (`tools/research/v5_7_report.py`).

| System | Avg rank | Datasets 1st | Failed cells | Mean / max wall (s) |
|---|---|---|---|---|
| **Vixana Core V5.7** | **1.83** | **11** | 0 | 294 / 635 |
| AutoGluon 1.6.3 | 2.30 (fallback 2.26) | 6 | 3 (fallback 0) | 379 / 1,049 |
| H2O AutoML 3.46.0.12 | 4.00 | 1 | 0 | 342 / 422 |
| FLAML 2.7.0 | 4.17 | 2 | 0 | 331 / 551 |
| LightAutoML 0.4.2 | 4.35 | 1 | 0 | 230 / 420 |
| mljar-supervised 1.3.2 | 4.35 | 2 | 1 | 442 / 1,801 |

Friedman p = 6e-08 (fallback 4e-08). V5.7 pairwise (won/lost, median, Wilcoxon p): AutoGluon 16/7, +0.25%, 0.30
(fallback 0.33); FLAML 19/4, +3.5%, < 0.001; H2O 21/2, +2.8%, < 0.001; LightAutoML 20/3, +4.5%, 0.001; mljar
20/3, +3.5%, 0.001. By type (average rank): binary V5.7 1.90, AutoGluon 2.30; multiclass V5.7 1.00, AutoGluon 2.25;
regression V5.7 2.11, AutoGluon 2.33 (fallback 2.22).

**Reading by the fixed rules:** V5.7 has the best average rank, so it is first. It is significantly better than
FLAML, H2O, LightAutoML and mljar. Against AutoGluon 1.6.3 the difference is not significant (p = 0.30), so
"significantly better than AutoGluon" cannot be claimed here. The sensitivity analysis (AutoGluon's failed
raw-strings cells replaced by its original results) does not change the order. This is a post-hoc run, so it is
supporting evidence; the confirmatory result is amlb_unseen_v1.

**Found while reading it (information only, not used to change V5.7):**
- On emscad, V5.7 took 623–635 s on every split, over its 1.2× soft limit (360 s). Its text preparation on that
  large text table is not counted against the model budget. All other V5.7 cells stayed at or under 362 s.
- On musk, V5.7 (AUC 0.666) is below V5.5.1 (0.727) and AutoGluon (0.774). The classification model is unchanged
  from V5.5.1, so the preparation step is the likely cause.
Both are recorded as known limitations of V5.7. Any change would be a new version confirmed on new data.
