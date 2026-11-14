# Open-source modules for Vixana: model explanations and what-if / counterfactual analysis (status as of 2026-11-07)

Method note: licences, release dates and Python ranges come from the PyPI JSON API and the GitHub REST API, queried live on 2026-11-07. "Pushed" means the last push to the default branch. Items not verified this session are marked **[UNVERIFIED]**.

## Q1. Which explanation libraries are mature, commercially licensable, and maintained? (licence, release, activity, Python, risk)

### Takeaway
Use **SHAP** (MIT, 0.54.1 released 2026-10-16, very active) as the main attribution engine. Add **shapiq** (MIT, 1.8.0 released 2026-10-20, active) for Shapley interactions and for explaining in-context foundation models, and **effector** (MIT, 0.6.0 released 2026-10-06) for ALE/RHALE/regional effects. scikit-learn's inspection module (BSD-3-Clause) covers PDP/ICE and permutation importance. InterpretML (MIT) is optional, useful for EBM glassbox models. Licence or abandonment problems rule out alibi (BSL 1.1), dalex (GPL-3.0), Quantus (LGPL-3.0+), FastTreeSHAP (stale, py3.9 wheel only), PiML (binary wheels only up to cp310), and as embedded engines OmniXAI and LIME (stale).

### Cited Findings
**Licence / release / activity table (live API data, 2026-11-07)**

| Library | SPDX licence | Latest release (date) | Repo last push | Stars | Python | Verdict |
|---|---|---|---|---|---|---|
| shap | MIT | 0.54.1 (2026-10-16) | 2026-11-03 | 25.9k | >=3.12 (PyPI) | Core. Low risk |
| shapiq | MIT | 1.8.0 (2026-10-20) | 2026-11-06 | 792 | >=3.12, wheels cp312-cp315 | Adopt. Low-to-medium risk (academic team, active) |
| FastTreeSHAP (LinkedIn) | BSD-2-Clause | 0.1.6 (2023-06-26) | 2023-06-26 | 566 | wheel cp39 only + sdist | Avoid (abandoned) |
| interpret / interpret-core | MIT | 0.7.8 (2026-03-17) | 2026-11-02 | 7.0k | 3.10-3.14 classifiers | Optional (EBM) |
| captum (now meta-pytorch/captum) | BSD-3-Clause | 0.9.0 (2026-04-17) | 2026-11-01 | 5.7k | >=3.10 | Only for the torch MLP/FM gradient paths |
| lime | BSD-2-Clause | 0.2.0.1 (2020-06-26) | 2024-07-25 | 12.2k | >=3.5 | Avoid (stale) |
| alibi (Seldon) | **BUSL-1.1 (non-OSI)** since v0.9.5 | 0.9.6 (2024-04-18) | 2025-10-17 | 2.7k | >=3.8 | **Prohibited for commercial use** |
| alibi-detect | **BUSL-1.1** | 0.13.0 (2025-12-11) | n/a | n/a | >=3.9 | Prohibited (same issue) |
| dalex | **GPL-3.0** | 1.8.0 (2026-01-20) | 2026-07-15 | 1.5k | >=3.9 | **Copyleft: avoid** |
| PiML | Apache-2.0 label | 0.6.0.post2 (2024-03-01) | 2025-03-30 | 1.3k | wheels cp37-cp310 only, no sdist | Avoid (binary-only, cannot install on py3.12) |
| OmniXAI (Salesforce) | BSD-3-Clause | 1.3.1 (2023-07-16) | 2026-06-02 (SECURITY.md only; last code 2024-07) | 975 | >=3.7 | Avoid (dormant) |
| explainerdashboard | MIT | 0.5.8 (2026-02-08) | 2026-02-11 | 2.5k | >=3.10 | Reference only (Dash app, see Q4) |
| dtreeviz | MIT | 2.3.2 (2026-01-02) | 2026-01-02 | 3.2k | >=3.6 | Optional (single-tree viz) |
| effector | MIT | 0.6.0 (2026-10-06) | 2026-10-06 | 120 | >=3.10 | Adopt for ALE/RHALE/regional (small but active) |
| PyALE | MIT | 1.2.0 (2024-03-27) | 2024-03-27 | 70 | n/a | Fallback only |
| PDPbox | MIT | 0.3.0 (2023-06-05) | n/a | n/a | n/a | Avoid (stale) |
| scikit-learn (inspection) | BSD-3-Clause | 1.9.1 (2026-09-10) | n/a | n/a | >=3.11 | Core (PDP/ICE/permutation) |
| Quantus (XAI evaluation) | **LGPL-3.0-or-later** | n/a | 2026-10-26 | 680 | n/a | Flag: weak copyleft |
| tabpfn-extensions (interpretability) | Apache-2.0 | 0.6.3 (2026-09-21) | n/a | n/a | >=3.10 | Reference code for FM SHAP/PDP |

