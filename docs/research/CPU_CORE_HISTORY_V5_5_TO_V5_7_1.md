# Vixana CPU core — development history V5.5 → V5.7.1 (2026-11-01 to 2026-11-03)

RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED. This is the CPU core only; the GPU tier is in `GPU_G1_HISTORY.md`.

Sources:
- the frozen records: `core_v5_5_freeze.json`, `core_v5_5_1_freeze.json`, `core_v5_7_freeze.json`,
  `core_v5_7_1_freeze.json`;
- the pre-registrations named below;
- the run receipts under `artifacts/research_runs/`.

The full session report up to V5.7 is `SESSION_REPORT_V5_7.md`. Nothing here is committed to Git.

**Rules kept throughout:**
- Each version is designed on development data and frozen (config and source sha256) before it runs on data
  it never saw.
- Runs made after a result was seen are labelled post-hoc.
- Comparators run through the same isolated harness:
  - 2 CPUs and a memory cgroup with swap off;
  - no network and a 1,800 s hard wall;
  - an independent scorer, using ROC AUC for binary tasks (minority class positive), log loss for multiclass
    and MAE for regression.

## Timeline

| Date | Version | What changed | Decided on | Outcome |
|---|---|---|---|---|
| 11-01 | **V5.5** | Routing by task: regression = V5.3 `@max2`. Classification = V5.4 `@e` + **TabICLv2** (CPU in-context model, BSD-3) predicted on a 20% holdout and blended with weight α | 26 development datasets, 120 s: 17/9 vs AutoGluon 1.4.0, multiclass 9/2 (+23.8% median) | Rule passed, frozen |
| 11-01 | **V5.5.1** | Robustness: R1 TabICL fallback when level 1 is empty; R2 refitted TabICL time model; R3 level-1 time floor; R4 TabICL clock stop | Same 26 at 120 s vs AutoGluon 1.6.3: 17/9, +0.47%, 0 failures | Frozen; pre-registered for BeyondArena |
| 11-01 | **BeyondArena v1** (pre-registered) | 23 unseen datasets, 6 systems, 300 s | AutoGluon rank 2.17, V5.5.1 2.39 (10/13 vs AutoGluon) | **Vixana 2nd** → V5.7 work |
| 11-01 | V5.6 (parked) | Feature engineering + GPU TabICL | Tied V5.5.1 (15/11) | Parked; its date/text prep kept |
| 11-02 | **V5.7** | V5.5.1 + table preparation (dates → calendar parts; numbers stored as text; ID/constant/duplicate columns dropped; text → TF-IDF/SVD for classification only) + **lattice snapping** for MAE | corpus_fe_v1 (12 date/text tables): 9/3 vs AutoGluon, +15.3% (adapter caveat, see 1); ablation: prep +88% Metro, +9.2% Air Quality | Frozen 11-02 09:11 |
| 11-02 | **amlb_unseen_v1** (pre-registered, main) | 31 unseen AMLB tasks, 300 s, 2 CPUs | **V5.7 26/5 vs AutoGluon 1.6.3, +0.95%, p = 0.0003; 1st of 6 (rank 1.55 vs 2.74)** | Main CPU result |
| 11-02 | BeyondArena re-run (post-hoc) | Same 23, AutoGluon/LightAutoML given raw strings | V5.7 1st of 6 (1.83 vs 2.30), 16/7 vs AutoGluon, p = 0.30 | Supporting |
| 11-03 | Iris report (owner, in the app) | 50-row file, 40 train / 10 test | V5.7 last of 6 on log loss (1.85); accuracy 0.80 like AutoGluon | Bug found (see 2) |
| 11-03 | **V5.7.1** | Small-data guard (see 2) | small_dev_v1 (development data) | Frozen 11-03 |
| 11-03 | App wiring | V5.7.1 in Vixana Studio (branch `claude/vibrant-lumiere-40227d`) | Equivalence check (see 3) | Verified, not committed |
| 11-03 | gpu_local_v1 (post-hoc for V5.7.1) | 12 unseen tasks, fold 0, 300 s | V5.7.1 vs AutoGluon best_quality: 6/3/3, median +0.06%, p = 0.50 | About even on CPU |
| 11-03 | **vs_autogluon_v1** | 70 unseen tasks, stages S→M→L→XL with stop-and-fix gates | **Stage S PASS:** V5.7.1 vs AutoGluon best_quality 14/4/2, +1.63%, p = 0.018. M running | `VS_AUTOGLUON_LOG.md` |

## 1. V5.7 in detail

**Diagnosis.** BeyondArena losses were likely raw-table handling (dates, IDs, text, numbers stored as text), not
models. AutoGluon 1.6.3's regression path, read from the installed package, had nothing that V5.7's `@max2` path
lacked.

**Preparation (from V5.6, made fast enough for 2 CPUs):**
- dates → calendar features;
- text → word and character TF-IDF → SVD plus out-of-fold linear scores. These are fitted on at most 10,000
  rows with 3 folds; character n-grams are 3–5 and limited to 20,000 rows;
