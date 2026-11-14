# Open-source support for sample weights, feature selection and HPO search modes (for Vixana, Nov 2026)

Method note: licence/version/date figures come from live PyPI JSON API (`https://pypi.org/pypi/<pkg>/json`) and GitHub REST API (`https://api.github.com/repos/<owner>/<repo>`) queried 2026-11-07, plus LICENSE files read raw from GitHub. AutoGluon behaviour was checked by reading the locally installed AutoGluon 1.6.3 source (the project's `artifacts/venvs/autogluon163gpu` venv). Items marked **[unverified this session]** rely on well-known API docs that were not re-fetched; the report writer should treat them as high-confidence but unconfirmed.

## Target spec: what SageMaker Autopilot actually offers

### Takeaway
Autopilot's "ensembling" mode is AutoGluon underneath (10 trials + stacking), and its "HPO" mode is Bayesian optimization below 100 MB and multi-fidelity (early-stop bad trials, give more resources to good ones) above 100 MB, up to 100 trials by default. Vixana's targets map directly onto these.

### Cited Findings
- Ensembling mode "uses the AutoGluon library to train several base models… runs 10 trials with different model and meta parameter settings" then combines with a stacking ensemble — [AWS docs: Training modes](https://docs.aws.amazon.com/sagemaker/latest/dg/autopilot-model-support-validation.html)
- HPO mode "runs up to 100 trials (default)"; "If your dataset size is less than 100 MB, Autopilot uses Bayesian optimization… multi-fidelity optimization if your dataset is larger than 100 MB"; in multi-fidelity, "A trial that is performing poorly… is stopped early. A trial that is performing well is allocated more resources" — [AWS docs](https://docs.aws.amazon.com/sagemaker/latest/dg/autopilot-model-support-validation.html)
- Auto mode chooses HPO when the dataset is >100 MB, ensembling otherwise; defaults to HPO when the size cannot be read — [AWS docs](https://docs.aws.amazon.com/sagemaker/latest/dg/autopilot-model-support-validation.html)
- HPO-mode algorithms are only Linear Learner, XGBoost and an MLP; ensembling mode uses LightGBM, CatBoost, XGBoost, RF, ExtraTrees, linear models, torch NN, fast.ai NN — [AWS docs](https://docs.aws.amazon.com/sagemaker/latest/dg/autopilot-model-support-validation.html)

### Inferences
- Since Autopilot ensembling = AutoGluon, "sample weights in ensembling mode only" is effectively AutoGluon's `sample_weight` / `weight_evaluation` feature (below). Matching it means: weights in training of the learners that support them, weighted validation metric, weighted ensemble selection.
- Autopilot HPO mode tunes only 3 algorithm families; Vixana tuning its existing GBMs + MLP/TabM would already exceed that scope.

### Gaps
- The specific Autopilot docs page saying weights are ensembling-only was not re-fetched this session (the brief asserts it).

## (1) Sample weights: per-learner support, metrics, CV, ensembling, foundation models, and how other AutoMLs do it

### Takeaway
All of Vixana's classical learners accept per-row weights natively; scikit-learn metrics accept `sample_weight`; Caruana selection simply needs a weighted metric. The gaps are (a) weighted CV splitting (no standard splitter; stratify on y as usual), and (b) in-context foundation models (TabICL, TabPFN; Kumo unknown), which do not take weights. Their only option is to resample the context in proportion to the weights. AutoGluon is the reference design: weights go to models that support them, and other models silently train unweighted.

### Cited Findings
**Learners**
- LightGBM `fit(..., sample_weight=)` / `lgb.Dataset(weight=)`; XGBoost `fit(sample_weight=)` / `DMatrix(weight=)`; CatBoost `fit(sample_weight=)` / `Pool(weight=)`; scikit-learn ExtraTrees, RandomForest, HistGradientBoosting, LogisticRegression, Ridge all take `fit(sample_weight=)` — **[unverified this session]**, standard API docs: [LightGBM](https://lightgbm.readthedocs.io/en/latest/pythonapi/lightgbm.LGBMClassifier.html), [XGBoost](https://xgboost.readthedocs.io/en/stable/python/python_api.html), [CatBoost](https://catboost.ai/docs/en/concepts/python-reference_pool), [sklearn HGB](https://scikit-learn.org/stable/modules/generated/sklearn.ensemble.HistGradientBoostingClassifier.html)
- The local AutoGluon 1.6.3 model wrappers that reference `sample_weight` are: CatBoost, LightGBM, XGBoost, RF/ExtraTrees, LR, KNN, EBM, FastAI NN, Torch NN, AutoMM. The wrappers for **TabICL, TabPFNv2, Mitra, TabM and RealMLP contain no `sample_weight` handling** — local source grep of `autogluon/tabular/models/*` (AutoGluon 1.6.3, [repo](https://github.com/autogluon/autogluon))
- AutoGluon's RF-quantile model logs "WARNING: {model} ignores sample_weight". There is no global "unsupported" error, so weights are silently dropped for models that ignore them — local AutoGluon 1.6.3 source `models/rf/rf_quantile.py:496`
- PyTorch: per-sample weighting is done by using `reduction='none'` on the loss (e.g. `CrossEntropyLoss`/`MSELoss`), multiplying by the weights and then averaging — **[unverified this session]** [PyTorch CrossEntropyLoss docs](https://pytorch.org/docs/stable/generated/torch.nn.CrossEntropyLoss.html)

**Weighted metrics, CV, ensembling**
- scikit-learn metadata routing: enable with `sklearn.set_config(enable_metadata_routing=True)`. Estimators then call `set_fit_request(sample_weight=True)` and scorers call `set_score_request(sample_weight=True)`. `cross_validate`, `GridSearchCV` and `Pipeline` are routers that send the weights to the consumers that request them. Aliases allow different weights for fitting and scoring. The API is "experimental… may change without the usual deprecation cycle" — [sklearn metadata routing guide](https://scikit-learn.org/stable/metadata_routing.html)
- The routing doc gives no example of a CV splitter that uses `sample_weight` (only `GroupKFold` with `groups`) — [sklearn metadata routing guide](https://scikit-learn.org/stable/metadata_routing.html)
- AutoGluon greedy ensemble selection (Caruana) passes `sample_weight` into its scorer (`ensemble_selection.py` lines 72–239, `weights=sample_weight`). Its metric helper computes `metric(y, y_pred, sample_weight=weights)` and warns "eval_metric … does not support sample weights so they will be ignored" — local AutoGluon 1.6.3 source (`core/models/greedy_ensemble/ensemble_selection.py`, `core/utils/utils.py:741-749`)

**Other AutoML systems**
- AutoGluon `TabularPredictor(sample_weight=<column>|'auto_weight'|'balance_weight')`: the column is "NOT … considered as a predictive feature". `weight_evaluation=True` makes validation/test metrics weighted, and "the 'best' model… will also be decided based on a weighted version of evaluation metric". Using `weight_evaluation` with `'auto_weight'` is not recommended — [AutoGluon TabularPredictor API](https://auto.gluon.ai/stable/api/autogluon.tabular.TabularPredictor.html)
- FLAML: `AutoML.fit(..., sample_weight=...)`. Custom metrics receive `weight_val`/`weight_train` (the example uses `log_loss(..., sample_weight=weight_val)`) — [FLAML Task-Oriented AutoML](https://microsoft.github.io/FLAML/docs/Use-Cases/Task-Oriented-AutoML)
- mljar-supervised `fit(X, y, sample_weight=...)`; LightAutoML takes the weight column through `roles={'weights': col}` — **[unverified this session]** ([mljar](https://github.com/mljar/mljar-supervised), [LightAutoML docs](https://lightautoml.readthedocs.io/en/latest/))

**Foundation models**
- TabICL has an open GitHub issue, "adding sample weights" (#115, opened 2026-05-21), so weights are not supported upstream as of Nov 2026 — [GitHub search API result](https://github.com/soda-inria/tabicl/issues/115). The issue body could not be read (GitHub rate limit).
- A GitHub issue search of PriorLabs/TabPFN for "sample_weight" returned only unrelated issues (#162, #175), so no native weight support was found — [TabPFN issues](https://github.com/PriorLabs/TabPFN/issues/162)

### Inferences
- Recommended design (no new library needed): add one `sample_weight` vector to Vixana's fit contract. Pass it natively to LightGBM/XGBoost/CatBoost/sklearn. Use the `reduction='none'` loss pattern for MLP/TabM. Use sklearn metrics with `sample_weight=` for the OOF score and inside the Caruana loop. Persist a "weights honoured?" flag per model (AutoGluon only warns, which makes for an honest UI).
- For TabICL/Kumo (in-context): the weights can be approximated by weighted resampling of the context rows (sample with replacement with p ∝ w, up to the context-size cap) or by dropping these models from the portfolio when weights are present. Neither approach was found in published, validated form, so it needs an internal ablation.
- Weighted CV splitting: keep StratifiedKFold on y (or groups). Weights should affect the loss and the metric, not the fold assignment. No mature library offers "weight-stratified" splitting.
- Avoid enabling global sklearn metadata routing in the engine (experimental, global config). Calling the metrics directly with `sample_weight=` is simpler and stable.

### Gaps
- Kumo-Tabular (KumoRFM-style) weight support: no source found.
- Whether resampled context for TabICL preserves calibration under weights: no published evidence found.
- mljar/LightAutoML weight APIs not re-verified.

## (2) Feature selection libraries and user-chosen features

### Takeaway
Use scikit-learn plus AutoGluon-style noise-column permutation pruning as the backbone, and optionally probatus (MIT, ShapRFECV, actively maintained) or arfs (MIT, active) for an "automatic" mode, always run inside the CV folds. Several popular packages are stale (BorutaShap, OpenFE, ITMO_FS, featurewiz) or have licence ambiguity (mrmr-selection). No controlled evidence was found that explicit feature selection improves strong GBMs on accuracy. Its value is mostly speed, robustness and interpretability.

### Cited Findings
**Licence / release / activity (PyPI + GitHub, queried 2026-11-07)**
| Package | Licence (SPDX) | Latest release | Repo last push | Notes |
|---|---|---|---|---|
| scikit-learn (SelectFromModel, RFE/RFECV, mutual_info, SequentialFeatureSelector) | BSD-3-Clause | 1.9.1, 2026-09-10 | active | 5 deps — [PyPI](https://pypi.org/project/scikit-learn/) |
| feature-engine | BSD-3-Clause | 1.9.4, 2026-02-27 | 2026-09-19 | 17 dep entries; selectors incl. SmartCorrelated, RecursiveFeatureElimination, ProbeFeatureSelection, MRMR — [PyPI](https://pypi.org/project/feature-engine/), [GitHub](https://github.com/feature-engine/feature_engine) |
| probatus (ING) | MIT | 3.2.1, 2026-11-05 | 2026-11-05 | ShapRFECV; 155 stars — [PyPI](https://pypi.org/project/probatus/), [GitHub](https://github.com/ing-bank/probatus) |
| arfs | MIT | 3.0.0, 2025-04-02 | 2026-10-21 | all-relevant FS (Leshy/BoostAGroota/GrootCV) — [PyPI](https://pypi.org/project/arfs/), [GitHub](https://github.com/ThomasBury/arfs) |
| boruta_py (now scikit-learn-contrib/boruta_py) | BSD-3-Clause | 0.4.3, 2024-08-13 | 2025-11-13 | 3 deps — [PyPI](https://pypi.org/project/Boruta/), [GitHub](https://github.com/scikit-learn-contrib/boruta_py) |
| BorutaShap | MIT | 1.0.17, 2023-12-14 | 2024-02-19 | stale — [PyPI](https://pypi.org/project/BorutaShap/), [GitHub](https://github.com/Ekeany/Boruta-Shap) |
| mrmr-selection | **conflict**: PyPI metadata says "GNU General Public License v3.0" for 0.2.8; GitHub LICENSE file is MIT (© 2023) | 0.2.8, 2023-06-30 | 2024-11-19 | flag: get written confirmation or reimplement (feature-engine has an MRMR selector) — [PyPI](https://pypi.org/project/mrmr-selection/), [GitHub LICENSE](https://github.com/smazzanti/mrmr/blob/main/LICENSE) |
| featurewiz | Apache-2.0 | 0.6.1, 2025-02-19 | 2025-02-19 | stale; heavy (23 deps) — [PyPI](https://pypi.org/project/featurewiz/) |
| shap-select (Wise) | Apache-2.0 (GitHub); PyPI licence field empty | 0.1.2, 2025-07-22 | 2026-08-31 | 43 stars, small — [GitHub](https://github.com/transferwise/shap-select) |
| ITMO_FS | BSD-3-Clause | 0.3.3, **2020-08-10** | 2026-07-21 | no release in 6 years — [PyPI](https://pypi.org/project/ITMO-FS/) |
| OpenFE (generation) | MIT | 0.0.12, 2023-05-25 | 2024-05-27 | stale — [PyPI](https://pypi.org/project/openfe/), [GitHub](https://github.com/IIIS-Li-Group/OpenFE) |

**AutoGluon's approach**
- AutoGluon 1.6.3 has `feature_prune_kwargs` in `TabularPredictor.fit` (proxy-model feature pruning, `AbstractTabularTrainer._proxy_model_feature_prune`). Its utility adds Gaussian noise columns (`add_noise_column`) and merges permutation-importance statistics. The fit summary still carries a TODO: "uncomment once feature_prune is functional" — local AutoGluon 1.6.3 source (`tabular/predictor/predictor.py:948-954, 3608`; `core/utils/feature_selection.py`)

**Evidence on effectiveness**
- Cherepanova et al. (NeurIPS 2023 D&B) benchmark feature selection for tabular *deep learning*. Deep Lasso beat other methods, including tree-based importance, in the hardest settings (which had many noisy/corrupted features) — [arXiv 2311.05877](https://arxiv.org/abs/2311.05877)
- TabArena evaluates models "without feature engineering on top of the existing dataset state" and gives no feature-selection results — [TabArena v4](https://arxiv.org/html/2506.16791v4)

### Inferences
- A user-chosen feature list is trivial: column whitelist/blacklist applied before preprocessing, persisted in the run manifest. No library needed.
- Automatic selection must be fitted inside each outer CV fold (selector fitted on the training part only). Otherwise OOF scores leak. Wrapping the selector as the first step of the per-fold pipeline does this. sklearn/feature-engine/probatus objects are sklearn-compatible transformers, so they slot into a per-fold `Pipeline`.
- Within a 300 s / 2-CPU budget, RFE/SFS/Boruta-style wrappers (many refits) are too expensive for the main path. A single cheap pass (LightGBM gain or noise-probe permutation importance on a proxy model, AutoGluon-style, or feature-engine `ProbeFeatureSelection`) is the feasible "auto" option. Gate it on width (e.g. >100 features) and accept it only when OOF does not degrade.
- Prefer feature-engine (BSD-3, active) for MRMR rather than the licence-ambiguous mrmr-selection.

### Gaps
- No controlled study found showing explicit feature selection improves GBM accuracy on modern benchmarks. One search returned nothing direct. This is weak evidence of absence, not proof.
- Runtime numbers for probatus ShapRFECV / arfs GrootCV on typical datasets were not collected.

## (3) Hyperparameter search modes (Bayesian + multi-fidelity, ≤100 trials, 2 CPUs, warm start from portfolio)

### Takeaway
Optuna 5.0 (MIT, released 2026-09-07) is the lowest-risk single dependency. It provides TPE (now multivariate by default), a stable GPSampler (Bayesian GP), CMA-ES, multi-objective and constraints, plus pruners (Hyperband/SuccessiveHalving/Wilcoxon) for multi-fidelity. Warm start is `study.enqueue_trial(config)` for each portfolio config. SMAC3 (BSD-3, 2.4.1, Sep 2026) is the strongest academic alternative, with native BO+Hyperband (BOHB-style) but a heavier stack. FLAML (MIT) offers cost-frugal CFO/BlendSearch with `starting_points`. Ray Tune is Apache-2.0 but far too heavy for a 2-CPU laptop. TabArena evidence says post-hoc ensembling of tuned configs matters more than tuning alone, which favours "portfolio + small HPO + Caruana over all trials".

### Cited Findings
**Libraries (PyPI/GitHub queried 2026-11-07)**
| Library | Licence | Latest release | Activity | Notes |
|---|---|---|---|---|
| Optuna | MIT | 5.0.0, 2026-09-07 | push 2026-11-04, 15k stars | [PyPI](https://pypi.org/project/optuna/), [GitHub](https://github.com/optuna/optuna) |
| OptunaHub | MIT | 0.5.0, 2026-09-09 | registry push 2026-11-02 | 3 deps — [PyPI](https://pypi.org/project/optunahub/), [registry](https://github.com/optuna/optunahub-registry) |
| SMAC3 | BSD-3-Clause (LICENSE text titled "SMAC License" → GitHub shows NOASSERTION; body is standard BSD-3, © 2025 Leibniz University Hannover) | 2.4.1, 2026-09-10 | push 2026-11-04 | [LICENSE](https://github.com/automl/SMAC3/blob/main/LICENSE.txt), [PyPI](https://pypi.org/project/smac/) |
| HEBO (Huawei) | MIT (HEBO/LICENSE; repo root has no detected licence) | 0.3.6, **2024-11-04** | push 2026-10-12 | [LICENSE](https://github.com/huawei-noah/HEBO/blob/master/HEBO/LICENSE) |
| FLAML | MIT | 2.8.0, 2026-11-06 | push 2026-11-07 | [PyPI](https://pypi.org/project/flaml/), [GitHub](https://github.com/microsoft/FLAML) |
| Ray (Tune) | Apache-2.0 | 2.60.0, 2026-11-04 | very active | ~295 requires_dist entries incl. extras — [PyPI](https://pypi.org/project/ray/) |
| Hyperopt | BSD-3-Clause-style (custom header, GitHub NOASSERTION) | 0.3.0, 2026-07-24 | push 2026-11-02 | revived after years idle — [PyPI](https://pypi.org/project/hyperopt/), [LICENSE](https://github.com/hyperopt/hyperopt/blob/master/LICENSE.txt) |
| scikit-optimize | BSD-3-Clause | 0.10.2, 2024-06-04 | **repo archived** (last push 2024-02-23) | do not adopt — [GitHub](https://github.com/scikit-optimize/scikit-optimize) |
| Nevergrad (Meta) | MIT | 1.0.12, 2025-04-23 | push 2026-11-02 | [PyPI](https://pypi.org/project/nevergrad/) |
| DEHB | Apache-2.0 | 0.1.2, 2024-07-11 | push 2026-01-27, 93 stars | small, low activity — [GitHub](https://github.com/automl/DEHB) |
| HpBandSter (original BOHB) | BSD-3-Clause | 0.7.4, **2018-11-06** | dead | [PyPI](https://pypi.org/project/hpbandster/) |
| Syne Tune | Apache-2.0 | 0.16.0, 2026-08-03 | push 2026-11-06, 427 stars | [PyPI](https://pypi.org/project/syne-tune/), [GitHub](https://github.com/syne-tune/syne-tune) |
| Ax (now meta/Ax) | MIT | ax-platform 1.3.1, 2026-06-09 | push 2026-11-01 | [PyPI](https://pypi.org/project/ax-platform/) |
| BoTorch | MIT | 0.18.1, 2026-06-08 | — | PyTorch+GPyTorch stack — [PyPI](https://pypi.org/project/botorch/) |

**Optuna 5.0 specifics**
- v5.0.0 (07 Sep): single-objective TPESampler now defaults to multivariate TPE + constant liar + improved bandwidth. TPESampler replaces NSGA-II as the multi-objective default. Constraints are set via `trial.set_constraint()`. GPSampler is now stable with q-batch acquisitions (qLogEI etc.). PED-ANOVA is the default importance evaluator. SciPy was replaced with Torch in `gp.py` (i.e. GPSampler needs torch). Breaking: the `optuna.multi_objective` module and several integrations were removed, and timestamps are now UTC — [Optuna releases](https://github.com/optuna/optuna/releases)
- v4.9.0 (01 Jun 2026): CmaEsSampler `x0`/`sigma0` deprecated for removal in v6, PyCmaSampler deprecated, `optuna.integration` shim slated for removal — [Optuna releases](https://github.com/optuna/optuna/releases)
- Pruners (MedianPruner, SuccessiveHalvingPruner, HyperbandPruner, WilcoxonPruner) provide in-process multi-fidelity; `enqueue_trial` provides warm start — **[unverified this session]** beyond the release note that "WilcoxonPruner requires scipy" — [Optuna docs](https://optuna.readthedocs.io/en/stable/reference/pruners.html)

**FLAML**
- CFO and BlendSearch ("BS") are the HPO algorithms; parallel tuning uses BlendSearch. `starting_points` sets initial configs (warm start). `n_concurrent_trials=1` by default. `ensemble=True` stacks after the search — [FLAML docs](https://microsoft.github.io/FLAML/docs/Use-Cases/Task-Oriented-AutoML)

**AutoGluon (reference competitor)**
- AutoGluon 1.6.3 `hyperparameter_tune_kwargs` presets: `'auto'` = random searcher + FIFO scheduler, `'bayes'` = Ray Tune `HyperOptSearch` + FIFO, `'random'` = random + FIFO. In other words, the reference AutoML has no multi-fidelity scheduler in its preset path — local AutoGluon 1.6.3 source (`core/hpo/ray_hpo.py:41-43`, `core/hpo/ray_tune_searcher_factory.py`)

**Evidence: HPO vs portfolio + ensembling**
- TabArena (NeurIPS 2025 D&B spotlight; arXiv v4, 3 Nov 2025): each model gets a default config plus 200 randomly sampled configs, with 8-fold inner CV per config. "the peak performance of models is misrepresented unless post-hoc ensembling is used". Without post-hoc ensembling, the top three (TabM, LightGBM, RealMLP) "would all be worse than the actual fourth-best model (CatBoost)". CatBoost "is ranked first in the conventional tuning regime". "a simulated ensembling pipeline using all models in TabArena outperforms all individual models and AutoGluon" — [TabArena arXiv](https://arxiv.org/html/2506.16791v4), [abstract](https://arxiv.org/abs/2506.16791)
- TabRepo (Salinas & Erickson, arXiv v3 Aug 2024) compares HPO against AutoML systems with ensembling "at marginal cost by using precomputed model predictions". Its transfer-learned (portfolio) approach claims to "outperform current state-of-the-art tabular systems in accuracy, runtime and latency" — [TabRepo arXiv 2311.02971](https://arxiv.org/abs/2311.02971)

### Inferences
- Recommended HPO mode: Optuna 5 as the only new dependency. Bayesian path (<100 MB): TPESampler (default multivariate; GPSampler optional, since it pulls torch, which Vixana already has). Seed it by `enqueue_trial` with Vixana's 12 portfolio configs. Multi-fidelity path (>100 MB): HyperbandPruner/SuccessiveHalvingPruner, with boosting rounds or row-subsample fraction as the fidelity and `trial.report()` per stage. Cap at 100 trials and the time budget, with n_jobs=1 per trial on 2 CPUs.
- Keep every trial's OOF predictions and feed them all into Caruana selection ("tuned + ensembled" in TabArena terms). This is where the evidence says the gains are. Choosing only the best trial wastes most of the HPO value.
- SMAC3 is the alternative if a "real" BOHB/random-forest-surrogate BO is wanted (BSD-3, active). It is heavier (ConfigSpace, pyrfr/dask in some versions, 40 dep entries) and less ergonomic for in-process pruning.
- FLAML CFO is attractive for cost-frugal search with `starting_points` warm start (MIT, active). However, FLAML's AutoML class duplicates Vixana's own pipeline, so only `flaml.tune` would be used.
- Avoid: Ray Tune (heavy runtime for a 2-CPU desktop app), scikit-optimize (archived), HpBandSter (dead since 2018), DEHB/HEBO (low release cadence; HEBO last release Nov 2024). Nevergrad is fine licence-wise but is not tabular-HPO-focused.
- Optuna 5 had breaking changes, so pin `optuna>=5.0,<6` and avoid APIs already deprecated for v6 (CmaEs `x0`/`sigma0`, `optuna.integration`).

### Gaps
- No head-to-head benchmark of Optuna TPE/GP vs SMAC3 vs FLAML CFO under a 300 s / 2-CPU budget was found. The ranking above is by licence, activity, weight and ergonomics, not by measured accuracy.
- TabArena's exact Elo gains from default → tuned → tuned+ensembled per GBM are in Figure 1, which was not extracted.

## (4) Licence and maintenance risk flags (cross-cutting)

### Takeaway
Everything recommended is MIT/BSD-3/Apache-2.0. Flags: mrmr-selection (PyPI says GPL-3.0, repo says MIT), TabPFN model weights (package Apache-2.0, but weight licences for newer checkpoints are restrictive, unverified this session), and the stale or archived projects listed above.

### Cited Findings
- TabICL package: BSD-3-Clause (© 2025 Soda team @ Inria), 2.2.0 released 2026-09-02 — [LICENSE](https://github.com/soda-inria/tabicl/blob/main/LICENSE), [PyPI](https://pypi.org/project/tabicl/)
- TabPFN package: Apache-2.0 per PyPI, 9.2.0 released 2026-10-12 — [PyPI](https://pypi.org/project/tabpfn/)
- AutoGluon.tabular 1.6.3 (2026-09-18) Apache-2.0. The local install ships both `zeroshot_portfolio_commercial_2026_08_05.py` and `zeroshot_portfolio_noncommercial_2026_08_05.py`, i.e. AutoGluon itself separates commercial and non-commercial model portfolios — [PyPI](https://pypi.org/project/autogluon.tabular/); local source
- mljar-supervised 1.3.2 MIT; LightAutoML 0.4.2 Apache-2.0 (2025-12-04) — [mljar GitHub](https://github.com/mljar/mljar-supervised), [LightAutoML PyPI](https://pypi.org/project/lightautoml/)
- Learners: XGBoost 3.4.1 Apache-2.0 (2026-08-15); CatBoost 1.2.10 Apache-2.0 (2026-02-18); LightGBM 4.7.0 (2026-07-18; licence field empty on PyPI, MIT per repo, **[unverified this session]**) — [PyPI xgboost](https://pypi.org/project/xgboost/), [PyPI catboost](https://pypi.org/project/catboost/), [PyPI lightgbm](https://pypi.org/project/lightgbm/)

### Inferences
- Vixana's minimal new-dependency set for all three features is **Optuna (MIT)** plus optionally **feature-engine (BSD-3)** and/or **probatus or arfs (MIT)**. Sample weights need no new dependency.

### Gaps
- TabPFN and TabICL *checkpoint* (weights) licences were not checked this session. Code licences differ from weight licences.
- Kumo-Tabular licence and weight support were not researched here (out of scope / no source found).
