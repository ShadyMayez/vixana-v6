# Vixana AutoML research — full session report (2026-10-29 to 2026-11-03)

RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED. No Gate 6 or production claim is made anywhere in this report. Nothing
described here is committed to Git yet. Every number comes from receipts under `artifacts/research_runs/`
(ignored output folders), scored by an independent scorer from saved held-out predictions. The pre-registration
files named in each section are the authority.

> **Status (2026-11-03 01:40):** complete. All three benchmark results, including the six-system table on the
> main benchmark (section 6.3), are final.

---

## 1. Headline

**Vixana Core V5.7 beats AutoGluon 1.6.3 on 31 AutoML Benchmark tasks it never saw during development.** It won
26 tasks and lost 5, with a median gain of +0.95% and Wilcoxon p = 0.00026. The setting was 5 min, 2 CPUs,
4 GiB and CPU only, on AMLB's official folds 0–2. Both systems ran every cell with no failures. V5.7 used 295 s
per run on average; AutoGluon used 370 s and ran up to 816 s. With FLAML, H2O, LightAutoML and mljar added,
**V5.7 ranks first of six** (average rank 1.55; AutoGluon 2.74) and is significantly better than each of them
(section 6.3).

On BeyondArena (23 datasets from the TabArena team's 2026 benchmark, re-run after the earlier results were
seen), **V5.7 ranks first of six AutoML systems**:

| System | Avg rank |
|---|---|
| Vixana Core V5.7 | 1.83 |
| AutoGluon 1.6.3 | 2.30 |
| H2O AutoML | 4.00 |
| FLAML | 4.17 |
| LightAutoML | 4.35 |
| mljar | 4.35 |

V5.7 is significantly better than the four other systems (p ≤ 0.001). Against AutoGluon it won 16 and lost 7
(p = 0.30, so not significant).

| Benchmark | Status | V5.7 vs AutoGluon 1.6.3 | V5.7 place |
|---|---|---|---|
| amlb_unseen_v1 (31 unseen AMLB tasks) | confirmatory, pre-registered | **26 / 5, +0.95%, p = 0.0003** | **1st of 6** (rank 1.55 vs 2.74) |
| BeyondArena re-run (23 datasets) | supporting, post-hoc | 16 / 7, +0.25%, p = 0.30 | **1st of 6** |
| BeyondArena, original (V5.5.1) | pre-registered | V5.5.1 10 / 13, −0.11%, p = 0.36 | V5.5.1 2nd of 6 |

---

## 2. Goal and ground rules

**Owner goal:** make Vixana the best AutoML system, ahead of AutoGluon on unseen data. Then, only if it is best
everywhere: wire it into the main app, clean up the repository, test it in the app, and write a paper-ready
report.

**Rules kept throughout:**
- **Research only.** Every receipt carries `RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED`. No production-security
  work and no bypass of protected production authorization.
- **No architecture choices from held-out results.** Each version is designed on development data and frozen
  (config plus source sha256 in a `core_*_freeze.json`). Only then does it run on a benchmark it never saw.
  Any run made after results were seen is labelled as post-hoc.
- **Pre-registration.** The datasets, metrics, analysis and the decision rule ("first", "beats",
  "significantly") are written down before any score exists. Every change during a run is an amendment, with
  its time and the reason for it.
- **Equal resources.** Every cell runs with:
  - 2 CPUs (CPU affinity) and a 4 GiB cgroup with swap off;
  - its own network namespace (H2O gets loopback only);
  - a 1,800 s hard wall;
  - four cells at a time on disjoint CPUs of an 8-CPU, 15 GB machine.
  - CPU only for Vixana: no GPU and no TabPFN.
- **Versions named in every claim.** Claims state the setting ("5 min, 2 CPUs, CPU only") because AMLB's own
  setting is 1 h on 8 CPUs.

**Analysis (the same for every benchmark):**
- Per dataset, the score is the mean over 3 splits.
- A failed cell gets the worst score any system recorded on that split and is counted as a failure.
- Headline: average rank with the Friedman test, plus pairwise datasets won/lost, median relative difference
  and Wilcoxon signed-rank p.
- "First" needs the best average rank. "Beats" needs more wins than losses and a positive median.
  "Significantly" needs p < 0.05.

**Metrics:** ROC AUC for binary tasks (minority class positive), log loss for multiclass, MAE for regression.

