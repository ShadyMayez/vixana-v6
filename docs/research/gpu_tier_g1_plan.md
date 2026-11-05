# Vixana GPU tier G1: design plan (draft for owner approval)

RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED. Drafted 2026-11-03. Nothing here is built yet; building starts only after
the owner approves this plan (and the decisions in section 8).

## 1. Goal and the claim we want to earn

**Claim target:** "Vixana G1 (V5.7 core + commercial tabular foundation models) beats AutoGluon 1.6.3 `extreme`
on unseen data, on the same GPU, the same CPUs and the same time budget."

- AutoGluon's GPU edge is its foundation-model (FM) tier. Its commercial `extreme` preset runs Nori, TabICLv2,
  TabDPT-Turbo and a TabPrep LightGBM (see memory `gpu-fm-licenses`). Its stronger `noncommercial` preset adds
  TabPFN-3, which nobody can sell, so it is not our target.
- On CPU, V5.7 already ranks first of six on AMLB unseen (1.55 vs AutoGluon 2.74) and first on BeyondArena.
  G1 keeps that core unchanged and adds a GPU lane on top.
- Only models whose weights are commercially usable. No TabPFN in any version (owner rule).

## 2. Members (from the GPU smoke test, `GPU_SMOKE_V1.md`)

| Member | Licence | In AutoGluon 1.6 extreme? | Role in G1 |
|---|---|---|---|
| Kumo-Tabular S / M / L | OpenMDW-1.1 | **No** | Main FM. Best on 3 of 5 smoke tables. Size chosen by budget and VRAM |
| TabICLv2 | BSD-3 | Yes | Second FM. Best on the other 2 smoke tables |
| TabDPT 1.3 (Turbo if its weights are clean) | Apache-2.0 | Turbo: yes | Third FM, cheapest on VRAM (0.6 GB) |
| Nori-30M | Apache-2.0 | Yes | Regression only. Out of memory at 10k rows on 4 GB, so only on GPUs with 16 GB or more, and only if the dev ablation keeps it |
| V5.7 CPU core | ours | n/a | Unchanged: GBDTs, linear, KNN, TabM/RealMLP-style nets, stacking |

Kumo is the one strong model AutoGluon does not have. Everything AutoGluon `extreme` has, G1 has too (or a
licence-clean equivalent), so the difference comes down to Kumo plus how we combine the members.

## 3. Where G1 should beat AutoGluon (the design bets)

1. **Kumo-Tabular**, which AutoGluon 1.6 does not ship.
2. **Our prep in front of the FMs:** V5.6/V5.7 date and text features, out-of-fold target encoding for
   high-cardinality categoricals, and a feature cap (top features by LightGBM gain) for FMs with column limits.
   AutoGluon feeds its FMs mostly raw tables.
3. **CPU and GPU in parallel:** the GPU lane fits the FMs while the CPU lanes run the V5.7 core, so the FMs come
   almost free in wall time. AutoGluon fits its models one after another.
4. **FMs inside our ensemble, not next to it:** FM out-of-fold predictions join greedy (Caruana) ensemble
   selection and feed the `stack~lightgbm` / `stack~linear` second level as extra features. The out-of-fold
   score decides per dataset whether an FM is used at all.
5. **Metric-aware FM outputs:** Kumo predicts 999 quantiles, so G1 takes the median for MAE and the mean for
   RMSE. V5.7's lattice snap and per-member temperature (log loss) apply to FM members too.
6. **Optional, phase 2:** per-dataset fine-tuning of TabICLv2 when the budget leaves room. Kept only if the dev
   ablation shows a gain.

## 4. Architecture

- **New module `backend/automl/v6/research_core_g1.py`**: `CoreG1Config` = V5.7's config plus GPU options, each
  off by default, so G1 with every GPU option off reproduces V5.7 exactly (the same convention as every
  version since V5.2).
- **New module `research_fm_members.py`**: one adapter per FM with the same `fit` / `predict` /
  `predict_proba` interface. It loads checkpoints from `artifacts/models/` only (no network), predicts in
  chunks of 500 rows (the fix that let Kumo large run on 4 GB), and on running out of memory steps down:
  smaller context, then smaller Kumo size, then skip that member. A skipped member is noted, never a failed run.
- **Out-of-fold predictions for FMs:** FMs learn in context, so "fitting" a fold just means using the other
  folds as the context. The same CV folds as the V5.7 core, so FM and CPU members are scored on the same rows.