Sources: PyPI JSON API for each package ([shap](https://pypi.org/project/shap/), [shapiq](https://pypi.org/project/shapiq/), [fasttreeshap](https://pypi.org/project/fasttreeshap/), [interpret](https://pypi.org/project/interpret/), [captum](https://pypi.org/project/captum/), [lime](https://pypi.org/project/lime/), [alibi](https://pypi.org/project/alibi/), [alibi-detect](https://pypi.org/project/alibi-detect/), [dalex](https://pypi.org/project/dalex/), [PiML](https://pypi.org/project/PiML/), [omnixai](https://pypi.org/project/omnixai/), [explainerdashboard](https://pypi.org/project/explainerdashboard/), [dtreeviz](https://pypi.org/project/dtreeviz/), [effector](https://pypi.org/project/effector/), [PyALE](https://pypi.org/project/PyALE/), [PDPbox](https://pypi.org/project/PDPbox/), [scikit-learn](https://pypi.org/project/scikit-learn/), [tabpfn-extensions](https://pypi.org/project/tabpfn-extensions/)) and the GitHub REST API repo metadata ([shap/shap](https://github.com/shap/shap), [mmschlk/shapiq](https://github.com/mmschlk/shapiq), [linkedin/FastTreeSHAP](https://github.com/linkedin/FastTreeSHAP), [interpretml/interpret](https://github.com/interpretml/interpret), [meta-pytorch/captum](https://github.com/meta-pytorch/captum), [marcotcr/lime](https://github.com/marcotcr/lime), [SeldonIO/alibi](https://github.com/SeldonIO/alibi), [ModelOriented/DALEX](https://github.com/ModelOriented/DALEX), [SelfExplainML/PiML-Toolbox](https://github.com/SelfExplainML/PiML-Toolbox), [salesforce/OmniXAI](https://github.com/salesforce/OmniXAI), [oegedijk/explainerdashboard](https://github.com/oegedijk/explainerdashboard), [parrt/dtreeviz](https://github.com/parrt/dtreeviz), [givasile/effector](https://github.com/givasile/effector), [DanaJomar/PyALE](https://github.com/DanaJomar/PyALE), [Quantus](https://github.com/understandable-machine-intelligence-lab/Quantus))

**Licence details**
- alibi changed from Apache to Business Source License 1.1 in v0.9.5 (2024-01-22). — [alibi CHANGELOG](https://github.com/SeldonIO/alibi/blob/master/CHANGELOG.md)
- alibi's BSL terms allow only "non-production use". The Additional Use Grant covers only non-profit educational institutions and excludes products "sold, licensed, marketed, or offered for sale to third-parties". Each version converts to Apache-2.0 four years after its release, so 0.9.6 (2024-04-18) becomes Apache around 2028-04. Commercial use requires a paid Seldon licence. — [alibi LICENSE](https://github.com/SeldonIO/alibi/blob/master/LICENSE)
- alibi ≤0.9.4 (2023-07-07) was released under Apache-2.0 before the change. — [alibi CHANGELOG](https://github.com/SeldonIO/alibi/blob/master/CHANGELOG.md)
- Quantus is licensed "under the GNU LESSER GENERAL PUBLIC LICENSE VERSION 3 OR LATER". — [Quantus LICENSE](https://github.com/understandable-machine-intelligence-lab/Quantus/blob/main/LICENSE)
- dalex's PyPI classifier is "GNU General Public License v3 (GPLv3)", and the GitHub SPDX is GPL-3.0. — [PyPI dalex](https://pypi.org/project/dalex/)
- tabpfn-extensions is Apache-2.0. Its interpretability module covers "SHAP values, partial dependence plots, feature selection" for TabPFN. — [tabpfn-extensions README](https://github.com/PriorLabs/tabpfn-extensions)

**SHAP technical status**
- TreeExplainer supports XGBoost, LightGBM, CatBoost, PySpark and most scikit-learn tree models. `feature_perturbation="interventional"` needs a background set, and runtime is linear in its size (docs suggest 100-1000 samples). `tree_path_dependent` needs no background. `model_output="probability"`/`"log_loss"` is supported only with interventional. `shap_interaction_values` returns (#samples, #features, #features), with main effects on the diagonal. — [SHAP TreeExplainer docs](https://shap.readthedocs.io/en/latest/generated/shap.TreeExplainer.html)
- Recent SHAP changes: v0.50.0 (2025-11-11) dropped py3.9/3.10. v0.52.0 (2026-05-28) moved to scikit-build-core and nanobind. v0.53.0 (2026-10-09) removed the numba/llvmlite dependencies (free-threaded Python possible), added Python 3.15, and fixed a segfault in independent TreeSHAP on trees with more than 32,767 nodes. It also made a breaking change: KernelExplainer matches DataFrame columns by name. v0.54.1 (2026-10-16) moved GPU support to a separate `shap-cuda` package that provides `shap.GPUTreeExplainer`. — [SHAP release notes](https://shap.readthedocs.io/en/latest/release_notes.html)
- PyPI lists `requires_python >=3.12` for shap 0.54.1. — [PyPI shap](https://pypi.org/project/shap/). The release notes mention only dropping 3.9/3.10 (in 0.50) — [SHAP release notes](https://shap.readthedocs.io/en/latest/release_notes.html). **Minor conflict:** the 3.11 drop isn't stated in the notes I read.

**shapiq technical status**
- shapiq computes any-order Shapley interactions (k-SII, FSII and others) through `TabularExplainer`/`Explainer` with a budget parameter. It includes ProxySPEX (a sparse explainer), network and force plots, and `shapiq.TabPFNExplainer`, which uses the "remove-and-recontextualize" paradigm for in-context models. — [shapiq README](https://github.com/mmschlk/shapiq)
- On Python 3.15, the optional torch/tabpfn/catboost dependencies are skipped, so the TabPFN imputer and CatBoost support need Python 3.12-3.14. — [shapiq README](https://github.com/mmschlk/shapiq)
- Peer-reviewed: NeurIPS 2024 Datasets & Benchmarks track. — [shapiq paper](https://arxiv.org/abs/2410.01649)

**InterpretML / effector**
- InterpretML provides glassbox models (EBM, APLR, decision tree, rule list, linear) and blackbox explainers (SHAP Kernel, LIME, Morris sensitivity, partial dependence). EBMs include pairwise interactions by default, plus DP-EBMs. — [InterpretML README](https://github.com/interpretml/interpret)
- effector offers five engines (PDP, d-PDP, ALE, RHALE, SHAP-DP) with global and *regional* effects. The core needs only numpy/scipy/matplotlib/tqdm; SHAP-DP optionally uses shap or shapiq backends. — [effector README](https://github.com/givasile/effector)

**Dormant or abandoned packages**
- OmniXAI's last code commit was 2024-07-23. The 2026-06-02 commit only uploaded a SECURITY.md file. — [OmniXAI commits](https://github.com/salesforce/OmniXAI/commits/main)
- PiML ships only cp37-cp310 wheels and no sdist. — [PyPI PiML](https://pypi.org/project/PiML/)
- FastTreeSHAP's last release, 0.1.6, has only a cp39 wheel. — [PyPI fasttreeshap](https://pypi.org/project/fasttreeshap/)

### Inferences
- **FastTreeSHAP adds nothing.** It is unmaintained since 2023 and has no wheels for Vixana's Python (≥3.12). SHAP's own C++ TreeSHAP, now on nanobind, plus native booster contributions cover its use case.
- **Native booster SHAP is a zero-dependency fast path** **[UNVERIFIED this session]**: LightGBM `predict(pred_contrib=True)`, XGBoost `pred_contribs`/`pred_interactions`, CatBoost `get_feature_importance(type="ShapValues")`. These are path-dependent TreeSHAP.
- **PiML** is labelled Apache-2.0 but ships binary-only wheels for ≤3.10. In practice it cannot run on Vixana's runtime and cannot be audited. Treat it as unusable.
- **Embedding risk:** small-team projects (effector at 120 stars, shapiq from one academic group) carry bus-factor risk. Both are MIT, so vendoring or forking is allowed if they stall.

### Gaps
- Exact SHAP 0.54.1 TreeExplainer behaviour for CatBoost `shap_interaction_values` (whether it is supported and which perturbation mode) isn't stated in the docs page fetched.
- ExtraTrees isn't named explicitly on the TreeExplainer page. It is generally covered as a "scikit-learn tree model" **[UNVERIFIED]**.
- I didn't fetch interpret-core's `requires_python` (PyPI shows None). Classifiers list 3.10-3.14.

## Q2. Which methods can explain a Caruana-weighted, stacked ensemble of heterogeneous models and in-context foundation models (Kumo-Tabular, TabICLv2) on 2 CPUs? Interactions, PDP/ICE/ALE, global vs local.

### Takeaway
Shapley values are linear. So a weighted-average ensemble's attribution is the weight-sum of each member's attribution, if every member is explained with the **same value function**: interventional, same background, same output space such as probability. Use exact TreeSHAP for the GBDT/ExtraTrees members and a sampled explainer only for the expensive members (MLP, foundation models). A non-linear stacker or a foundation model needs a model-agnostic explainer (SHAP Permutation/Kernel, or shapiq with a budget) over the whole `predict_proba`. Cost is dominated by the foundation model's forward pass, so cap budgets and cache results. For FMs, shapiq's remove-and-recontextualize explainer is the only purpose-built option found.

### Cited Findings
- Tree SHAP `model_output="probability"` works only with interventional perturbation, which needs a background set (100-1000 suggested). Cost is linear in the background size. — [SHAP TreeExplainer docs](https://shap.readthedocs.io/en/latest/generated/shap.TreeExplainer.html)
- SageMaker Clarify uses the SHAP library's Kernel SHAP algorithm "through additional optimizations". — [AWS Clarify SHAP docs](https://docs.aws.amazon.com/sagemaker/latest/dg/clarify-shapley-values.html)
- shapiq's `TabularExplainer` is model-agnostic with an explicit `budget` (model evaluations), for example `explain(x, budget=256)`, and supports interaction orders up to k (k-SII, FSII). — [shapiq README](https://github.com/mmschlk/shapiq)
- `shapiq.TabPFNExplainer` explains TabPFN by *remove-and-recontextualize*: features are removed from the context and the in-context model is re-run, rather than imputed. — [shapiq README](https://github.com/mmschlk/shapiq)
- tabpfn-extensions ships SHAP and PDP utilities for TabPFN (Apache-2.0). — [tabpfn-extensions README](https://github.com/PriorLabs/tabpfn-extensions)
- effector's ALE/RHALE work on any `predict` callable. It claims "everything after the fit is free" for global and regional effects, and decomposes the variance a model explains into global (GAM-like) and regional (CALM) shares. — [effector README](https://github.com/givasile/effector)
- alibi has ALE, PD variance and permutation importance, but under BUSL-1.1. — [alibi README](https://github.com/SeldonIO/alibi), [alibi LICENSE](https://github.com/SeldonIO/alibi/blob/master/LICENSE)
- InterpretML includes Morris sensitivity and PDP blackbox explainers. EBM gives exact additive plus pairwise explanations for its own glassbox model. — [InterpretML README](https://github.com/interpretml/interpret)

### Inferences
- **Recommended design for a Caruana ensemble with weights w_i:** φ_ens = Σ w_i·φ_i in probability space. Use TreeExplainer (interventional, shared background of about 100-200 rows, `model_output="probability"`) for LightGBM, XGBoost, CatBoost and ExtraTrees. Use the linear explainer for linear members. Use the Permutation explainer or shapiq (shared background, fixed budget) for the MLP and foundation-model members. This keeps attributions exact where cheap and additive across members (the Shapley linearity axiom).
- **Exactness caveat:** mixing exact TreeSHAP with sampled estimates gives an estimate that is exact for the tree portion only. Report a residual or additivity check (sum of φ vs f(x) − E f) in the UI.
- **Stacking:** a non-linear meta-learner such as a GBM stacker breaks linearity. Either explain the whole stacked pipeline as a black box, or explain the meta-learner over base-model outputs and chain the results (an approximation).
- **Foundation models on 2 CPUs:** every coalition evaluation is a full in-context forward pass. Kernel or Permutation SHAP with about 2·(d+1)·k evaluations per row times the background size will be slow. Practical mitigations:
  - batch all coalitions into a single `predict_proba` call;
  - use a small background (k-means summary, 20-50 rows);
  - use shapiq budgets of about 256-512;
  - compute local explanations on demand only;
  - compute global importance via permutation importance on a subsample;
  - prefer the GPU (GTX 1650) for FM members.
- **Global vs local mapping:**
  - Global: mean |SHAP|, permutation importance (scikit-learn), PDP/ALE (effector or scikit-learn), interaction strength (shapiq k-SII, or TreeSHAP interaction values for GBDTs).
  - Local: SHAP waterfall and force plots, shapiq network plots, ICE curves (scikit-learn `PartialDependenceDisplay(kind="individual")` **[UNVERIFIED: docs not fetched]**).
- **ALE vs PDP:** ALE is preferred with correlated features. effector (MIT) is the only active, permissively licensed ALE implementation found. alibi's ALE is BSL, and PyALE is stale since 2024.

### Gaps
- I found no benchmark of explanation cost for TabICLv2 or Kumo-Tabular specifically. Whether TabICLv2's API is compatible with shapiq's TabPFNExplainer (or needs a thin adapter) is **[UNVERIFIED]**.
- Kumo-Tabular explanation support is unknown. Licence and API details are covered by another researcher.
- No measured 2-CPU timings were collected. Profile on Vixana's own datasets.

## Q3. What-if / counterfactual libraries: constraints, any predict_proba, licence, activity, JSON output

### Takeaway
**DiCE** (MIT, 0.12 released 2025-07-13) is the clear pick. It is model-agnostic (random, genetic and KD-tree methods on any sklearn-style `predict_proba`), supports `features_to_vary` (immutable features) and `permitted_range`, tunes diversity and proximity, and has built-in `to_json`. It is slow-moving: one release per year and 106 open issues. Wrap it, pin it, and be ready to vendor it. Everything else is unsuitable: alibi counterfactuals are BUSL and mostly TF/Keras; CARLA is a py3.7 benchmark framework abandoned in 2022-23; NICE is tiny and stale since 2023; the Google What-If Tool's widget hasn't been released since 2021. The basic "edit inputs and re-predict" what-if needs no library at all.

### Cited Findings
- DiCE frames counterfactual generation as an optimisation with diversity and proximity weights (for example `proximity_weight=1.5, diversity_weight=1.0`). It supports `features_to_vary=[...]` and `permitted_range` (for example hours between 10 and 50). Its model-agnostic methods are "Randomized sampling" and "Genetic algorithm", plus a KD-tree method. It works with sklearn, TensorFlow and PyTorch, and can derive local and global feature importance from counterfactuals. — [DiCE README](https://github.com/interpretml/DiCE)
- DiCE `CounterfactualExplanations` has `to_json()`/`from_json()` with versioned schemas (V1, V2). — [DiCE source counterfactual_explanations.py](https://github.com/interpretml/DiCE/blob/main/dice_ml/counterfactual_explanations.py)
- DiCE 0.12 (2025-07-13) is MIT and requires Python >=3.9 (classifiers through 3.12). Its last commit was 2025-07-13, it has 1.5k stars and 106 open issues. It depends on jsonschema, numpy, pandas>=2, scikit-learn, tqdm, raiutils, xgboost and lightgbm; TF/torch are optional extras. — [PyPI dice-ml](https://pypi.org/project/dice-ml/), [DiCE setup.py](https://github.com/interpretml/DiCE/blob/main/setup.py), [GitHub interpretml/DiCE](https://github.com/interpretml/DiCE)
- alibi counterfactual methods are CEM, CF and Prototype CF ("BB* TF/Keras", classification only) and CFRL (black box, needs a train set). All are under BUSL-1.1. — [alibi README](https://github.com/SeldonIO/alibi), [alibi LICENSE](https://github.com/SeldonIO/alibi/blob/master/LICENSE)
- CARLA describes itself as "a python library to benchmark counterfactual explanation and recourse models" and documents python3.7. It is MIT; the last release, 0.0.5, came out 2022-05-30 and the last push was 2023-10-02. — [CARLA README](https://github.com/carla-recourse/CARLA), [PyPI carla-recourse](https://pypi.org/project/carla-recourse/)
- NICE (PyPI NICEx) is Apache-2.0, version 0.2.3 (2022-03-31), with 25 stars and a last push of 2023-04-04. — [PyPI NICEx](https://pypi.org/project/NICEx/), [GitHub DBrughmans/NICE](https://github.com/DBrughmans/NICE)
- cfnow is MIT, version 0.0.6 (2023-09-26). — [PyPI cfnow](https://pypi.org/project/cfnow/)
- The Google What-If Tool is Apache-2.0. The `witwidget` PyPI package was last released as 1.8.1 on 2021-10-12. The repo's 2026 commits are maintenance only: removing deprecated CAIP notebooks (2026-09-21) and migrating gsutil (2026-03-06). It runs in TensorBoard or Jupyter/Colab. — [PyPI witwidget](https://pypi.org/project/witwidget/), [WIT repo](https://github.com/PAIR-code/what-if-tool)
- OmniXAI lists "What-if" (black box, local) and "Counterfactual" (black box for tabular) explainers, including MACE. It is BSD-3-Clause but dormant since 2024-07. — [OmniXAI README](https://github.com/salesforce/OmniXAI)
- Microsoft Responsible AI Toolbox (`responsibleai`/`raiwidgets`) is MIT. The last PyPI release was 0.36.0 on 2024-07-08. The repo still receives commits (Dependabot bumps through 2026-11-06, an error-analysis metric fix on 2026-10-22). — [PyPI responsibleai](https://pypi.org/project/responsibleai/), [RAI toolbox commits](https://github.com/microsoft/responsible-ai-toolbox/commits/main)

### Inferences
- **Vixana what-if = two layers.**
  - (a) **Interactive what-if:** the UI edits a feature vector; a `/predict` endpoint returns probabilities, recomputed local SHAP and ICE curves for the edited feature. That already matches Canvas.
  - (b) **Recourse:** a "what is the smallest change that flips this to class Y?" button runs DiCE (genetic or random) with immutables from the dataset schema, ranges from training min/max or user overrides, and `desired_class`/`desired_range` for regression. It returns diverse counterfactuals via `to_json()`.
- DiCE's model-agnostic mode only needs a sklearn-like wrapper, so the full Vixana ensemble and FMs can sit behind one `predict_proba` adapter. Random and genetic methods need many model calls, so FM members make counterfactual search slow on CPU. Cap `total_CFs` and the sample size, or run against a cheaper surrogate and re-verify the result on the real model.
- Licence-clean alternatives if DiCE stalls: vendor DiCE (MIT), or implement a minimal genetic or growing-spheres search. NICE (Apache-2.0) is a small algorithm worth reading for its nearest-instance approach.

### Gaps
- DiCE's Python 3.13/3.14 compatibility isn't declared (classifiers stop at 3.12). It needs a local install test on Vixana's runtime **[UNVERIFIED]**.
- I didn't verify whether RAI toolbox's counterfactual component is just DiCE (widely reported, **[UNVERIFIED]**), or whether a new RAI PyPI release is planned.

## Q4. Which can be embedded in a React UI (JSON outputs) rather than requiring their own UI framework?

### Takeaway
Use engine-only libraries (SHAP, shapiq, effector, scikit-learn, DiCE) and serialise their numpy outputs to JSON in the Python sidecar. Render with Vixana Studio's own React charts. Do **not** embed explainerdashboard (a Dash/Flask app), RAI widgets (Jupyter/Flask), WIT (TensorBoard/Jupyter) or OmniXAI's Dash dashboard. They duplicate the UI stack and can't live inside a Tauri/React shell cleanly. Use them only as UX references.

### Cited Findings
- explainerdashboard depends on dash>=3.0.4, dash-bootstrap-components, flask-simplelogin, flask-wtf, jupyter-dash, waitress, plotly, dtreeviz, graphviz and shap>=0.42.1. — [PyPI explainerdashboard](https://pypi.org/project/explainerdashboard/)
- explainerdashboard is MIT, version 0.5.8 (2026-02-08). Its last commits (2026-02) were deployment docs. It has 0 open issues reported by the API. — [GitHub explainerdashboard](https://github.com/oegedijk/explainerdashboard)
- WIT is accessed "through TensorBoard or as an extension in a Jupyter or Colab notebook". — [WIT README](https://github.com/PAIR-code/what-if-tool)
- OmniXAI provides "a GUI dashboard for visualization". — [OmniXAI README](https://github.com/salesforce/OmniXAI)
- DiCE has native `to_json()`. — [DiCE source](https://github.com/interpretml/DiCE/blob/main/dice_ml/counterfactual_explanations.py)
- shapiq returns an `InteractionValues` object holding a dict of interaction tuples to values, for example `(0, 1): 0.449`. — [shapiq README](https://github.com/mmschlk/shapiq)

### Inferences
- **JSON contracts to define:**
  - SHAP `Explanation`: `values`, `base_values` and `data` arrays, which map trivially to `{feature, value, shap}` rows.
  - shapiq: a list of `{features:[i,j], value}` (good for a network-graph component).
  - effector, scikit-learn PDP/ALE: `{grid:[...], effect:[...], ice?:[[...]]}`.
  - DiCE: its `to_json()` schema V2.
- These are small and stable, which makes them sidecar-friendly for the future Rust/Tauri shell.

### Gaps
- shapiq JSON export helper (beyond the Python object) not verified **[UNVERIFIED]**.

## Q5. What exceeds SageMaker Clarify and Canvas what-if?

### Takeaway
The bar is low and falling. **SageMaker Clarify is closed to new customers, with no new features planned.** AWS now tells users to "pip install shap" directly. Canvas what-if for tabular models is just sliders, re-prediction and "column impact" percentages; counterfactual recourse is absent. Vixana can clearly exceed both with: exact TreeSHAP plus ensemble-consistent attributions, Shapley *interactions* (shapiq), ALE and regional effects (effector), ICE, counterfactual recourse with immutables and ranges (DiCE), and fairness or segment slices computed locally (Clarify's bias metrics are plain formulas).

### Cited Findings
- "Amazon SageMaker Clarify is no longer open to new customers… we do not plan to introduce new features." AWS's replacement guidance: bias metrics are "standardized arithmetic", reproduced with pandas and scikit-learn, and "SHAP is the same engine Clarify uses" (`pip install shap`). — [AWS Clarify availability change](https://docs.aws.amazon.com/sagemaker/latest/dg/clarify-availability-change.html)
- Clarify outputs: bias reports (`analysis.json`, with DPL, DI and similar pre- and post-training metrics), per-instance local SHAP (`explanations_shap/out.csv`), global SHAP, partial dependence plots, and Model Monitor drift baselines. — [AWS Clarify availability change](https://docs.aws.amazon.com/sagemaker/latest/dg/clarify-availability-change.html)
- Clarify uses Kernel SHAP via the SHAP library. — [AWS Clarify SHAP docs](https://docs.aws.amazon.com/sagemaker/latest/dg/clarify-shapley-values.html)
- Canvas single prediction: change column values (number or label dropdown), click Update, see the prediction, and download a chart or CSV. It relies on an asynchronous inference endpoint that "shuts down after being idle… for two hours". — [AWS Canvas single predictions](https://docs.aws.amazon.com/sagemaker/latest/dg/canvas-make-predictions-single.html)
- Canvas "column impact" is a percentage weight per column on the Analyze, Overview tab. The Canvas FAQ says per-prediction column impact is shown when generating predictions. "What-if scenarios" exist for single-item forecasting (for example price vs units sold). — [AWS Canvas evaluate model](https://docs.aws.amazon.com/sagemaker/latest/dg/canvas-scoring.html), [AWS Canvas forecasting insights](https://docs.aws.amazon.com/sagemaker/latest/dg/canvas-additional-insights.html), [Canvas FAQ](https://aws.amazon.com/sagemaker-ai/canvas/faqs)

### Inferences
**Feature-by-feature beat list (Vixana vs AWS):**
1. **Exactness:** exact TreeSHAP for GBDT members vs Clarify's sampled Kernel SHAP. It is also faster and deterministic.
2. **Interactions:** pairwise TreeSHAP interaction values and any-order shapiq k-SII/FSII with network plots. Clarify and Canvas expose no interactions.
3. **ALE and regional effects** (effector) in addition to PDP. Clarify has PDP only; Canvas has neither.
4. **ICE curves** on the what-if screen: show how the prediction moves along each feature for *this* row. Canvas only re-predicts point values.
5. **Counterfactual recourse** (DiCE): "minimal, diverse changes to reach outcome Y", respecting immutables and ranges. Neither Clarify nor Canvas offers this.
6. **Local, instant, offline:** no endpoint that idles out after 2 hours, and no data leaves the machine.
7. **Fairness and segment slices:** reproduce Clarify's published DPL/DI/DPPL formulas locally (AWS itself says this is plain pandas and scikit-learn) and add error-analysis slices. Fairlearn is **[UNVERIFIED licence/status this session]**; it was out of scope.
8. **Foundation-model explanations** via remove-and-recontextualize (shapiq). AWS has no equivalent for in-context tabular FMs.

### Gaps
- I couldn't confirm whether per-prediction column impact in Canvas is available for every model type. The search summary flagged this as uncertain.
- I didn't check whether Canvas itself has an availability change like Clarify's.

## Recommendation summary (for the report writer)
- **Explanations stack:**
  - **SHAP** (MIT): TreeExplainer interventional for trees, Permutation for others.
  - **shapiq** (MIT): interactions plus FM remove-and-recontextualize.
  - **effector** (MIT): ALE, RHALE and regional effects.
  - **scikit-learn inspection** (BSD-3-Clause): PDP, ICE and permutation importance.
  - Optional: **InterpretML EBM** (MIT) as a glassbox model; **captum** (BSD-3-Clause) only for torch gradient methods.
- **What-if stack:**
  - An in-house predict endpoint for interactive edits, plus ICE.
  - **DiCE** (MIT) for counterfactual recourse with `features_to_vary`, `permitted_range` and `to_json()`.
- **Exclude:** alibi and alibi-detect (BUSL-1.1), dalex (GPL-3.0), Quantus (LGPL-3.0+).
- **Exclude as stale or binary-only:** FastTreeSHAP, PiML, LIME, OmniXAI, CARLA, NICE, PDPbox, witwidget.
- **Use as UX reference only:** explainerdashboard, RAI toolbox, WIT.