---

## 3. Infrastructure built in this session

| Component | File | Role |
|---|---|---|
| Isolated cell runner | `tools/research/run_fold.py` (`execute_isolated`) | Writes a label-free bundle, runs one system in a child process under `systemd-run` (MemoryMax, swap 0), `unshare --net` and CPU affinity, then records wall time, CPU time, peak RSS and stderr |
| Child | `tools/research/child.py` | Loads the bundle and runs the system. Refuses held-out targets |
| System adapters | `tools/research/systems.py` | Vixana Core versions, AutoGluon 1.4.0 / 1.6.3, FLAML 2.6 / 2.7, H2O 3.46, LightAutoML 0.4.2, mljar 1.3.2, each in its own venv |
| Dataset suites | `dev_suite.py`, `beyond_arena.py`, `amlb_unseen.py` | Build cells. A cell that already has a receipt is skipped, so restarts are idempotent |
| Lane scheduler | `tools/research/orchestrate.py` | Keeps four 2-CPU lanes busy from a job queue, logs every non-PASS receipt and never starts a lane that is still in use |
| Reports | `beyond_arena_report.py`, `v5_7_report.py` | Pre-registered analysis, including the fallback sensitivity analysis |

Every receipt stores:
- the dataset sha256 and the input bundle sha256;
- the seed;
- the isolation settings and resources;
- the system's own configuration (for AutoGluon: models, raw-strings flag and the columns it typed as
  date/text; for LightAutoML: its column roles);
- the independent score.

---

## 4. How Vixana Core got here (V1 → V5.7)

Each step was designed on development data and judged by a rule fixed beforehand.

| Version | Main idea | Key evidence | Outcome |
|---|---|---|---|
| **V1** | First research core | B0 credit-g, 60 s: Vixana 0.776 AUC vs AutoGluon 0.799, FLAML 0.778, tuned RF 0.791 | Last place. Baseline established |
| **V2** | Lean CV design | dev_v1 (12 tasks): mean rank V2 3.00, AutoGluon 3.33 | Best on dev |
| **V3 / V4** | Stacking, screen-then-bag, RealMLP | Ranks 3.83 / 4.08–4.92 | Overfit on small data. Rejected |
| **V5 → V5.1** | V2 design + LightGBM + per-fit caps + budgeted refit + temperature. V5.1 adds fair-share scheduling, extra seeds, log target, repeated CV | `V2_V5_COMPARISON.md`, `V5_1_ABLATIONS.md` | V5.1 frozen 2026-10-30 |
| **V5.2** | Further learner/schedule refinements | Sealed corpus_v1 confirmation, 57 datasets, 120 s. vs AutoGluon 1.4.0: regression 8/16, binary 18/25, multiclass **5/16 (−10.4%)**. 0 budget overruns (AutoGluon overran 163/171) | Weak on multiclass |
| **V5.3 `@max` / `@max2`** | Screen every family first, XGBoost, compact PyTorch MLP, portfolio, stacking | `@max2` on 26 reference datasets: regression 6/8 vs AutoGluon, multiclass 2/11 | `@max2` became the regression path |
| **V5.4 `@e`** | Level-2 stacking, bag-only prediction | Rule failed (regression 3/5 vs AutoGluon) | Not frozen |
| **V5.5** | Routing by task: regression = V5.3 `@max2`; classification = V5.4 `@e` + **TabICLv2** (CPU in-context foundation model, BSD-3) blended on a holdout with weight α | 26 reference datasets, 120 s: **17/9 vs AutoGluon 1.4.0, multiclass 9/2 (+23.8% median)** | Rule passed → frozen |
| **V5.5.1** | Robustness: fallback to TabICL if level 1 is empty (R1), refitted TabICL time model (R2), level-1 time floor (R3), TabICL clock stop (R4) | vs AutoGluon 1.6.3 on the 26 at 120 s: 17/9, +0.47%; 0 failures | Frozen 2026-11-01; pre-registered for BeyondArena |
| **V5.6** | Feature engineering (column cleaning, dates, text, TabPrep-lite LightGBM); GPU allowed | On the 26 clean tables: 15/11 vs AutoGluon 1.6.3, about even with V5.5.1 | Not frozen. Its date/text prep was carried into V5.7 |
| **V5.7** | V5.5.1 + V5.6 date/text/cleaning prep (speed-limited, CPU), text for classification only, **lattice snapping** for MAE regression | Development on corpus_fe_v1 (below) | **Frozen 2026-11-02 09:11** |

