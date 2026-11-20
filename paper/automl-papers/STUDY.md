# How the main AutoML papers are written, and what the Vixana paper takes from them

Written 2026-11-20 for the Vixana paper (`paper/main.tex`). The PDFs are in `pdf/`. They are kept local and
git-ignored (`*.pdf` in the root `.gitignore`), because the papers are the authors' work and are not ours to
redistribute; `txt/` holds text extracts, also ignored. To refetch them, use the sources table.

## 1. The papers

| Year | Paper (file in `pdf/`) | Venue | Pages | Figures / tables | Source |
|---|---|---|---|---|---|
| 2013 | Auto-WEKA (`2013_auto-weka`) | KDD | 9 | 3 / 2 | arXiv 1208.3719 |
| 2015 | Auto-sklearn (`2015_auto-sklearn`) | NeurIPS | 9 | 3 / 4 | papers.nips.cc 2015 |
| 2016 | TPOT (`2016_tpot`) | GECCO | 8 | 4 / 0 | arXiv 1603.06212 |
| 2019 | AutoML Benchmark, first version (`2019_amlb-original`) | ICML AutoML workshop | 8 | 1 / 2 | arXiv 1907.00909 |
| 2020 | **AutoGluon-Tabular** (`2020_autogluon-tabular`) | ICML AutoML workshop / arXiv | 28 | 3 / 5 | arXiv 2003.06505 |
| 2020 | AutoGluon FAST-DAD distillation (`2020_autogluon-fast-dad`) | NeurIPS | 20 | 4 / 0 | arXiv 2006.14284 |
| 2020 | Auto-PyTorch Tabular (`2020_auto-pytorch-tabular`) | TPAMI | 15 | 17 / 0 | arXiv 2006.13799 |
| 2022 | **Auto-sklearn 2.0** (`2020_auto-sklearn-2`) | JMLR | 61 | 7 / 20 | arXiv 2007.04074 |
| 2021 | **FLAML** (`2021_flaml`) | MLSys | 14 | 8 / 9 | arXiv 1911.04706 |
| 2021 | **LightAutoML** (`2021_lightautoml`) | arXiv (industry) | 11 | 3 / 7 | arXiv 2109.01528 |
| 2021 | AutoGluon multimodal tables (`2021_autogluon-multimodal-tables`) | NeurIPS Datasets & Benchmarks | 26 | 1 / 2 | arXiv 2111.02705 |
| 2023 | TabPFN (`2022_tabpfn`) | ICLR | 37 | 22 / 11 | arXiv 2207.01848 |
| 2024 | **AMLB** (`2022_amlb`) | JMLR | 65 | 14 / 16 | arXiv 2207.12560 |
| 2024 | TabRepo (`2023_tabrepo`) | AutoML Conf | 30 | 7 / 5 | arXiv 2311.02971 |
| 2025 | TabPFN v2 (`2025_tabpfn-v2-nature`) | Nature | 23 | (inline) | nature.com s41586-024-08328-6 |
| 2025 | **TabArena** (`2025_tabarena`) | NeurIPS Datasets & Benchmarks | 66 | 6 / 1 | arXiv 2506.16791 |

Not found as a PDF: H2O AutoML (LeDell and Poirier, ICML AutoML workshop 2020); the automl.org link returns 404.
MLJAR has no paper, only software. Both are cited as they are in `refs`.

The two JMLR papers, Auto-sklearn 2.0 and AMLB, are the models for a Q1/Q2 journal version. The AutoGluon-Tabular
paper is the closest system to Vixana and the most cited, so its structure is the main template.

## 2. The shared structure of an AutoML *system* paper

All five system papers (Auto-sklearn, AutoGluon-Tabular, Auto-sklearn 2.0, FLAML, LightAutoML) follow the same arc.

1. **Abstract.** One sentence each for: what it is, the design idea that differs from earlier work, the benchmark, the
   headline number, and one memorable fact.
   - AutoGluon: "beat 99% of the participating data scientists after merely 4h".
   - Auto-sklearn 2.0: "stronger results in 10 minutes than Auto-sklearn 1.0 achieved in 60".
2. **Introduction built on a contrast with earlier work.** Each paper names the old approach and argues against it.
   - AutoGluon: earlier systems do CASH search (Combined Algorithm Selection and Hyperparameter optimisation);
     AutoGluon says "ensemble and stack, don't search", and that "less glamorous" steps matter.
   - FLAML: earlier systems ignore cost; FLAML makes cost part of the search.
   - Auto-sklearn 2.0: earlier systems need their own settings tuned; 2.0 automates that ("automate AutoML itself").
   - LightAutoML: general systems don't fit an industry ecosystem.

   This is followed by a numbered **contributions** list in which every item points to a section. Auto-sklearn's
   list ends with "show that each of our contributions leads to substantial performance improvements", which promises
   an ablation.
