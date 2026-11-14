# Core V5.7 — plan (2026-11-02, awaiting owner approval)

RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED. Goal (owner, 2026-11-02): Vixana first, ahead of AutoGluon 1.6.3, on an
unseen benchmark. V5.5.1 stays frozen as the pre-registered BeyondArena record (`beyondarena_v1_preregistration.md`).

## Rule that keeps the claim honest

BeyondArena results are now seen, so V5.7 is **developed on development data only** (ref26, corpus_v1 dev
tables, corpus_fe_v1) and **confirmed on a new unseen benchmark** that no Vixana version has run on. BeyondArena
per-dataset losses are not used to pick changes. An improved Vixana may be re-run on BeyondArena afterwards,
labelled "run after the V5.5.1 results were seen".

## Confirmation benchmark: amlb_unseen_v1 (draft)

The AutoML Benchmark suites 271 (classification) and 269 (regression), keeping tasks that are in none of
corpus_v1, dev_v1, B0, corpus_fe_v1 or BeyondArena (checked by OpenML id and by name, duplicates included), and
that meet the corpus_v1 size rule (500–200,000 rows, ≤ 1,000 features, ≤ 20 M cells):

**31 tasks** — 16 classification (yeast, Australian, fabert, jasmine, gina, madeline, philippine, ada, jannis,
sylvine, Satellite, helena, volkert, shuttle, Click_prediction_small, okcupid-stem) and 15 regression
(Mercedes_Benz_Greener_Manufacturing, quake, sensory, elevators, black_friday, topo_2_1, yprop_4_1,
OnlineNewsPopularity, colleges, us_crime, pol, boston, house_prices_nominal, house_16H, MIP-2016-regression).

Same protocol as BeyondArena: AMLB's official OpenML 10-fold task splits, first 3 folds, 300 s, 2 CPUs, 4 GiB,
CPU only, no network, same six systems and versions, same metrics, same analysis (average rank + Friedman,
pairwise Wilcoxon). 31 × 3 × 6 = 558 cells, about 14 hours on 4 lanes.

**Order:** the five competitors can run now on 2 lanes (their results do not depend on Vixana) while V5.7 is
developed on the other 2 lanes; their scores stay sealed until V5.7 is frozen. V5.5.1 and V5.7 run on it only
after the V5.7 freeze.

## What V5.7 changes (each kept only if it helps on development data)

1. **Dates and text (D, T, R1, C from V5.6 prep, CPU only, no GPU, no TabICL change).** V5.5.1 treats date and
   free-text columns as plain categories. Developed and checked on corpus_fe_v1 (12 UCI tables with dates and
   text), where V5.5.1 has not been tuned. The 40668 parser bug found in V5.6 is fixed first.
2. **Regression.** On the development ref26, V5.5.1 vs AutoGluon 1.6.3 is only 4/4 on regression (44972 −14%).
   Look at what AutoGluon's winning models are on those development tables and add what is missing
   (candidate: MAE-targeted ensembling and an extra boosted-tree configuration).
3. **Use the whole budget.** V5.5.1 stopped at 282 s on average of 300 s (AutoGluon used 374 s). The last phase
   should end at the budget, not well before it.

Development tests: ref26 at 120 s and corpus_fe_v1 at 300 s against V5.5.1 and AutoGluon 1.6.3; a change is
kept only when it does not lose to V5.5.1 on ref26 and wins where it targets.

## Then

V5.7 freeze → amlb_unseen_v1 (V5.5.1, V5.7 + the sealed competitor results) → analysis → owner roadmap
(app integration, repo cleanup, notebook output, paper).

## Owner approval and progress (2026-11-02)

Approved ("Approve, start"); owner also asked to study AutoGluon 1.6.3's regression path and beat it.

**AutoGluon 1.6.3 regression path (read from the installed package):** `best_quality` = the 2023 zero-shot
portfolio (`hyperparameters="zeroshot"`: NN_TORCH, LightGBM, CatBoost, XGBoost, FastAI, RF, XT configurations),
auto-stacking with bagging, weighted ensemble. For MAE it trains CatBoost with MAE loss, LightGBM with L2 loss and
L1 early stopping, XGBoost with squared error and MAE evaluation; the final ensemble is weighted by MAE. Vixana's
regression path (Core V5.3 `@max2`, which V5.5.1 runs) already covers each of these (L1 and L2 boosted variants,
portfolio, MLP, stacking, Caruana ensemble).

**Development evidence (corpus_v1 regression, 120 s, seen data):** V5.5 regression (= V5.5.1) vs AutoGluon 1.4.0
wins 13/3 on the 16 confirmation regression datasets (+1.3% median). The large losses are red_wine (−13%) and
naval_propulsion_plant (−20%), both with lattice-valued targets. Because those clean OpenML tables are mostly
won, the BeyondArena regression gap is more likely the raw-table handling (dates, IDs, text, numbers stored as
text) than the learners — which is change 1.