### 4.1 BeyondArena with V5.5.1 (pre-registered, 2026-11-01)

The setup:
- 23 BeyondArena datasets: unseen, licence-checked, within the size rule.
- 6 systems, 300 s, 2 CPUs.
- 414 cells, all with receipts.

The result: AutoGluon 1.6.3 rank **2.17**, V5.5.1 **2.39**, H2O 3.78, FLAML 3.91, mljar 4.13, LightAutoML 4.61.

- V5.5.1 was significantly better than FLAML, H2O, LightAutoML and mljar.
- Against AutoGluon it won 10 and lost 13 (p = 0.36), so "best" could not be claimed.
- By type: Vixana was ahead on multiclass (1.50 vs 2.00) and behind on binary and regression.

This result is the reason V5.7 exists.

### 4.2 V5.7 development (development data only)

The owner's directive was that Vixana must be first. The rule was to develop on development data only and
confirm on a new unseen benchmark.

**Diagnosis:**
- On clean OpenML regression tables, V5.5 already beat AutoGluon (13/3 on the corpus_v1 regression
  confirmation).
- The BeyondArena gap was therefore more likely raw-table handling: dates, IDs, text, and numbers stored as
  text.
- AutoGluon 1.6.3's regression path, read from the installed package, has nothing Vixana's `@max2` path lacks.

**Change 1 — preparation (from V5.6, made fast enough for a 2-CPU budget):**
- Dates become calendar features.
- Text becomes word and character TF-IDF → SVD components plus out-of-fold linear scores. These are fitted on at
  most 10,000 rows with 3 folds; character n-grams are 3–5 and limited to 20,000 rows.
- Numbers stored as text become numbers. Digit-string IDs with up to 10 levels stay categories.
- Constant, ID and duplicate columns are dropped.
- Profiling on News Aggregator cut preparation from 108 s to 30 s.

**Change 2 — lattice snapping:** when a regression target takes only lattice values (integer ratings, counts,
fixed-step sensors), the MAE-optimal prediction is a lattice point. Snapping is used only when it improves the
out-of-fold MAE. On stored V5.5 predictions this gave red_wine +15.6% and naval +24.6%, with no loss on any
lattice target.

**Development test (corpus_fe_v1: 12 UCI tables with dates or text, 120 s):** V5.7 vs AutoGluon 1.6.3 won 9 and
lost 3, median +15.3%, p = 0.027.

*Caveat found while reading this result:* the shared adapter gave AutoGluon text and date columns as pandas
categories, so AutoGluon's own text and date features never ran. That inflated the text-table wins, and it led to
the fairness re-run in section 6.2.

**Ablation (preparation off), MAE:**

| Table | Effect of preparation |
|---|---|
| Metro Traffic | +88% |
| Air Quality | +9.2% |
| Seoul Bike | +6.3% |
| Appliances | +5.2% |
| Bike Sharing | +0.2% |
| Drug Reviews (text) | −4.3% |
| News Popularity (text) | −0.2% |

**Frozen as:** dates and cleaning for every task; text preparation for classification only; snap_lattice for MAE.
The record is in `core_v5_7_freeze.json`.

---

## 5. Core V5.7 — what the frozen system does

Input: one table, a budget (300 s here), 2 CPUs, 4 GiB, CPU only, no network.

1. **Preparation (PrepV56 with V5.7 limits):**
   - drop constant, ID and duplicate columns;
   - turn numbers stored as text into numbers;
   - date columns → calendar parts and days since the earliest training date;
   - (classification only) free-text columns → TF-IDF/SVD components and out-of-fold text-model scores.
2. **Regression → V5.3 `@max2`:**
   - Skewed positive targets are modelled on log(y).
   - Screen: every family is fit once on fold 0. The families are LightGBM (L1 and L2 losses), CatBoost,
     XGBoost, HistGradientBoosting, Extra Trees, a linear model and a compact PyTorch MLP.
   - Then best-first cross-validation under per-fit wall caps, plus a portfolio, stacking and Caruana ensemble
     selection.
   - Finally, snap to the target lattice if that improves the out-of-fold MAE.
