# Fix generality audit (vs_autogluon_v1 loss reviews)

RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED. Owner rule (2026-11-04): fixes must be general improvements, "not just to
bypass this task for the sake of making Vixana the best of all".

**Rule for adoption.** A fix enters a frozen version only if:

1. its trigger is a general property of the data (size, shape, column type), never a dataset name or id;
2. its false-positive rate is checked on every table available (all stage tables and the dev suite);
3. it helps, or at least does not hurt, on data other than the lost task: the dev suite, or the generality set
   `gen_v1.json` (fresh OpenML tables with the targeted trait, outside every benchmark and reserve, written before
   any run) when the dev suite lacks the trait;
4. the lost-task re-check (Amendment 2) is reported apart, as a repair check only.

A fix that turns a lost task but is neutral or harmful on the generality evidence is rejected.

## Fixes so far

| Fix | In | Trigger (general rule) | Where it fires | Evidence beyond the lost task | Lost-task re-check (post-hoc) | Status |
|---|---|---|---|---|---|---|
| Small-data guard | V5.7.1, G1.1+ | classification < 400 training rows | small tables | small_dev_v1 (dev suite cut to 50/200 rows) | — | adopted earlier, dev-backed |
| Scaled batch + TabM net (nn_fix) | G1.2 | < 5,000 rows (TabM), batch from row count | small/medium tables | mlp_batch_dev: classification n16_tabm 30 won / 4 lost (median +3.5%); regression partial 16/1 | V5.7.2 full system FAILED its re-check | **removed from the freeze, queued for the next cycle** (no system check; inert in Stage L: batch = 256 at ≥ 10k rows) |
| Kumo row guard | G1.2 | projected Kumo time (30 s + 1.8e-4·rows·cols) > 0.9 × lane share | wide or long tables | timing model fitted on GPU smoke runs and Stage M shapes; it only prevents timeouts (no accuracy claim) | USPS +20.5% vs AutoGluon best | **kept as a timeout guard** (evidence: USPS, where G1.1's Kumo timed out and the guard cut it to 2,864 rows); no accuracy claim |
| Lane TabICLv2 < 1,000 rows | G1.2 (@tabicl1k) | classification/regression < 1,000 rows | small tables | **none** | small gains, FAILED | **removed from the freeze, queued for the next cycle** (no system check; never fired in Stage L) |
| CPU TabICL out-of-fold | V5.7.3 | classification < 1,000 rows | small tables | dev vs V5.7.1 (16 cells, 250 rows): 9 won / 6 lost, median +0.09%; log loss mostly better (up to +6.6%), ROC AUC mostly worse (to −1.7%) | seeds fixed, heart-c not | **REJECTED** on gen_v2 (fresh, log loss, cuts 250/800: 6/3 worst −3.24%; 5/5 median −0.04% worst −31.81%) |
| Bagged selection | V5.7.4 / G1.3 | < 1,000 rows | small tables | dev: lost 12 of 16 | — | **rejected** |
| Bagged TabICL test | V5.7.3@bagtest | as V5.7.3 | small tables | dev: neutral (8/5, median 0) | FAILED | **rejected** (no gain) |
| Numbers inside text (T10) — **REJECTED at screen** (3 fresh tables: ET 1/2, LightGBM 2/1; needs all 3 not worse) | V5.7.5 | ≥95% of a text column parses as unit number / range / JSON list; strict unit rule | 2 of 60 stage tables, 0 dev tables | **none yet** — dev suite lacks the trait; generality set `gen_v1` (trait `units`) being drawn | Indicators_of_Anxiety +26.4% | **pending generality check** |
| Regression ExtraTrees defaults (T11) — screen passed (21 clean tables 14/7, +1.50%) but **REJECTED at the system-level check** (21 tables 8/6, median +0.00%, worst −14.65%; needs ≥ 13 wins and no table below −2%) | V5.7.6 | regression | all regression tables | et_dev_v1 / gen_study_v1 **superseded**: they fed `prepare()` inputs (target encoding, missing indicators) that no benchmarked version uses; re-measured on the real input path in `fix_study_v1` (running) | ae_price −16.6% → −1.5% (full system, valid) | **pending fix_study_v1** |
| Ordinal codes for >32-level categories | — | — | — | — | — | **dropped: moot.** Benchmarked versions run with `feature_prep` off, so Extra Trees already sees ordinal codes for every category; the target encoding existed only in my study script |

| Automatic feature generation (T9) — **REJECTED at screen** after the copy audit (16/15 with 3 invalid gen_v1 tables; 14/15 without; 14/14 also without the non-firing text table) | not adopted | ≤ 30 features | narrow tables | `fix_study_t9_v1` (running): LightGBM alone, plain vs generated features, dev + gen_v1 | — | **pending** |

**Correction 2 (11-04).** The superseded et_dev_v1 gave classification Extra Trees min_samples_leaf 2, which the
core never uses (`research_core_v2.py:162`: max_features "sqrt", min_samples_leaf 1). Its line "min_samples_leaf 1
ruins classification log loss" compared against a non-core arm and is withdrawn. Classification is unchanged.

**Review rules (reviewer session, 11-04).** A model-alone study only screens an idea. Adoption also needs a
system-level check (new version vs prior version, 300 s, on dev + gen_v1 tables where the fix fires), reported in its
own column. Fixes tried so far: 11; rejected 2; dropped as moot 1; adopted with full evidence 0 beyond V5.7.1's guard.
T12 (no CV above 30k training rows) is the next structural item before XL.

**Correction (11-04).** The explainer session found, and the code confirms, that missing-value indicator columns and
target encoding for Extra Trees exist only behind `feature_prep`, which is off in every benchmarked version
(`research_core_v5_7.py:585`). My first studies called `prepare()` directly and so measured a path the benchmark
never runs. Those results are moved to `docs/research/superseded/`; `fix_study.py` re-measures each fix on the real
path.

## Consequence for the versions

G1.2 and V5.7.3 already ran Stage L with two unproven parts (lane TabICL < 1,000 rows; CPU TabICL OOF). Stage L's
tables have ≥ 10,000 rows, so neither part fired there: the Stage L results are unaffected. Both parts are checked on
dev data before XL; a part that fails is removed from the version that runs XL.