**Change C (lattice snapping), added to the plan:** an MAE-optimal prediction for a target that only takes
lattice values (integer ratings, counts, 0.001-step sensor values) is a lattice point; neither Vixana nor
AutoGluon uses this. Check on stored V5.5 test predictions of the development datasets (information only; the
rule itself decides on out-of-fold MAE): red_wine +15.6%, naval +24.6%, abalone +1.7%, cpu_activity +1.0%,
student_performance +0.7%, health_insurance +0.1%, fifa 0.0% — no loss on any lattice-valued regression dataset.
Implemented as `snap_lattice` in `research_core_v5_7.py` (a copy of the V5.3 code V5.5.1 runs; with the option
off it reproduces V5.5.1's regression path, so the V5.5.1 freeze is untouched).

**Runs started:** amlb_unseen_v1 competitors on lanes C and D (sealed). Development: corpus_fe_v1 at 120 s,
V5.7 (prep) vs V5.5.1 vs AutoGluon 1.6.3 on lanes A and B. The first V5.7 cells were launched before
`snap_lattice` existed; those lanes run V5.7 with preparation only (the option is off in their receipts), which
isolates change 1.

**Restart (07:00).** On News Aggregator (45k rows, a headline column) V5.5.1 was killed by the 4 GiB limit (it
treats the raw text as a category; a counted V5.5.1 failure), and V5.7's preparation took 180 s of a 120 s budget
(word + character TF-IDF, SVD and 5-fold logistic regression on all rows). V5.7 preparation now fits the SVD and
text models on at most 10,000 training rows with 3 folds (`text_fit_rows`, `text_folds`; V5.6 defaults
unchanged), ~25 s on that table. The development lanes were stopped, the V5.7 cells made with the earlier
configuration set aside (`corpus_fe_v1_quarantine_v57_preconfig`), and the lanes restarted: every V5.7
development cell now uses preparation (with the limits) + `snap_lattice`.

**Second restart (07:25).** Profiling the preparation on News Aggregator showed character n-gram tokenisation,
the text logistic regressions and per-value date parsing as the cost (108 s inside a busy cell). V5.7 options,
V5.6 defaults unchanged: character n-grams 3–5 and only up to 20,000 training rows (`text_char_min`,
`text_char_max_rows`), 300 logistic-regression iterations (`text_max_iter`), one inferred date format first
(`fast_dates`, falling back to per-value parsing unless every value parses), and the training TF-IDF matrix is
reused instead of recomputed (same values, any version). Preparation there: 108 s → 30 s on a busy CPU. The
development lanes were restarted again; the 6 V5.7 cells from the previous configuration are in the quarantine
folder. V5.5.1 is killed by the memory limit on every split of News Aggregator (counted V5.5.1 failures).

**Owner decisions (07:20).** V5.5.1 dropped everywhere ("I want to beat AutoGluon"): the development lanes now run
V5.7 vs AutoGluon 1.6.3 only (2 partial V5.7 cells moved to the quarantine folder); amlb_unseen_v1 is V5.7 vs
AutoGluon 1.6.3 only (its Amendment 1); BeyondArena: V5.7 on all 23 datasets plus AutoGluon re-run on the 9
regression datasets (owner chose all 23 for V5.7).

**Development result and freeze (09:11).** corpus_fe_v1, 120 s: V5.7 vs AutoGluon 1.6.3 won 9 / lost 3, median
+15.3%, Wilcoxon p = 0.027. Caveat found while reading it: the shared adapter gives AutoGluon text and date columns
as pandas categories, so AutoGluon's own text/date features never ran (AUC ≈ 0.5 on SMS Spam); the text-table wins
are inflated. The same adapter was used for every system's comparison in beyondarena_v1. On amlb_unseen_v1 there
are no raw text or date columns (OpenML numeric/nominal data, given to AutoGluon as AMLB does).
Ablation with preparation off (`vixana_core_v5_7@noprep` = V5.5.1 + snap_lattice): dates help on all 5 date tables
(+0.2% Bike Sharing, +5.2% Appliances, +6.3% Seoul Bike, +9.2% Air Quality, +88% Metro Traffic); text in regression
does not (Drug Reviews −4.3%, News Popularity −0.2%). **Frozen:** dates + cleaning for all tasks, text preparation for
classification only (`prep_regression: {"text": false}`), snap_lattice for MAE regression. Record:
`core_v5_7_freeze.json`. V5.7 started on amlb_unseen_v1 (lanes A/B) at 09:12; AutoGluon continues on lanes C/D.