3. **Classification → V5.5.1:**
   - The V5.4 `@e` pipeline: screen, level-1 CV ensemble, level-2 stacking, bag-only prediction, ensemble
     temperature.
   - **TabICLv2** in-context predictions, blended with weight α ∈ [0, 1] chosen on a stratified holdout.
   - A time model and a clock stop keep TabICL within its share of the budget.
4. **Soft limit:** 1.2 × the budget.

Source: `backend/automl/v6/research_core_v5_7.py`, `research_core_v5_5_1.py`, `research_prep_v5_6.py`. Each
source sha256 is recorded in `core_v5_7_freeze.json`.

---

## 6. Results

### 6.1 Main benchmark — amlb_unseen_v1 (confirmatory)

**Benchmark:** AMLB suites 271 (classification) and 269 (regression), keeping tasks in none of corpus_v1, dev_v1,
B0, corpus_fe_v1 or BeyondArena, checked by OpenML id and by name. That leaves **31 tasks**: 9 binary,
7 multiclass and 15 regression. Official OpenML folds 0–2, 300 s, 2 CPUs, 4 GiB, CPU only.

- AutoGluon's cells started before V5.7 was frozen; only their PASS/FAIL status was looked at.
- V5.7 started only after the freeze.
- Pre-registration: `amlb_unseen_v1_preregistration.md`. Data: `v5_7_amlb_results.json`.

| System | Avg rank | Tasks 1st | Failed cells | Mean / max wall (s) |
|---|---|---|---|---|
| **Vixana Core V5.7** | **1.16** | **26** | 0 | 295 / 365 |
| AutoGluon 1.6.3 (best_quality) | 1.84 | 5 | 0 | 370 / 816 |

| Group | V5.7 won / lost | Median | Wilcoxon p |
|---|---|---|---|
| All (31) | **26 / 5** | **+0.95%** | **0.00026** |
| Regression (15) | 13 / 2 | +1.44% | 0.004 |
| Binary (9) | 7 / 2 | +0.18% | 0.16 |
| Multiclass (7) | 6 / 1 | +0.80% | 0.16 |

- **Largest wins:** shuttle (log loss 0.00069 vs 0.00284), pol +41%, OnlineNewsPopularity +23%,
  house_prices_nominal +8.6%, MIP-2016 +6.6%, topo_2_1 +4.6%, volkert +4.4%.
- **Losses:** helena −4.2% (log loss, 100 classes), colleges −2.8%, philippine −1.2%, us_crime −0.3%,
  ada −0.1%.

**Reading by the fixed rule:** V5.7 beats AutoGluon 1.6.3, significantly. Per task type only regression is
significant on its own; the binary and multiclass groups point the same way but each has fewer than 10 tasks.

### 6.2 BeyondArena re-run (supporting; run after the V5.5.1 results were seen)

**Fairness changes, made before any re-run cell existed** (owner: "Yes, make it fair"):
- AutoGluon 1.6.3 receives nominal and string columns as raw strings, so its own date and text features run. It
  was re-run on the 9 regression datasets and on the 4 classification datasets with dates or text.
- LightAutoML receives raw strings on the 9 datasets with dates or text.
- FLAML, H2O and mljar keep their pre-registered cells. mljar already had raw strings.

| System | Avg rank | Datasets 1st | Failed cells | Mean / max wall (s) |
|---|---|---|---|---|
| **Vixana Core V5.7** | **1.83** | **11** | 0 | 294 / 635 |
| AutoGluon 1.6.3 | 2.30 (fallback 2.26) | 6 | 3 (fallback 0) | 379 / 1,049 |
| H2O AutoML 3.46.0.12 | 4.00 | 1 | 0 | 342 / 422 |
| FLAML 2.7.0 | 4.17 | 2 | 0 | 331 / 551 |
| LightAutoML 0.4.2 | 4.35 | 1 | 0 | 230 / 420 |
| mljar-supervised 1.3.2 | 4.35 | 2 | 1 | 442 / 1,801 |

The Friedman p is 6e-08.

| V5.7 vs | Won / lost | Median | p |
|---|---|---|---|
| AutoGluon 1.6.3 | 16 / 7 | +0.25% | 0.30 |
| FLAML 2.7.0 | 19 / 4 | +3.5% | < 0.001 |
| H2O AutoML | 21 / 2 | +2.8% | < 0.001 |
| LightAutoML | 20 / 3 | +4.5% | 0.001 |
| mljar | 20 / 3 | +3.5% | 0.001 |

