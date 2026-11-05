# Core V5.4 — pre-registration

RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED. Written 2026-11-01, before any V5.4 code or result.

## Owner direction

"take long time thinking and planning and when you got a good hypothesis for a stronger v5.4 than
autogluon that wins in short and long time then go for implementing it … do not retest max2, just
autogluon and v5.4 when the time comes … inspect [AutoGluon's] code for starting points".

## Evidence (what AutoGluon actually does, and where it wins)

AutoGluon 1.4.0 source (`artifacts/venvs/autogluon`), `best_quality` as run in our benchmark
(dynamic stacking off):
- Every model is bagged: k = min(8, max(5, n/10)) folds, and predictions are the **average of the fold
  models** (no full-data refit).
- One extra stack level (`num_stack_levels` 1). Level 1 gets remaining_time / levels × 1.333 (about
  2/3 of the time); level 2 the rest. Level-2 models see the **original features plus the level-1
  out-of-fold predictions** (`use_orig_features` True), from the top base models per type (1 per type
  below 1,000 rows, rising to 12 at 50,000).
- `WeightedEnsemble` = greedy ensemble selection with replacement, 25 rounds, over the last level.

Leaderboards of four 300 s AutoGluon runs on reference datasets it wins (fold 0; lower is better):

| Dataset | Best level-1 | Best level-2 | Winning level-2 model |
|---|---|---|---|
| jungle_chess | 0.367 (CatBoost) | **0.170** | FastAI neural net on features + L1 OOF |
| optdigits | 0.051 (LightGBM-XT) | **0.039** | FastAI neural net on features + L1 OOF |
| naval_propulsion | 0.00041 (LightGBM-XT) | **0.00034** | LightGBM on features + L1 OOF |
| vowel | 0.134 (FastAI NN) | 0.103 (weighted L2 blend) | — |

V5.3 had no such level: `stack~linear` (L1 predictions only) and `stack~lightgbm` (5,000+ rows only);
never a neural stacker. LightGBM with `extra_trees=True` (AutoGluon's "LightGBMXT") is its best
level-1 booster on three of the four; V5.3's first pass has no such default.

## Hypotheses (V5.4 = `@max2` + the following; new module `research_core_v5_4.py`)

| ID | Hypothesis | Design (fixed now) |
|---|---|---|
| H1 | A real second level — neural and boosted stackers on original features plus level-1 OOF predictions — is AutoGluon's main advantage and closes most of the multiclass gap at both budgets. | After level 1: take the top 6 completed level-1 candidates by OOF score, at most 2 per family. Stack features = their OOF predictions (classification: log-probabilities; regression: on the fitting scale); test-time inputs = their bagged test predictions. Level-2 candidates, cross-validated on the **same folds**: `l2~mlp` (the V5.3 neural net on original features + stack features), `l2~lgbxt` (LightGBM `extra_trees` on original features + stack features), `l2~linear` (linear model on stack features only). Level-2 members predict with their **fold models (bag)**, never a refit, so training and test inputs match. Final ensemble selection runs over level 1 ∪ level 2. |
| H2 | LightGBM in extra-trees mode is a stronger, more regularised level-1 booster on many datasets. | `lightgbm#xt` (`extra_trees=True`, otherwise the default) joins the screen. |
| H3 | Level 2 needs a guaranteed share of the time; AutoGluon gives it about 1/3. | With H1 on: level 1 (screen + CV) ends at 55% of the internal budget; level 2 runs until 85%; ensemble selection, refits and extra seeds use the rest (unchanged rules). |

Regression keeps the `@max2` path unless the level-2 result says otherwise (owner, max4 round): H1–H3
are evaluated per group, and a group where V5.4 loses to `@max2`-equivalent behaviour is switched off
for that group before the final test.

## Procedure

1. Implement in a new module; V5.2 and V5.3 code stay unchanged.
2. Development probes on fold 0 of reference and design datasets (not the final test).
3. Review the implementation for adjustments (owner request), recorded here as amendments before the
   final test.
4. **Final test (owner: "just autogluon and v5.4")**: all 57 corpus_v1 confirmation datasets, V5.4 at
   120 s and 300 s, against AutoGluon at the same budgets (existing AutoGluon receipts reused: 57 at
   120 s, 26 at 300 s; AutoGluon at 300 s run on the other 31). Lenient rule, per group, wall time
   reported. B0 afterwards if V5.4 wins.

**Caveat stated up front:** the 57 confirmation datasets were used during V5.3 development, so the
final test is not untouched. A general claim still needs a fresh sealed set.

## Amendment 1 (2026-11-01, development probes; before any multi-fold V5.4 result)

Fold-0 probes at 120 s (8 reference datasets; not the evaluation):
- `@a` (= H1–H3 on `@max2`): level 2 helped jungle_chess and red_wine but starved level 1 (on mfeat-pixel
  only two level-1 models finished CV); worse than `@max2` on 6 of 8.
- `@b` = `@a` + `bag_only` (every member predicts with its fold models, AutoGluon-style; no refits or extra
  seeds), no repeated CV, level 1 to 60%, level 2 to 97%, screen 15%: beat AutoGluon's 120 s fold-0 score
  on car, mfeat-pixel and kin8nm, but vowel collapsed (0.193) because the short screen never trained the
  neural net.
- `@c` = `@b` + `neural_priority` 0.3 (the network is CV'd first with a reserved share): vowel 0.151.
- `@d` = `@c` with 5 instead of 8 folds on small data: worse on 4/4; not pursued.
Single-fold differences are within run-to-run noise, so tuning stops here. **`@e` = `@c` with
`neural_priority` 0.5** (about the network time `@max2` had) is run on all 3 folds of the 26 reference
datasets at 120 s and compared with AutoGluon and `@max2` (existing receipts).

## Amendment 2 (2026-11-01, owner: "if it beats autogluon go for the benchmark"; before the `@e` result)

**Decision rule, fixed now:** `@e` beats AutoGluon at 120 s on the 26 reference datasets if, under the
lenient rule, it wins more datasets than it loses **and** its median relative difference is above 0.
If so, the benchmark runs without asking again, reusing nothing from V5.3 and never re-running the 26 at
120 s:
1. `@e` at 120 s on the other 31 confirmation datasets (AutoGluon 120 s receipts exist).
2. `@e` at 300 s on all 57, and AutoGluon at 300 s on the 31 (its 26 already exist), label `corpus_v1_b300`.
3. B0 with `@e` (AutoGluon B0 receipts exist).
Reported per group and overall, lenient rule, with wall time. If the rule fails, V5.4 is improved first.

## Amendment 3 (2026-11-01, owner)

"you can do them; in case failed go for debugging, searching and developing smartly out of the box and
build v5.5 (automatically in both cases, don't wait for me)". Before the benchmark: V5.4 tests, one run of
the research test file, `core_v5_4_freeze.json` (configuration `@e`, source hashes), and a smoke check at
B0 settings (credit-g 60 s; a large-data holdout path). If the decision rule fails, V5.5 is developed
without waiting, with its own pre-registration.

## Amendment 4 (2026-11-01, owner): comparator version

The comparator stays **AutoGluon 1.4.0** (`best_quality`, CPU) for this benchmark. Latest stable is 1.6.3
(2026-09-18); its headline gains are in GPU foundation-model presets, which Vixana's CPU-only constraint
excludes. Whether to re-benchmark against 1.6.3 `best_quality` (CPU) is decided after the 1.4.0 result.
Any claim from this benchmark names the version: "vs AutoGluon 1.4.0".

## Result 1 (2026-11-01): `@e` at 120 s on the 26 — decision rule fails

`v5_4_e_vs_autogluon.json`, `v5_4_e_vs_vixana_core_v5_3_max2.json`; 78 runs, no failures.

| Group | vs AutoGluon won/lost | median | vs `@max2` won | median | wall (AG) |
|---|---|---|---|---|---|
| Regression (8) | 3 / 5 | −0.77% | 3 | −1.13% | 118 s (150) |
| Binary (7) | 2 / 5 | −0.01% | 3 | −0.01% | 122 s (145) |
| Multiclass (11) | 3 / 8 | −3.09% | **8** | **+3.54%** | 125 s (152) |
| All (26) | 8 / 18 | −0.55% | 14 | +0.01% | 122 s (149) |

Level 2 clearly helps multiclass over `@max2` (jungle_chess +13%, mfeat-pixel +15%, vowel +21%, car +23%,
mfeat-fourier +11%) but hurts regression (fps_benchmark −30%, naval −33%). Runs end about 22 s before the
144 s soft limit (no refits), so time is left unused. **Rule failed → V5.5 (owner Amendment 3).**