3. **System section, one subsection per component**, with:
   - **one architecture figure**, e.g. AutoGluon Fig. 2 (multi-layer stacking) and Auto-sklearn 2.0 Figs. 1, 2, 5
     (schematics with numbered steps TR1–TR6 / TE1–TE2);
   - pseudo-code for the new algorithm: Auto-sklearn 2.0 (Appendix A), FLAML (ECI prioritisation);
   - **a feature table of the competing frameworks** (AutoGluon Table 1, AMLB Table 1), with rows for frameworks and
     columns for what each handles, e.g. raw data, missing values, text, time limit, ensembling.
4. **Experiments**, always in this order:
   1. setup: datasets, budgets, hardware, metrics, repetitions;
   2. the **main comparison table**. AutoGluon Table 2's columns are Wins / Losses / Failures / Champion / average
      rank / rescaled loss / time;
   3. **more budgets**: AutoGluon 1 h vs 4 h (Table 4); Auto-sklearn 2.0 10 vs 60 min; FLAML "equal or smaller
      budget"; TabPFN performance against time;
   4. **ablation table**: AutoGluon Table 5; Auto-sklearn 2.0 §4.3 and Tables 7–8; LightAutoML Table 6;
      Auto-sklearn §6;
   5. **a second, different data source**: AutoGluon uses 11 Kaggle competitions next to AMLB; LightAutoML uses the
      bank's own datasets next to OpenML.
5. **Related work**, either after the introduction or near the end (Auto-sklearn 2.0 puts it in §6).
6. **Discussion / conclusion** with open questions and limitations.
7. **Long appendices**, which reviewers expect: implementation details, dataset lists, how each competitor was run,
   complete per-dataset results, and the failures of every system with their error classes (AutoGluon Appendix E).

## 3. The figures and statistics that recur

| Device | Used by | Why reviewers like it |
|---|---|---|
| Wins / losses / failures table against the proposed system | AutoGluon T2–T3 | direct, one row per competitor |
| Critical-difference diagram (average rank, Nemenyi) | AMLB Fig. 2, TabRepo Fig. 4 | standard multi-system statistic (Demšar 2006) |
| Box plot of scaled score (random forest = 0, best = 1) | AMLB Fig. 3, FLAML Fig. 6 | shows the spread across tasks, not only a mean |
| Performance against time / budget | Auto-sklearn 2.0 Fig. 6, TabPFN Figs. 5, 7, AMLB Fig. 4 | shows the system is good early as well as late |
| Pareto front: accuracy against training or inference time | AMLB Fig. 7, TabArena Fig. 5, TabRepo Fig. 4 | the efficiency argument |
| Time actually used against the limit | AMLB Fig. 9 | exposes systems that overrun |
| Ablation table, one component removed per row | AutoGluon T5, LightAutoML T6, Auto-sklearn 2.0 T7–T8 | proves each part earns its place |
| Leaderboard / Elo | TabArena Fig. 1 | living-benchmark style |
| Comparison with humans (Kaggle or in-house data scientists) | AutoGluon Fig. 3B, LightAutoML Fig. 2 | the memorable headline |
| Failure appendix with error classes | AutoGluon App. E | honesty about robustness |

## 4. Where the Vixana paper stands against this template

**What Vixana already has that most of these papers do not.** These are the differentiators to put up front:
- **Pre-registration.** Every protocol and decision rule was committed before the cells ran. None of the system
  papers above does this. AMLB and TabArena argue for careful protocols; we have one, with registrations in git.
- **Tables never seen during development, drawn after the engine was frozen.** AutoGluon, Auto-sklearn and FLAML
  evaluate on public suites that their portfolios and defaults may have been tuned on. AutoGluon's portfolio was
  meta-learned on OpenML; our limitations section already says this.
- **An explicit beat rule with strata and a time rule** in place of mean rank alone.
- **A negative-results section**: changes that failed their registered checks. None of the papers has one.
- **One laptop with a 4 GB GPU.** Every other paper uses servers (AMLB: 8 vCPU cloud machines; AutoGluon: m5.2xlarge).
- **The GPU foundation model as a parallel lane**, judged by the same out-of-fold rule.
- **An independent second check** of every number (the reviewer recompute).

**What it lacks, in order of importance for a Q1/Q2 journal:**