- **Large tables:** context subsampling (stratified for classification) above a cap set by VRAM (about 10k rows
  on 4 GB, 50k or more on 24 GB). More than 10 classes: Kumo uses its own ECOC; for the other FMs, verify each
  one's handling in M1 and skip the FM if it has none.
- **Scheduling:** one GPU worker process runs the FM queue. The CPU core runs as now. Both stop at the same
  deadline; ensemble selection waits for both. If the GPU is absent or fails, G1 falls back to V5.7 exactly.
- **Environment:** G1 runs only in the separate GPU venv (`artifacts/venvs/gpu`). The environment the CPU
  benchmarks run in is not touched. The isolated harness needs GPU device access added for G1 cells only.

## 5. Development on the GTX 1650 (no heavy tests)

- Develop on the already-seen dev data (corpus_v1 / dev_v1), small budgets, small contexts. Following the
  "develop, don't test" rule: no full benchmark runs while building.
- One light ablation on dev data, each option on and off: each FM, Kumo size, FMs in Caruana only vs in the
  stack too, prep in front of FMs vs raw, Nori (if it fits). The ablation decides the frozen configuration.
- No unseen benchmark result is used to choose the architecture.

## 6. Evaluation (after G1 is frozen)

- **New unseen benchmark `gpu_unseen_v1`:** tasks chosen by a written rule before any system runs, and
  excluding every task in corpus_v1, dev_v1, B0, corpus_fe_v1, BeyondArena and AMLB unseen v1 (by OpenML id and
  by name). A preregistration file fixes the tasks, folds, metrics and analysis first, as for AMLB unseen.
- **Systems:** G1, AutoGluon 1.6.3 `extreme` (commercial preset), and V5.7 CPU (to show what the GPU lane adds).
- **Hardware:** a rented 24 GB GPU (for example an RTX 4090, L4 or A10), with every system on the same machine,
  the same CPUs and the same budget. AutoGluon gets the GPU through its own `num_gpus` setting.
- **Analysis:** the same as AMLB unseen: average rank, Friedman, pairwise Wilcoxon, wins/losses, median relative
  difference; a failed cell gets the worst score on that split.
- **Rough cost** (an estimate, rental prices vary): about 40 tasks × 3 folds × 3 systems. At 10 minutes per
  cell that is about 60 GPU-hours, roughly $25–$50. At AMLB's standard 1 hour per cell it is about 360
  GPU-hours, roughly $150–$300.

## 7. Milestones and go/no-go

| Step | What | Where | Go/no-go |
|---|---|---|---|
| M0 | Owner approves this plan and the section 8 decisions | – | – |
| M1 | FM adapters, OOF, OOM step-down, >10-class check; check TabDPT-Turbo weights and licence | GTX 1650 | All three FMs give OOF predictions on dev tasks |
| M2 | G1 core with the parallel GPU lane, light dev ablation, freeze G1 | GTX 1650 | G1 with GPU off reproduces V5.7; freeze file written |
| M3 | Write `gpu_unseen_v1` preregistration; owner approves the rental | – | Owner approval |
| M4 | Rented GPU: install, smoke-check every system, then the full run | 24 GB GPU | All cells run or are recorded as failures |
| M5 | Report and email. If G1 does not beat AutoGluon extreme: analysis, then G1.1, confirmed on new unseen data again | – | – |

The owner gets an email after each step and on any failure, saying what happened and what comes next.

## 8. Decisions for the owner

1. **Benchmark setting:** 10 minutes per run (cheaper, close to our 5-minute CPU claims) or AMLB's standard
   1 hour with 8 CPUs and 1 GPU (stronger claim, about 6× the cost). Suggested: 10 minutes first, 1 hour later
   for the paper.
2. **Rental spend cap** for M4.
3. **Order of work:** G1 first, or app wiring of V5.7 (already allowed, since V5.7 is first on both CPU
   benchmarks) before or alongside G1.

## 9. Risks

- **Network:** downloads on this machine drop often. All four checkpoints are already saved locally; the rented
  box downloads them once with the resumable script.
- **VRAM:** 4 GB limits development to small contexts. The real numbers come only from the 24 GB run.
- **AutoGluon extreme is tuned on TabArena,** so the unseen task set must not lean on TabArena tasks AutoGluon
  was tuned on, and must not lean away from them either. The written selection rule handles this.
- **GPU nondeterminism:** scores can vary slightly between runs. Seeds are fixed and the run is recorded as is.
- **Licences for shipping:** Kumo's OpenMDW-1.1 requires keeping its licence and notices with the weights. The
  app bundle must ship every model's licence file.
