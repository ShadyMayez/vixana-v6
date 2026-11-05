# Confirmation benchmark amlb_unseen_v1 — pre-registration (2026-11-02)

RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED. Written before any system ran on these tasks. Owner approval
2026-11-02 ("Approve, start") of `v5_7_plan.md`.

## Purpose

The clean test of the improved Vixana (Core V5.7, developed on development data only) against the latest
AutoML systems, on tasks no Vixana version has run on. V5.5.1 runs too, so the change from V5.5.1 to V5.7 is
measured on unseen data.

## Data

AutoML Benchmark suites 271 (classification) and 269 (regression), filtered by `amlb_unseen_v1.json`:
not in corpus_v1, dev_v1, B0, corpus_fe_v1 or BeyondArena (by OpenML id and by name; 13 tasks removed by the
id/name check, each with its reason), and within the corpus_v1 size rule. **31 tasks:** 10 binary, 6 multiclass,
15 regression. Splits: the official OpenML task splits AMLB uses, repeat 0, folds 0–2. Metrics as in every
earlier comparison: binary ROC AUC (minority class positive), multiclass log loss, regression MAE (AMLB itself
reports RMSE for regression; that is not the primary metric here).

## Systems, resources

Exactly as `beyondarena_v1` including its four amendments (`amlb_unseen_options.json`): AutoGluon 1.6.3,
FLAML 2.7.0, H2O AutoML 3.46.0.12, LightAutoML 0.4.2, mljar-supervised 1.3.2, plus Vixana Core V5.5.1 (frozen)
and Vixana Core V5.7 (added at its freeze, its configuration recorded then). 300 s, 2 CPUs, 4 GiB, CPU only,
no network, 1,800 s hard wall. 31 × 3 × 7 = 651 cells.

## Order and sealing

1. The five competitors run first on two lanes while V5.7 is developed on the other two.
2. **Sealed:** no competitor score on these tasks is looked at or used until V5.7 is frozen (only PASS/FAIL
   status is checked, to catch adapter bugs as in beyondarena_v1). Adapter fixes follow the same amendment rule.
3. After the V5.7 freeze: V5.5.1 and V5.7 run, then the analysis.

## Analysis (fixed now)

As beyondarena_v1: per task the mean over 3 folds; failed cell → worst score on that fold plus a failure count;
average rank of the systems (V5.7 and V5.5.1 each ranked against the five competitors, and all seven together)
with the Friedman test; pairwise V5.7 vs each system (won/lost, median relative difference, Wilcoxon); by task
type; wall times. "First" needs the best average rank; "significantly" needs Wilcoxon p < 0.05.

## Known limitations

31 tasks; 3 folds; 5 minutes and 2 CPUs per run (AMLB standard is 1 h and 8 CPUs); 4 GiB per cell; research only.

## Amendment 1 (2026-11-02 07:20, before any score was looked at) — owner decision

Owner: "I don't care about V5.5.1 … I want to beat AutoGluon … make it V5.7 vs AutoGluon." The systems are now
**Vixana Core V5.7 and AutoGluon 1.6.3 only**; V5.5.1 does not run. FLAML, H2O, LightAutoML and mljar were stopped
after 2 completed cells each (kept, unused; 2 partial mljar cells moved to `amlb_unseen_v1_quarantine_stopped/`).
31 × 3 × 2 = 186 cells. Analysis: V5.7 vs AutoGluon — datasets won/lost, median relative difference, Wilcoxon
signed-rank p-value, by task type, failures and wall times. "Beats AutoGluon" needs more datasets won and a
positive median; "significantly" needs Wilcoxon p < 0.05. Everything else as above.

## Amendment 2 (2026-11-02 09:12) — V5.7 frozen, before any score on these tasks was looked at

Vixana Core V5.7 frozen (`core_v5_7_freeze.json`, options key `vixana_core_v5_7` added unchanged to
`amlb_unseen_options.json`); it starts now on lanes A/B. AutoGluon's PASS/FAIL status only was checked so far. The
data here are OpenML numeric/nominal tables (no raw text or date columns), passed to AutoGluon as pandas categories
for nominal columns, as AMLB does.

## Amendment 3 (2026-11-02 10:50, owner: "Yes, queue them") — before any score on these tasks was looked at

To make this the paper's main benchmark, FLAML 2.7.0, H2O AutoML 3.46.0.12, LightAutoML 0.4.2 and mljar-supervised
1.3.2 are resumed on all 31 tasks with the beyondarena_v1 settings and adapter amendments (`amlb_unseen_options.json`;
their 2 cells each from the first start are kept, as the settings are identical). They run after the V5.7 vs
AutoGluon cells and the BeyondArena re-run. Analysis: the Amendment 1 V5.7 vs AutoGluon result stands as the
primary comparison; the six-system table (average rank, Friedman test, V5.7 pairwise Wilcoxon, as in the original
section "Analysis") is reported alongside it (`tools/research/v5_7_report.py amlb6`).

