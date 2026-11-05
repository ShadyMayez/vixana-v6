# Core V5.6 — feature engineering (plan only, 2026-11-01)

RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED. Owner: "plan it" (a feature-engineering version after V5.5.1). Nothing
here is implemented or run; implementation starts after the V5.5 benchmark and the V5.5.1 check, and each
change is pre-registered before its first result, as before.

## Starting point

V5.5 prepares data per model (column typing; median impute, scaling and one-hot for linear, KNN and neural
models; native categories and missing values for the boosted trees; out-of-fold target encoding for
categoricals with more than 255 levels in histogram boosting; TabICL's own preprocessing; level-1
predictions as level-2 inputs; log target for skewed positive regression). It creates **no features**: no
interactions, no date parts, no text features, no column selection. A broader V5.2 option (missing-value flags
and target encoding for all models, `feature_prep`) exists but is off.

The 57 corpus_v1 confirmation datasets are clean numeric/categorical tables (OpenML-CC18, CTR23, TabArena),
so they cannot show the value of date or text handling. Real Excel/CSV uploads usually contain dates, free
text and ID columns.

What others do: AutoGluon 1.4.0 `best_quality` expands datetimes into parts and turns text into n-gram
counts, but creates no arithmetic interactions. AutoGluon 1.6.3 adds **TabPrep** to an extra LightGBM model
(arithmetic pair features, categorical crosses, out-of-fold target encoding, group-by aggregates,
Spearman-based selection; `autogluon_1_6_3_cpu_plan.md`).

## V5.6 = V5.5.1 + four parts (both routes, classification and the max2 regression path)

| ID | Part | Design (to fix in the pre-registration) | Download? |
|---|---|---|---|
| C | **Column cleaning** | Before anything else: drop ID-like columns (unique per row, or an integer sequence matching row order), constant columns and exact duplicates; record each drop in the receipt. | No |
| D | **Date features** | Detect date columns (datetime type, or text that parses as dates in ≥ 95% of non-missing rows). Replace each with year, month, day, weekday, day of year, hour (if present), days since the earliest training date, and a missing flag; sin/cos of month and weekday for linear, KNN and neural inputs. Pairs of date columns also get their difference in days. | No |
| T | **Text features** | Detect free text (string column, mean ≥ 3 words, ≥ 50% unique values). T1: word and character n-gram TF-IDF fitted inside each fold, compressed to ≤ 64 dimensions (truncated SVD), plus length and word count. T2 (optional, owner decision): a small sentence-embedding model on CPU, e.g. all-MiniLM-L6-v2 (Apache-2.0, ~22M parameters), checked licence and cached like TabICL. | T1 no; T2 yes |
| P | **TabPrep-lite LightGBM** (P1 of the 1.6.3 plan) | An extra screened candidate `lightgbm#fe`, its features built inside each fold: top 8 numeric columns by the screen fit's gain → ratio, product, difference, sum for every pair (≤ 112 columns); crosses of the top 3 categoricals; for the top categorical, the per-level mean of the top 4 numerics and each row's deviation from it; then keep the 64 new columns with the highest gain on an inner split. Plain LightGBM stays; ensemble selection decides. | No |

Feature selection beyond C is deliberately left out of V5.6; if P shows that noisy columns hurt, a shadow-
feature filter (Boruta-style) is the follow-up.

Time: C and D cost milliseconds; T1 seconds; P is an ordinary candidate inside the existing screen and CV
budget, so the total stays within the 1.2× soft limit. Memory: P's columns are capped as above; T1 is
sparse until SVD.

## Evaluation

1. **Unit tests** for each part: leakage (every learned transform fitted on training rows only), ID and
   duplicate detection, date parsing edge cases, text detection, column caps.
2. **Development probes** on corpus_v1 **design** datasets only (fold 0), never the confirmation 57.
3. **Feature-type set `corpus_fe_v1`** (new, needed for D and T): public tables with real date and/or
   text columns, chosen by a rule fixed before any result: for example the multimodal AutoML benchmark of
   Shi et al. (2021) and OpenML datasets whose original files contain date or string features; 500–200,000
   rows; licence checked per dataset. Owner approval needed before downloading.
4. **Decision rule** (fixed in the pre-registration, before any result):
   - on `corpus_fe_v1` at 120 s vs AutoGluon 1.4.0: more wins than losses and median > 0;
   - on the corpus_v1 confirmation 57 at 120 s vs V5.5.1: no harm (wins ≥ losses and median ≥ −0.1%),
     because C and P also change clean-table runs.
5. If it passes: freeze, then the 300 s run and B0 as for V5.5.

## Decisions for the owner

1. Approve building `corpus_fe_v1` (dataset downloads, licence check per dataset).
2. T2 sentence embeddings: allow a small pretrained text model (licence permitting), or TF-IDF only.
3. Whether the "no harm" check on the confirmation 57 is acceptable (it re-runs the 26 reference datasets at
   120 s), or a fresh sealed set should be built first; a fresh set is needed for a general claim anyway.