- numbers stored as text → numbers, while digit-string IDs with up to 10 levels stay categories;
- constant, ID and duplicate columns are dropped.

On News Aggregator, profiling cut preparation from 108 s to 30 s.

**Lattice snapping.** When a regression target takes only lattice values, predictions snap to the lattice if
that improves out-of-fold MAE. On stored predictions this gave red_wine +15.6% and naval +24.6%.

**Caveat found later.** The shared adapter had given AutoGluon text and date columns as pandas categories, so
AutoGluon's own text and date features never ran. This inflated V5.7's text-table wins on corpus_fe_v1 and led
to the BeyondArena fairness re-run with raw strings.

**Results** (`SESSION_REPORT_V5_7.md` §6):

| Benchmark | V5.7 vs AutoGluon 1.6.3 | Place |
|---|---|---|
| amlb_unseen_v1 (31 tasks, main) | 26/5, +0.95%, p = 0.0003; regression 13/2, binary 7/2, multiclass 6/1 | 1st of 6 |
| BeyondArena re-run (23, post-hoc) | 16/7, +0.25%, p = 0.30 | 1st of 6 |

**V5.7's losses on amlb_unseen_v1:** helena −4.2% (100 classes), colleges −2.8%, philippine −1.2%,
us_crime −0.3%, ada −0.1%.

**Known weak spots:**
- musk: AUC 0.666 vs AutoGluon 0.774, likely the preparation step.
- emscad: about 630 s per split, because text preparation is not counted against the budget.

## 2. V5.7.1 — the small-data fix

**What happened.** With 40 training rows (Iris), V5.7's cross-validation was perfect, with zero out-of-fold
errors. The ensemble temperature fit then went to its lower bound of 0.25, which sharpens every probability.
So the 2 test rows it got wrong had almost zero probability on the true class: log loss 1.85, last of 6.
Accuracy was 0.80, the same as AutoGluon. No benchmark had tasks this small: the size rule was at least 500 rows.

**Fix.** Below 400 training rows (classification only), V5.7.1 turns the ensemble temperature and member
temperature off and shrinks the probabilities towards the training class frequencies π with one pseudo-row:
p = (n p + π) / (n + 1). At 400 rows or more, and for regression, it is V5.7 exactly, so every earlier benchmark
result still holds. Code: `tools/research/systems.py` `run_vixana_core_v5_7_1`.

**Chosen on development data only** (`small_dev_v1`):
- the 8 development classification datasets;
- training rows cut to 50 and 200, folds 0–1, with the full test fold scored;
- 60 s budget.

| Variant | vs V5.7 (won/lost/tied) | vs AutoGluon 1.6.3 best_quality |
|---|---|---|
| p0 (temperature off, no shrink) | 6/12/14 | 18/14 |
| **p1 (one pseudo-row) — frozen** | **15/10/7** | **21/11** |
| p5 (five pseudo-rows) | 11/15/6 | 18/14 |

**Post-hoc check, not used for the choice.** On the owner's Iris split, log loss went from 1.60 to 0.478 at 60 s.
In the app it went from 1.85 to 0.478, with the same accuracy.

## 3. App wiring (V5.7 → V5.7.1)

The app lives on branch `claude/vibrant-lumiere-40227d` (side session; not committed):
- V5.7.1 is the default "Recommended" architecture in Vixana Studio.
- One model class, `backend/automl/vixana_core_v5_7.py`, is used for training, comparison, save, load and
  registry prediction.
- `app_core_v5_7.fit_retained` re-implements the core so the fitted models are kept.

Verified 2026-11-03:
- **Same sources:** the app's frozen core files are byte-identical to the research ones, and so are the options
  and the V5.7.1 record.
- **Same predictions:** app model and research runner on the same data, seed 42, no time budget:

  | Data | Path | Max prediction difference |
  |---|---|---|
  | Iris, 40 rows | guard | 0.0 |
  | Multiclass, 200 rows | guard | 0.0 |
  | Binary, 480 rows | V5.7 | 0.0 |
  | Regression, 480 rows | V5.7 | 0.0 |

- **Tests:** the app's tests pass, 9 of 9.

## 4. V5.7.1 against AutoGluon on unseen data so far

| Study | Tasks | V5.7.1 vs AutoGluon 1.6.3 best_quality |
|---|---|---|
| gpu_local_v1 (post-hoc) | 12, fold 0 | 6 won / 3 lost / 3 tied, median +0.06%, p = 0.50 |
| amlb_unseen_v1 (as V5.7; identical at ≥ 400 rows) | 31 | 26 / 5, p = 0.0003 |
| vs_autogluon_v1 Stage S (pre-registered) | 20 (100–1k rows), folds 0–2 | 14 / 4 / 2, median +1.63%, p = 0.018 |

**Honest reading.** V5.7 is clearly ahead of AutoGluon on the AMLB tasks. On the small 12-task check it is only
about even. vs_autogluon_v1 Stage S → XL decides it, with stop-and-fix gates.