## Primary result (2026-11-02 13:05) — Vixana Core V5.7 vs AutoGluon 1.6.3, analysis as pre-registered

All 186 cells (31 tasks × 3 folds × 2 systems) passed; 0 failures. Setting: 300 s budget, 2 CPUs, 4 GiB, CPU only,
no network, AMLB's official folds 0–2. Numbers: `v5_7_amlb_results.json` (`tools/research/v5_7_report.py amlb`).

| System | Avg rank | Tasks 1st | Failed cells | Mean / max wall (s) |
|---|---|---|---|---|
| **Vixana Core V5.7** | **1.16** | **26** | 0 | 295 / 365 |
| AutoGluon 1.6.3 | 1.84 | 5 | 0 | 370 / 816 |

V5.7 vs AutoGluon 1.6.3: won 26 / lost 5, median relative difference +0.95% (V5.7 better), Wilcoxon p = 0.00026.
By type: binary 7/2 (+0.18%, p = 0.16), multiclass 6/1 (+0.80%, p = 0.16), regression 13/2 (+1.44%, p = 0.004).
Losses: helena −4.2% (log loss), colleges −2.8%, philippine −1.2%, us_crime −0.3%, ada −0.1%.

**Reading by the fixed rules (Amendment 1):** V5.7 wins more tasks with a positive median, so it beats
AutoGluon 1.6.3 on this unseen benchmark, and the difference is significant (p < 0.05). By type, only
regression is significant on its own (binary and multiclass have 9 and 7 tasks). This is a 5-minute, 2-CPU
setting, not AMLB's 1 h / 8 CPUs; AutoGluon ran over its budget on average (370 s), V5.7 did not (295 s).
The six-system table follows when the other four systems finish (Amendment 3).

## Note (2026-11-02 17:05, not an amendment) — mljar timeout on fabert

mljar-supervised 1.3.2 hit the 1,800 s hard wall on fabert (split 1). Its own files show 12 models finished by
16:37:44 (3 minutes in), then its Golden Features step started at 16:37:59 and nothing more was written. This is
the same behaviour recorded in beyondarena_v1 (note of 2026-11-01 22:45): mljar's feature-generation step does
not respect its total time limit. It is the system's own behaviour, so the cell stays a counted mljar failure
(worst score on that split) and is not re-run. Split 0 of the same task passed in 370 s.
Split 2 of fabert timed out the same way. gina (split 1) timed out too: 4_Linear_GoldenFeatures was its last output
at 17:16:48, then nothing until the 1,800 s wall. Any further mljar timeout with the same signature (a Golden
Features model as the last thing written) is counted the same way. Each one is listed and checked in the final
six-system analysis.

## Six-system result (2026-11-03 01:40, Amendment 3)

All 31 tasks × 3 folds finished at 01:21 for all six systems. Analysis by `python3 -m tools.research.v5_7_report amlb6`.
Results are in `docs/research/v5_7_amlb6_results.json`. Friedman p = 6e-12.

| System | Avg rank | Tasks 1st | Failed cells |
|---|---|---|---|
| **Vixana Core V5.7** | **1.55** | **18** | 0 |
| AutoGluon 1.6.3 | 2.74 | 5 | 0 |
| mljar-supervised 1.3.2 | 3.73 | 5 | 8 |
| LightAutoML 0.4.2 | 4.03 | 2 | 0 |
| FLAML 2.7.0 | 4.08 | 1 | 0 |
| H2O AutoML 3.46.0.12 | 4.87 | 0 | 0 |

V5.7 vs each system:
- AutoGluon: 26/5, +0.95%, p = 0.0003.
- mljar: 25/6, +1.40%, p = 0.004.
- LightAutoML: 29/2, +1.38%, p = 1e-07.
- FLAML: 27/4, +4.65%, p = 2e-07.
- H2O: 31/0, +5.20%, p = 9e-10.

V5.7 is first in each task type: binary, multiclass and regression.

mljar failed 8 cells: fabert 1–2, gina 1–2, Mercedes_Benz_Greener_Manufacturing 0–2 and topo_2_1 2. Each was
checked against the signature above: an empty `*_GoldenFeatures` model folder was the last thing written,
followed by the 1,800 s wall. All 8 are counted failures.

**Reading by the fixed rules:** V5.7 is first of six and significantly better than every other system.