By type (average rank), V5.7 is first in each group:
- binary: 1.90 vs AutoGluon 2.30;
- multiclass: 1.00 vs 2.25;
- regression: 2.11 vs 2.33.

**Fallback sensitivity:** AutoGluon's failed raw-strings cells are replaced by its original (category-input)
results. The order is unchanged: AutoGluon 2.26, p = 0.33.

**Compared with the pre-registered V5.5.1 run:** Vixana moved from 2nd (2.39 vs 2.17) to 1st (1.83 vs 2.30).

### 6.3 Main benchmark, six systems (Amendment 3)

Same 31 tasks, folds 0–2, 300 s, 2 CPUs, 4 GiB, CPU only. FLAML 2.7.0, H2O 3.46.0.12, LightAutoML 0.4.2 and mljar
1.3.2 ran with the BeyondArena settings and adapters. Finished 2026-11-03 01:21. Result file:
`docs/research/v5_7_amlb6_results.json`. Friedman p = 6e-12.

| System | Avg rank | Tasks 1st | Failed cells | Mean / max wall (s) |
|---|---|---|---|---|
| **Vixana Core V5.7** | **1.55** | **18** | 0 | 295 / 365 |
| AutoGluon 1.6.3 | 2.74 | 5 | 0 | 370 / 816 |
| mljar-supervised 1.3.2 | 3.73 | 5 | 8 | 513 / 1,801 |
| LightAutoML 0.4.2 | 4.03 | 2 | 0 | 242 / 586 |
| FLAML 2.7.0 | 4.08 | 1 | 0 | 333 / 589 |
| H2O AutoML 3.46.0.12 | 4.87 | 0 | 0 | 339 / 486 |

| V5.7 vs | Won / lost | Median relative difference | Wilcoxon p |
|---|---|---|---|
| AutoGluon 1.6.3 | 26 / 5 | +0.95% | 0.0003 |
| mljar 1.3.2 | 25 / 6 | +1.40% | 0.004 |
| LightAutoML 0.4.2 | 29 / 2 | +1.38% | 1e-07 |
| FLAML 2.7.0 | 27 / 4 | +4.65% | 2e-07 |
| H2O 3.46.0.12 | 31 / 0 | +5.20% | 9e-10 |

**V5.7 ranks first in every task type:** binary 1.67 (AutoGluon 2.00 second), multiclass 1.71 (mljar 3.00
second), regression 1.40 (AutoGluon 3.00 second).

The 13 tasks where another system was best:
- AutoGluon: philippine, ada, helena, colleges, us_crime.
- mljar: jannis, volkert, shuttle, sensory, MIP-2016-regression.
- LightAutoML: Australian, boston.
- FLAML: quake.

**mljar failures (8 cells, 4 tasks).** fabert splits 1–2, gina splits 1–2, Mercedes_Benz_Greener_Manufacturing
splits 0–2, and topo_2_1 split 2 all hit the 1,800 s wall. In each one, the last thing mljar wrote was an empty
`*_GoldenFeatures` model folder, followed by about 26 minutes of silence. This is the pre-registered signature
of mljar's feature step ignoring its time limit. They count as failures (worst score on the split) and were
not re-run. Even if mljar had won all 4 of those tasks outright, V5.7 would still rank first: at most 1.68 against mljar's
3.08.

**Reading by the fixed rules:** V5.7 is first of six on the pre-registered main benchmark, and it is
significantly better than every other system (all p < 0.01).

---

## 7. Failures, fixes and amendments (complete list)