## Path to the main app

The production engine already has replay-only feature views with a datetime component
(`backend/automl/v6/feature_views.py`) and a text branch skeleton (`backend/branches/text_branch.py`). If V5.6
passes, C and D map onto those contracts; T and P would need new view kinds. Porting is a separate,
authorized step.

## Owner decision 1 (2026-11-01): datasets approved "licence permitting" → `corpus_fe_v1`

Fixed in `docs/research/corpus_fe_v1.json` before any model was run on these data. Source: UCI Machine Learning
Repository, every page checked as **CC BY 4.0** (commercial use allowed with attribution). Excluded: the
multimodal AutoML benchmark of Shi et al. (2021) — its versions are CC BY-NC-SA (non-commercial); Kaggle
sets (per-dataset terms, login-gated). Raw files are in the ignored `artifacts/research_data/corpus_fe_v1/raw/`
with sha256 in the manifest.

| Kind | Datasets (task) |
|---|---|
| Text | Druglib reviews (regression), recipe reviews (binary), SMS spam (binary), sentiment sentences (binary) |
| Text + date | news popularity, Facebook (regression), news aggregator, 50k sample (multiclass) |
| Date | bike sharing hourly (regression), Seoul bike (regression), metro traffic (regression), appliances energy (regression), air quality CO (regression), occupancy (binary) |

Targets, dropped leak columns (e.g. bike `casual`/`registered`, news-aggregator `STORY`) and row rules are in
the manifest. Limits: 12 datasets is a small set, so results are indicative, not a general claim; dates are
mostly regression and text mostly binary. Next (implementation phase): load these into the harness as local
parquet with the same 3-fold split rule.

## What other AutoML systems do before modelling (checked 2026-11-01, owner question)

Sources: AutoGluon 1.4.0 source (`autogluon.features.generators`, model preprocessing in `tabular/models`),
FLAML 2.6.0 source (`flaml/automl/data.py`), LightAutoML transformer docs, MLJAR golden-features docs; H2O and
auto-sklearn from their documented defaults.

| Step | V5.5 | AutoGluon 1.4.0 | FLAML | Others |
|---|---|---|---|---|
| Constant columns | kept | dropped | dropped | H2O drops (`ignore_const_cols`) |
| ID-like / all-unique text columns | kept | dropped (category with > 99% unique, unless text) | dropped (all-unique strings) | — |
| Duplicate columns | kept | dropped | — | — |
| Rare categories | one-hot groups < 10 rows (linear, KNN, neural) | categories seen once → missing | — | auto-sklearn coalesces minority levels |
| Missing numbers | trees native; median impute elsewhere | trees native; median impute for NN/linear | median impute | LightAutoML adds missing flags |
| Infinite values | **not handled** | → missing | — | LightAutoML `FillInf` |
| Skewed numbers | quantile-normal (linear, KNN); robust scale + clip (neural) | quantile-normal for \|skew\| > 0.99 (NN, linear) | — | auto-sklearn searches scalers |
| High-cardinality categories | target encoding > 255 levels (HGB only) | NN embeddings ≥ 4 levels, ≤ 100 levels kept | label codes | LightAutoML out-of-fold target and frequency encoding |
| Dates | **category** if text; epoch if datetime type | parses date strings → epoch + year, month, day, weekday | year … quarter (datetime type only) | LightAutoML seasons + differences to a base date |
| Text | **category** | 1–3-gram counts (min 30 docs, ≤ 10,000) + word/char/symbol counts | category | LightAutoML TF-IDF or embeddings; MLJAR TF-IDF |
| Interactions | none (level 2 uses predictions) | none | none | MLJAR golden features: pair ratios/differences scored by depth-3 trees, keep 5–50; LightAutoML category crosses; AutoGluon 1.6.3 TabPrep |
| Feature selection | none | none | none | MLJAR random-feature filter; auto-sklearn selectors and PCA in its search |
| Rare classes | harness requires ≥ 15 rows per class | duplicates rare-class rows so every fold sees them | — | — |
| Class imbalance | none (metrics are AUC and log loss) | none by default | none | H2O, auto-sklearn: optional weighting |
| Outlier rows | kept | kept | kept | none removes rows |

Earlier evidence to keep in mind: Core V1's deterministic arithmetic feature search had no measurable effect on
the dev suite (`core_foundation_preregistration.md` Amendment 2: p = 0.84 classification, 0.25 regression),
so P must earn its place on its own result, not on AutoGluon 1.6.3's choice.

## Additions to V5.6 from this comparison (same evaluation as above)