| # | Missing piece | Model paper | Status / plan |
|---|---|---|---|
| 1 | **Ablation table** (one component off per row) | AutoGluon T5, Auto-sklearn 2.0 | **Running**: fresh_descriptive_v1 ablation pass (no stacking, single Caruana round, no screening, no portfolio, plus a control) on 17 fresh tables. A section is in the paper now, waiting for results. |
| 2 | **A second data source** | AutoGluon's Kaggle set, LightAutoML's bank data | **Running**: fresh_descriptive_v1, 17 UCI and Hugging Face tables never used by Vixana. Reported descriptively. |
| 3 | **Feature table of AutoML frameworks** | AutoGluon T1, AMLB T1 | To write: Vixana, AutoGluon, FLAML, H2O, LightAutoML, MLJAR × raw data, time budget, stacking, GPU foundation model, local app, licence. Each cell checked against the system's documentation. |
| 4 | **Critical-difference diagram** over the 8 systems | AMLB, TabRepo | Can be computed from the existing v2 result files, no new runs; labelled descriptive. |
| 5 | **Accuracy against time** (Pareto) | AMLB Fig. 7, TabArena Fig. 5 | Can be computed from existing receipts: 60 s / 300 s / 1 h scores and real wall times. The 1 h row is the strongest point: Vixana at about 2 min against AutoGluon at 60 min. Descriptive only. |
| 6 | **Pseudo-code of the budget planner** | Auto-sklearn 2.0, FLAML | To write from the frozen code (`backend/automl/v6`). |
| 7 | **Failure appendix** with error classes per system | AutoGluon App. E | The data exists (cell_env verdicts, v2_class). To compile. |
| 8 | Inference time | AMLB Fig. 6, TabArena | Not measured. Either measure on the v2 models or state it as a limitation. |
| 9 | Comparison with humans | AutoGluon, LightAutoML | Not feasible honestly (no competition data). Leave out. |

## 5. Proposed outline for the Vixana paper (journal version)

The order follows AutoGluon-Tabular and Auto-sklearn 2.0. Our own strengths go where those papers put their key idea.

1. **Abstract.** What it is; the native-architecture idea (budget-planned, out-of-fold-judged, GPU lane); the
   registered benchmark; the headline (25/3/1 against AutoGluon best on 30 unseen tables at 300 s, beats all five
   systems); one memorable fact ("on a 4 GB laptop GPU"; at 1 h it stays ahead while using about 2 minutes).
2. **Introduction.** The contrast: current AutoML assumes servers and long budgets; Vixana is designed for a fixed
   small budget on the machine that holds the data, and is evaluated the way a clinical trial is (registered, frozen,
   unseen data). End with the numbered contributions, each pointing to its section. The fourth contribution is the
   ablation.
3. **Design principles** (kept; short).
4. **System: a native architecture.** One subsection per component, with the pipeline figure and the budget-planner
   pseudo-code. The framework feature table goes at the end of this section or in Related work.
5. **How it was developed** (kept): frozen versions, registered checks.
6. **Evaluation protocol**: tables, systems, hardware, budget, metrics, decision rule.
7. **Results**:
   - 7.1 the main comparison (Table 1, per-task figure);
   - 7.2 critical-difference diagram and by task type;
   - 7.3 run accounting and failures;
   - 7.4 budget sensitivity (60 s, 300 s, 1 h), plus the accuracy-against-time figure;
   - 7.5 **component ablation** (fresh_descriptive_v1);
   - 7.6 **a second set of fresh tables** (fresh_descriptive_v1, descriptive).
8. **What did not work** (kept: our differentiator).
9. **Related work.**
10. **Reproducibility.** **Limitations.** **Conclusion.**
11. **Appendices**: per-task scores; frozen configuration; licences; how each comparator was run; failures by error
    class; dataset lists for both sets.

**Venue.** The two JMLR papers (Auto-sklearn 2.0, AMLB) show that a JMLR / TMLR-length paper (40–65 pages with
appendices) is normal for this kind of work. The present 17 pages fit a conference or TMLR; the journal version grows
mainly through items 1–7 above and the appendices, not through longer prose.

## 6. Name and claim of native architecture

- **The name.** Vixana stands for **V**erified **I**ntelligent e**X**periment **A**utoML **N**ative **A**rchitecture.
  It goes in the introduction, once.
- **"Native" is a claim the code supports, worded exactly.** The engine (`backend/automl/vixana_core_v5_7.py` and
  `backend/automl/v6/`) imports no other AutoML system. AutoGluon, FLAML, auto-sklearn, H2O and LightAutoML appear
  only in the benchmark harness and in research docstrings (checked 2026-11-20 with grep). The pipeline was written
  from scratch: preparation, screening, budget planning, bagging, stacking, ensemble selection, calibration and the
  GPU lane. Vixana's own learned portfolio was built on its design tables. Standard learning libraries (LightGBM,
  XGBoost, CatBoost, scikit-learn, PyTorch) and open-weight foundation models are used as *components*. The paper
  says that, so the claim cannot be read as "we wrote our own gradient boosting".