| When | Benchmark | System | What happened | Action |
|---|---|---|---|---|
| 2026-11-01 20:05 | BeyondArena | H2O | 3 GiB JVM heap OOM-killed in the 4 GiB cell | Heap 2,560 MB (Amendment 1); cell re-run |
| 2026-11-01 20:10 | BeyondArena | H2O | Test frame parsed with different column types | Test frame built with the training schema, as AMLB does (Amendment 2) |
| 2026-11-01 22:00 | BeyondArena | H2O | Labels like "1.0" re-parsed as "1" | Neutral class tokens (Amendment 3) |
| 2026-11-01 22:45 | BeyondArena | mljar | Golden Features step ignored the time limit and hit the 1,800 s wall | Counted failure (system behaviour) |
| 2026-11-01 23:20 | BeyondArena | mljar | CatBoost crashed on unseen categories turned into NaN | mljar given raw strings (Amendment 4) |
| 2026-11-01 | V5.5 | Vixana | TabICL time underestimated on large contexts (3 datasets) | V5.5.1 R1–R4 (fixed before any V5.5.1 run) |
| 2026-11-02 07:00–07:25 | corpus_fe_v1 dev | Vixana V5.7 | Preparation too slow on News Aggregator | Fit-row, fold, n-gram and iteration limits; cells re-run (quarantined) |
| 2026-11-02 10:00 / 10:45 | BeyondArena re-run | AutoGluon, LightAutoML | Adapter gave them categories, so their date/text features could not run | Raw strings for both (re-run amendments 1–2) |
| 2026-11-02 12:14 | BeyondArena re-run | AutoGluon | 5g_energy split 2: "no models trained", no log | Log enabled; one re-run passed (MAE 4.41) |
| 2026-11-02 13:50 | BeyondArena re-run | AutoGluon | sf_permit_time all splits: 2,660 n-gram features, 71 s of feature engineering, no model finished in 300 s | Counted failures (system behaviour); fallback sensitivity added |
| 2026-11-02 14:39–15:00 | BeyondArena re-run | LightAutoML | Reader typed a column numeric from the training rows; the test rows had codes ".a"/".b" | Test frame gets the training types (re-run amendment 3, corrected once); re-run passed |
| 2026-11-02 17:05 → 23:09 | amlb_unseen_v1 | mljar | Golden Features hang: fabert, gina, Mercedes_Benz, topo_2_1 (8 cells) | Counted failures (system behaviour); signature checked for each, listed in 6.3 |

Every quarantined cell is kept in a `*_quarantine_*` folder next to its run.

---

## 8. Known limitations (honest list)

1. **Setting.** Every result uses 5 min and 2 CPUs. AMLB's standard is 1 h on 8 CPUs, so results there may
   differ.
2. **Benchmark size.** amlb_unseen_v1 has 31 tasks with 3 folds each. Per-type groups are small (binary 9,
   multiclass 7).
3. **BeyondArena is post-hoc for V5.7.** The V5.5.1 results had been seen before V5.7 was designed, although
   V5.7 was not tuned on them.
4. **Time overruns.** On emscad (a large text table) V5.7 took about 630 s per split, over its 360 s soft limit,
   because text preparation is not counted against the model budget. Every other V5.7 cell finished within
   365 s.
5. **musk.** V5.7 scored AUC 0.666, below V5.5.1 (0.727) and AutoGluon (0.774). The likely cause is the
   preparation step on that table.
6. **Text in regression** is switched off (one negative and one neutral development result).
7. **Adapter choices.** The competitors run through our adapters. Every adapter fix is listed in section 7, and
   the fairness re-run plus the fallback analysis cover the main risk (raw text and dates).
8. **Pretrained component.** Classification uses the pretrained TabICLv2 checkpoint (BSD-3-Clause, sha256
   recorded). No GPU is used.

---

## 9. Reproduce

```bash
python3 -m tools.research.v5_7_report amlb                   # V5.7 vs AutoGluon on amlb_unseen_v1
python3 -m tools.research.v5_7_report amlb6                  # six systems on amlb_unseen_v1
python3 -m tools.research.v5_7_report beyondarena            # six systems, BeyondArena re-run
python3 -m tools.research.v5_7_report beyondarena_fallback   # sensitivity analysis
```

To re-run cells, use the benchmark CLI with the options file, label, systems, datasets and CPU offset. Cells
that already have receipts are skipped. Queue files: `artifacts/research_logs/orch_queue_v57*.json`.

## 10. Next steps

1. Done: V5.7 is first of six on amlb_unseen_v1 (section 6.3).
2. Next, since V5.7 is first on every benchmark: wire Core V5.7 into the main app (`backend/` → `vixana/`), clean up the
   repository (the research cores V1–V5.6 move to an archive folder; runtime outputs stay ignored), test it in the
   app, and write the paper-ready report.
3. Optional stronger evidence: a Vixana-only AMLB run at 1 h / 8 CPUs compared with AMLB's published results,
   after checking that their per-fold files are available.
4. Engineering follow-ups that would need a new version confirmed on new data (V5.8): count text preparation
   against the budget, and guard preparation on tables like musk.