| ID | Addition | Why |
|---|---|---|
| R0 | **Robustness**: ±infinity → missing; rows with a missing target dropped (recorded); a class with fewer rows than CV folds is duplicated inside training folds only (AutoGluon's rule) or the run falls back to holdout | Real uploads crash or mis-split today; no score risk on clean tables |
| R1 | **Numbers stored as text** ("1,234", "12%", "$5", "1.5e3") parsed when ≥ 95% of non-missing values parse | Excel/CSV exports; today they become categories |
| N1 | **Missing-value flags** for linear, KNN and neural inputs (trees keep native handling) | Non-tree models lose the "was missing" signal; this is the old V5.2 F1 restricted to non-tree models |
| N2 | **Out-of-fold target encoding** for categories with > 50 levels in linear, KNN and neural inputs (instead of wide one-hot) | Memory and quality on high-cardinality columns |

C (cleaning), D (dates), T (text) and P (TabPrep-lite) stay as planned. AutoGluon's detection rules are a
reference: text = object column with > 1% unique values and ≥ 3 words on average; date strings = object
column that is not numeric and parses as dates in ≥ 20% of a 500-row sample. FLAML only expands columns that
already have a datetime type.

## Implementation record (2026-11-01, before any V5.6 run)

Owner: "start code … you can use the GPU for V5.6; we are looking for accuracy and performance, not time, at
least for now." Files: `backend/automl/v6/research_prep_v5_6.py` (table preparation),
`backend/automl/v6/research_core_v5_6.py` (core, built from V5.5.1), `tools/research/corpus_fe.py` (loader for
`corpus_fe_v1`), options `vixana_core_v5_6` in `docs/research/corpus_options*.json`. Harness registration waits
for B0 to finish.

Choices made while coding (differences from the plan above):
- C keeps numeric ID-like columns (a row index often carries a time trend; AutoGluon and FLAML keep them);
  only all-unique non-text string columns are dropped. Columns that come out constant after preparation are
  dropped too.
- D tries month-first and day-first parsing and keeps the better one (e.g. Seoul bike uses dd/mm/yyyy);
  timezones are converted to one UTC clock.
- T adds, besides the SVD of word + character TF-IDF and the simple counts, **out-of-fold linear-model scores**
  on the TF-IDF (LightAutoML-style): one log-odds column (binary), log-probabilities (multiclass) or one value
  (regression). Training rows get 5-fold out-of-fold scores; evaluation rows get the full-data model's score.
- P is implemented without the "keep the best 64 columns" step (8 numerics → 112 pair columns, plus crosses
  and group means); selection is the follow-up if P helps.
- Both tasks run the V5.6 core; regression uses the `@max2` settings, which the V5.6 configuration reproduces
  with the new options off (checked: same defaults as V5.3).
- G (GPU): `device: "cuda"` runs TabICL with 4 internal members, the neural networks and XGBoost on the
  GTX 1650 (4 GB). The TabICL time projection is divided by a provisional GPU speed-up of 8 and multiplied by
  the member count; R4's hard cap bounds any error. GPU runs use a separate environment
  (`artifacts/venvs/gpu`, CUDA PyTorch), never the one the benchmarks run in. Only one GPU exists, so GPU
  runs go one lane at a time. **Any comparison with AutoGluon must state that Vixana used a GPU and
  AutoGluon did not.**
- Configuration for the first test: classification = V5.5 classification + N1 + N2 (50 levels) + P + GPU +
  TabICL 4 members; regression = `@max2` + N1 + N2 + P + GPU.

## First result (2026-11-01): V5.6 on the 26 reference datasets, 120 s — **V5.6 used the GPU, AutoGluon did not**

Configuration as above, `device=cuda` (GTX 1650) on all 78 cells, mean prep 1.2 s, no failed cells. The 26 are
plain OpenML tables, so the date/text parts of the prep had almost nothing to do here; corpus_fe_v1 is the real
test of V5.6.

| Comparison | Won/lost | Regression | Binary | Multiclass | Median rel. |
|---|---|---|---|---|---|
| V5.6 vs AutoGluon 1.6.3 | 15/11 | 3/5 | 3/4 | 9/2 | +0.23% |
| V5.6 vs AutoGluon 1.4.0 | 16/10 | 5/3 | 3/4 | 8/3 | +0.26% |
| V5.6 vs V5.5 | 14/12 | 2/6 | 3/4 | 9/2 | +0.02% |
| V5.6 vs V5.5.1 | 15/11 | 3/5 | 4/3 | 8/3 | +0.03% |

Reading: head to head V5.6 and V5.5.1 are about even (8 datasets better and 7 worse by more than 1%, the
largest swing a loss: 44980 −38%). V5.5.1 is better against AutoGluon (17/9 vs 15/11) and has no large losses
to V5.5, so it stays the safer configuration on these clean numeric tables. The new steps help some datasets
and hurt others, which points to keeping each one only when cross-validation shows a gain.
