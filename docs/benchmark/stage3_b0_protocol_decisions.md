# Stage 3 B0 evaluation protocol decision record

Status: **draft, blocked by exact unresolved decisions** (2026-10-24). This is a source-level review packet. It is neither an independently frozen protocol nor authority to access datasets or execute benchmarks.

## Primary metadata recovered without dataset rows

The [OpenML task API](https://docs.openml.org/reference/tasks/) reports the following for the exact B0 task IDs. The SHA-256 values below identify the raw JSON metadata responses observed on 2026-10-23; they are **not dataset content hashes** or split-file hashes.

| Task | Task metadata | Dataset metadata | Procedure | OpenML evaluation measure |
|---|---|---|---|---|
| credit-g, 168757, 31/v1, `class` | [task JSON](https://www.openml.org/api/v1/json/task/168757), `85d7f40ac2abb0693d6ce7e9c17f142e0f8cacc1a20a76694b3d3623b24b360e` | [dataset JSON](https://www.openml.org/api/v1/json/data/31), `0a42592519aeb3f473eac041a5b65c9054d46cf94665c489386dbe3371348f6a` | procedure 1, crossvalidation, 1 repeat, 10 folds, stratified | predictive_accuracy |
| covertype, 7593, 1596/v4, `class` | [task JSON](https://www.openml.org/api/v1/json/task/7593), `70f36bdf86a13b97b7c488d654a3e09ec881e1c6751649e86b49cb15fc6a4775` | [dataset JSON](https://www.openml.org/api/v1/json/data/1596), `ad626c4d13a55b46cc8da522dc917a62542a30ed3572217e1e779c95219abd04` | procedure 1, crossvalidation, 1 repeat, 10 folds, stratified | no measure in response |
| california_housing, 362423, 43939/v1, `median_house_value` | [task JSON](https://www.openml.org/api/v1/json/task/362423), `cdd1a20e903a367a351fb30ad604d050dfeab291c202b87e5f87b0857dc252f1` | [dataset JSON](https://www.openml.org/api/v1/json/data/43939), `052a47b7b2af4590868110ca747ceb7e2abed197dd43e65f433a659fbf56b373` | procedure 1, crossvalidation, 1 repeat, 10 folds; stratification unspecified | mean_absolute_error |

The raw task JSON responses were fetched again on 2026-10-24 and matched these exact SHA-256 values. The task responses name the split ARFF URLs. The dataset API lists `Public`, `Public`, and `public` respectively as license metadata; this is not a rights review or admission decision.

## Authorized official split artifact verification

Under `AUTHORIZE_STAGE3_B0_OFFICIAL_OPENML_SPLIT_READONLY_PINNING_1`, only the three task split ARFF files were retrieved. Each source URL came from the current task JSON and returned HTTP 301 to the same task path on `www.openml.org`, then HTTP 200. California Housing's task JSON contains `openml.org//api_splits`; that exact URL was requested and the redirect normalized the doubled slash. The complete source URLs, redirect chains, byte lengths, membership digests, and immutable evidence records are in [the pin manifest](stage3_b0_official_split_pins.json).

| Task | Split ARFF SHA-256 | Bytes | Split row indices | TRAIN/TEST memberships |
|---|---|---:|---:|---:|
| [168757](https://www.openml.org/api_splits/get/168757/Task_168757_splits.arff) | `71a9403433b9461501ecddd9388889c519d423fbaf33a4f5832484ed8dece7b5` | 138,037 | 0–999 (1,000) | 10,000 |
| [7593](https://www.openml.org/api_splits/get/7593/Task_7593_splits.arff) | `3658598c9b144e6c237a4734c7ffb53dcc3642105f8ea86a0c670614f09c2088` | 97,080,066 | 0–581,011 (581,012) | 5,810,120 |
| [362423](https://www.openml.org/api_splits/get/362423/Task_362423_splits.arff) | `9f9c96fc2e1c16e4431bd7660aafbf011a791af6caaedead5e7d84f842f048f2` | 3,170,807 | 0–20,639 (20,640) | 206,400 |

All three ARFF schemas are `type,rowid,repeat,fold`; none declares `sample`. The observed repeat is `0` and observed folds are `0–9` in every task. For each task and fold, TRAIN and TEST are nonempty, disjoint, and cover the observed row index population. Each row appears in TEST exactly once across the ten folds and in TRAIN for the remaining nine. Duplicate or conflicting memberships were rejected by the verifier. These row counts are **derived from split files only**; no dataset file was retrieved, so dataset row-count and content correspondence remain unverified. Task JSON binds dataset IDs and targets; the listed dataset versions still rely on the previously pinned dataset metadata, not on split ARFF contents. No split bytes are checked into Git; the manifest pins their SHA-256 and per-fold canonical membership digests. Source bytes are verified and split membership is structurally verified. Dataset admission, scientific execution, and independent protocol approval remain absent.

[AMLB v2.1.7 config](https://raw.githubusercontent.com/openml/automlbenchmark/v2.1.7/resources/config.yaml) at tag commit `73823c55d8674761aab25520a75cbeea065ca124` (config SHA-256 `7a7c6fe7ac4b5697f7919aaac830a5e4e1c65f98919f1690fd7c7e6815fb3d48`) defaults to ten folds and primary metrics AUC for binary classification, log loss for multiclass classification, and RMSE for regression. AMLB's [benchmark definition](https://openml.github.io/automlbenchmark/docs/extending/benchmark/) says OpenML task definitions provide the splits; its [reproduction guidance](https://openml.github.io/automlbenchmark/docs/using/reproducing/) says the splits are supplied by OpenML rather than generated from framework seeds. AMLB v2.1.7 is a **reference**, not an approved version for this B0 pilot.

## Proposed B0 primary metric policy for Science review

| Frozen task | Proposed primary reporting and optimization objective | Direction | OpenML task evaluation measure | Required output |
|---|---|---|---|---|
| credit-g 168757 | ROC-AUC (`roc_auc`; AMLB `auc`) | Maximize | `predictive_accuracy` | Class probabilities with stable class order and positive-class identity |
| covertype 7593 | Log loss (`log_loss`; AMLB `logloss`) | Minimize | No measure in the task response | Probabilities for every class in stable order |
| california_housing 362423 | MAE (`mean_absolute_error`; AMLB `mae`) | Minimize | `mean_absolute_error` | Finite scalar predictions |

**Recommendation:** retain the previously declared B0 metrics and require objective-aligned model search/selection for the primary comparison. OpenML's task evaluation measure is metadata about the source task; it does not silently replace the B0 research objective. A framework optimized for RMSE and later scored with MAE is an *objective-mismatched* comparator, even if its MAE is recomputed correctly. A framework with only leaderboard sorting by MAE may still use another metric for search or early stopping. Such comparators must fail the objective-alignment gate until the full selected build/configuration is verified, or Science and the owner explicitly approve a different comparison question or exclude that comparator from the primary claim.

The [non-executing AMLB v2.1.7 candidate benchmark definition](stage3_b0_amlb_candidate.yaml) names only the three exact OpenML tasks, ten official fold indices, and metric lists with `auc`, `logloss`, and `mae` first. Its raw-byte SHA-256 is `283a0b516e5748815aa53e9e861ce801b6c6d95ca572e86629367e51d6f63b32`; parsed canonical JSON digest is `12993019cffde428d7fe29cd1926f8512a18cefed4cbc08268661ee54cdbd696`. The [v2.1.7 task-definition example](https://github.com/openml/automlbenchmark/blob/73823c55d8674761aab25520a75cbeea065ca124/resources/benchmarks/test.yaml) uses `openml_task_id`, `metric` lists, and `folds`. [BenchmarkTask/TaskConfig](https://github.com/openml/automlbenchmark/blob/73823c55d8674761aab25520a75cbeea065ca124/amlb/benchmark.py) passes the first metric as `config.metric`. The candidate YAML was parsed offline and checked against exact IDs, order, and folds. It contains no budget, seed, hardware, framework build, or authorization decision. Editing this definition alone does **not** prove framework-specific objective support.

### Comparator objective compatibility at the pinned source level

The source column cites AMLB v2.1.7 adapter files at the pinned commit. The [frameworks.yaml](https://github.com/openml/automlbenchmark/blob/73823c55d8674761aab25520a75cbeea065ca124/resources/frameworks.yaml) source SHA-256 is `aff52894154a0703564e25f2ba55d42227980cfb461aec9e867aae13e33b950c`; its definitions use dynamic `stable` versions, so no selected framework build is pinned here. `MAPPING_ONLY` means an adapter passes a compatible objective argument in source, with runtime behavior still unverified. `NOT_VERIFIED` and `UNSUPPORTED` cannot enter the primary objective-aligned result chain. Every comparator's final score still requires independent VIXANA recomputation from held-out predictions; none was performed.

| Comparator | `auc` / `logloss` / `mae` mapping and source | Search, selection, stopping finding | B0 MAE status |
|---|---|---|---|
| VIXANA Core | [Core V1 mainline](../../backend/automl/v6/v6_mainline.py) now validates regression MAE as `FAVOR_LOWER` and directly scores scalar predictions with MAE. The separate [preprocessing OOF search](../../backend/automl/v6/preprocessing_search.py) already has MAE scoring and complete-coverage checks. | Source-level MAE finalist selection is implemented and covered by synthetic no-fit tests. Mainline finalist ranking uses the designated inner validation partition; only preprocessing survivor search uses complete OOF. The Core source portfolio snapshot is pinned in the candidate manifest; B0 adapter, selected preprocessing mode, and finalist-selection eligibility remain unresolved. | **SOURCE_IMPLEMENTED_B0_ADAPTER_NOT_VERIFIED** |
| VIXANA Semantic | Uses the proposed B0 metric policy, but no B0 semantic comparator adapter/configuration or objective receipt is pinned. The previously researched Modeling LLM and `PHASE3C_R4_DIVERSITY_STATIC_V1` remain preserved. | Whether semantic assistance leaves the deterministic selector on the identical metric, folds, and resource policy is unverified. | **NOT_VERIFIED** |
| [AutoGluon](https://github.com/openml/automlbenchmark/blob/73823c55d8674761aab25520a75cbeea065ca124/frameworks/AutoGluon/exec.py) | `auc→roc_auc`, `logloss→log_loss`, `mae→mean_absolute_error`; adapter passes `eval_metric=perf_metric.name`. | Source routes the requested metric to `TabularPredictor`; selected build, internal learner behavior, and search/early-stop parity need verification. Unknown metric only warns, so B0 binding must fail closed. | **MAPPING_ONLY**; runtime unverified |
| [H2O AutoML](https://github.com/openml/automlbenchmark/blob/73823c55d8674761aab25520a75cbeea065ca124/frameworks/H2OAutoML/exec.py) | `auc→AUC`, `logloss→logloss`, `mae→mae`; the original adapter passes `sort_metric` and forwards non-private `framework_params` to the constructor. | The [versioned B0 override](../../tools/release_engineering/stage3_h2o_b0_objective.py) requests task-specific `stopping_metric`, including `MAE` for California Housing, through that parameter path. [H2O 3.46.0.12 API documentation](https://docs.h2o.ai/h2o/latest-stable/h2o-docs/automl.html) lists MAE for both controls. This is configuration intent for a proposed API version; no selected build or internal model-family parity is verified. | **NOT_VERIFIED**; sort and stop requested |
| [FLAML](https://github.com/openml/automlbenchmark/blob/73823c55d8674761aab25520a75cbeea065ca124/frameworks/flaml/exec.py) | `auc→roc_auc`, `logloss→log_loss`, `mae→mae`; adapter passes `metric=perf_metric` to `AutoML.fit`. [FLAML documents](https://microsoft.github.io/FLAML/docs/Use-Cases/Task-Oriented-AutoML/) built-in `roc_auc` as minimizing `1−AUC` and loss metrics as minimizing loss. | Search argument is mapped; selected build and actual search/early-stop behavior remain unverified. Unknown metric falls back to `auto`, so the binding must refuse substitutions. | **MAPPING_ONLY**; runtime unverified |
| [GAMA](https://github.com/openml/automlbenchmark/blob/73823c55d8674761aab25520a75cbeea065ca124/frameworks/GAMA/exec.py) | `auc→roc_auc`, `logloss→neg_log_loss`, `mae→neg_mean_absolute_error`; adapter passes `scoring` into `GamaClassifier/Regressor`. Negative loss is maximized, preserving the intended minimization order. | Source maps the search score and raises for unknown metrics. Selected build and runtime search behavior remain unverified. | **MAPPING_ONLY**; runtime unverified |
| [Tuned Random Forest](https://github.com/openml/automlbenchmark/blob/73823c55d8674761aab25520a75cbeea065ca124/frameworks/TunedRandomForest/exec.py) | `auc→roc_auc`, `logloss→neg_log_loss`, `mae→neg_mean_absolute_error`; `cross_validate(scoring=metric)` ranks `max_features`. | Objective enters hyperparameter selection. Tree growth later stops on time, memory, or configured forest size, rather than metric convergence. Selected scikit-learn build and B0 tuning budget are not pinned. | **MAPPING_ONLY**; runtime unverified |

All AMLB classification adapters above emit class probabilities in source; regression adapters emit scalar predictions. These source paths support the output *shape* required by the proposed metrics, but class ordering, complete prediction custody, calibration policy, and actual metric recomputation still need independent verification. AMLB's [result scorer](https://github.com/openml/automlbenchmark/blob/73823c55d8674761aab25520a75cbeea065ca124/amlb/results.py) computes metrics from prediction/truth records and negates the main scoreboard result for minimizing metrics. Its raw `mae`/`logloss` columns remain positive losses. VIXANA receipt scores use the positive loss with `MINIMIZE`; AMLB scoreboard sign conventions must be normalized explicitly before comparison. That AMLB computation is source evidence, not the later independent VIXANA recomputation requirement.

The versioned [B0 objective binding](../../tools/release_engineering/stage3_benchmark_objectives.py) joins the frozen task, slot, proposed protocol and metric direction to the requested objective, mapped adapter argument, source digest, candidate configuration digest, support state, prediction requirement, and v1/v2 receipt metric identity. It rejects substitution, wrong direction, unsupported claims of verification, and unsupported/unverified objective receipt linkage. This is a separate `/1` contract, so the existing protocol and receipt schemas are unchanged. Its status is `PROPOSED_SCIENCE_REVIEW_PENDING`, with `runtime_objective_verified=false` and no **verified build** digest. The new candidate configuration object binds its own digest to this objective binding without claiming that a framework build exists.

### Source remediation and comparator freeze-readiness candidate

Core V1's exact MAE restriction was the missing regression entry in `SUPPORTED_METRIC_MAPPINGS` plus the absence of an MAE branch in `score_predictions_deterministic`. Both now use `mae` and `FAVOR_LOWER`. The same requested `MetricSpec` is passed into preprocessing search, fold/OOF scoring, feature-candidate ranking, the mainline candidate scorer, finalist ranking, the locked-refit outer metric record, and provenance. Preprocessing search now validates task, metric, and direction at entry. Mainline scorer rejects empty, non-finite, or wrong-shaped predictions; worker row IDs must equal the requested evaluation rows; valid candidate evidence requires finite score and prediction/metric digests; finalist ranking rejects mixed metric IDs or directions. RMSE remains a separate, unchanged regression objective. Synthetic no-fit tests cover MAE versus RMSE numerical difference, metric rejection, MAE ranking, and recorded outer metric. These tests establish the deterministic *source path*, not empirical competitiveness.

The mainline's raw and transformed finalist candidates are evaluated on one designated inner-search validation partition. The optional preprocessing survivor search instead reconstructs complete development OOF evidence and rejects coverage gaps. The source correction does **not** make the mainline finalist selection complete OOF; that would alter fit arithmetic and the frozen Core V1 selection design. Science must decide whether this development-selection design is eligible for the B0 primary comparison or requires a separately reviewed Core configuration. No full-OOF claim is made for the Core finalist.

The original pinned AMLB H2O adapter has `sort_metric=...` and forwards non-underscore `config.framework_params` into `H2OAutoML`. The [B0 override contract](../../tools/release_engineering/stage3_h2o_b0_objective.py) proposes exact `AUC/AUC`, `logloss/logloss`, and `mae/MAE` sort/stopping pairs. Its immutable digest fails closed on unknown task, substituted metric, or changed parameter. Mocked constructor forwarding tests check the intended argument path. [H2O's AutoML documentation for the observed 3.46.0.12 API](https://docs.h2o.ai/h2o/latest-stable/h2o-docs/automl.html) describes `stopping_metric` as controlling early stopping in random grid searches and individual models, while `sort_metric` controls final leaderboard order. [The stopping-metric reference](https://docs.h2o.ai/h2o/latest-stable/h2o-docs/data-science/algo-params/stopping_metric.html) lists MAE. This does not show that every H2O model family, GLM internal search, stacked ensemble, or selected executable build optimizes MAE throughout. H2O remains **NOT_VERIFIED** for primary-comparison eligibility until selected-build behavior is checked.

The canonical [seven-comparator candidate manifest](stage3_b0_comparator_candidates.json) has raw SHA-256 `42f5cb7d180f1a9698427d369d9f88160cbdfc0595fa54361cf37f2baba74e23` and schema `/2`. Its [validator and per-slot configuration binding](../../tools/release_engineering/stage3_b0_comparator_configs.py) derive a digest for each comparator entry, exact task objective, and proposed build candidate, then bind them to the protocol, frozen B0 slot, and existing objective-binding digest. Every entry records the proposed release, source path/revision/hash, published top-level artifact metadata, unresolved dependency evidence, candidate settings, three objective mappings, output requirement, and blockers. Changing the manifest, source mapping, protocol, task, slot, or objective binding invalidates a derived configuration identity. Existing v1/v2 receipt checks remain reference-only; Core, Semantic, and H2O cannot produce a verified objective claim from these candidate records.

### Comparator eligibility recommendation and internal selection

Core V1 builds its dataset profile from the outer-training partition and computes candidate feature programs from inner-fit features and targets. Raw and transformed learner candidates train on `inner_fit` and score on the single `inner_search_validation` partition. The requested metric ranks those candidate records and freezes the finalist before the selected learner is refit on `outer_train` and scored on `outer_evaluation`. The no-fit partition regression checks those row identities at the worker seam. The source rejects overlap between outer evaluation and search rows. Outer-evaluation labels are extracted early but their first use in this path is the locked-refit evaluation; source inspection found no route into finalist selection. This is a **source-level leakage finding**, not a runtime certification. Optional preprocessing survivor search uses complete development OOF over `outer_train`, which includes the inner-validation rows. If enabled, that stage can use inner-validation labels before mainline finalist ranking; it does not contaminate the held-out outer fold, but the inner validation is then reused for multiple selection steps and is not an independent final development check. The B0 preprocessing mode must be predeclared and reviewed.

**Recommendation for Science:** retain the single inner-validation Core V1 as a conditional B0 system comparator, with raw preprocessing as the proposed initial mode unless a separate policy approves optional survivor search. Equal official outer folds, held-out evaluation rows, metric recomputation, and comparable precommitted resource ceilings can support a valid paired comparison of *complete AutoML systems* even when their internal search methods differ. They do not make the internal selectors statistically equivalent or isolate an algorithmic component. A single validation partition may make Core's winner sensitive to its inner split, especially on smaller training folds. Before eligibility approval, predeclare the inner split/seed policy and a development-only winner-stability or sensitivity check that cannot inspect outer-evaluation outcomes. Retain the current approach if partition integrity, objective alignment, and stability evidence are adequate for the system-level claim; consider a separately costed complete-inner-OOF variant if instability is material. No OOF redesign or numerical stability threshold is approved here.

| Comparator | Source-level search/selection and stopping | Proposed primary-comparison disposition |
|---|---|---|
| VIXANA Core | Exact MAE/AUC/log-loss finalist metric in mainline; one inner validation partition; optional preprocessing search uses complete OOF. Locked outer refit follows selection. | **Conditional Science review.** Pin a B0 adapter, selection/preprocessing mode, budget and seed, then verify output custody and runtime path. |
| VIXANA Semantic | `modeling_agent_boundary.py` defines proposal validation; `modeling_agent_shadow.py` is a development shadow and cannot alter production winners. No active B0 Semantic adapter or selected model exists. Historical `PHASE3C_R4_DIVERSITY_STATIC_V1` is a preserved portfolio reference, not this comparator. | **Exclude from primary set now.** Admit only after an implemented, deterministic-control-preserving incremental comparator has its own source/build and runtime evidence; compare its marginal value against the same Core. |
| AutoGluon | AMLB passes exact `eval_metric` to `TabularPredictor`; the framework performs its own search and best-model selection. Presets, learner-level stopping, and final output need selected-build checks. | **Conditional candidate.** Source objective mapping is present; selected-build behavior and class order unverified. |
| H2O AutoML | AMLB maps leaderboard `sort_metric` and forwards task-specific `stopping_metric`; these are distinct controls. Internal family and ensemble behavior is unverified. | **Conditional candidate, not objective-eligible yet.** Require selected-build evidence for all relevant model families or explicitly limit the primary claim. |
| FLAML | AMLB sends mapped metric to `AutoML.fit` with time budget and core count. Internal search and learner stopping need selected-build checks. | **Conditional candidate.** Source objective mapping is present; runtime unverified. |
| GAMA | AMLB sends `roc_auc` or negated loss scorer to the GAMA constructor, with time/memory/core controls. Internal search uses its own optimizer. | **Conditional candidate.** Check pinned release and output ordering before inclusion. |
| Tuned Random Forest | AMLB scores up to ten `max_features` values through five-fold CV and maximizes the scorer; negative loss preserves MAE/log-loss minimization. Tree growth stops by time, memory, or 2,000-tree cap rather than metric convergence. | **Conditional candidate.** This is a narrower baseline with different stopping semantics; retain that label in analysis. |

The common outer folds, primary metric, independent prediction scoring, budget and hardware policy define the comparison estimand. The internal methods may legitimately differ; any claim of equal *search procedures* would be unsupported. Candidate inclusion should require exact task/slot/source/build identities, objective-aligned search and final selection, compatible prediction shape and class order, complete dependency closure, selected-build runtime evidence, and independent Science/owner approval. Failure of any required gate excludes a comparator from the primary claim. A separately approved descriptive result may record an objective mismatch without implying primary eligibility.

### Published build candidates and dependency closure

The manifest proposes **CPython 3.11 on Linux x86_64** as a common resolution target; its actual operating-system, glibc, wheel, Java, and host parity compatibility have not been demonstrated. This avoids treating the present Python 3.14 host as eligible for [AutoGluon Tabular 1.6.3](https://pypi.org/project/autogluon.tabular/1.6.3/), whose published metadata requires Python `<3.14,>=3.10`. Exact filenames, PyPI-published SHA-256 values, and metadata URLs are in the manifest. Those digests were originally read from public [PyPI JSON metadata](https://docs.pypi.org/api/json/) as published-only assertions; the later byte-verification investigation is recorded below.

| Candidate | Proposed top-level release/artifact identity | Source and configuration identity | Closure gap |
|---|---|---|---|
| VIXANA Core | Existing Stage 2 candidate versions: NumPy 2.3.5, scikit-learn 1.8.0, plus CatBoost 1.2.10 as a new published candidate. | Repository commit `88614807c1b4deda62b6d312170715924f0bbc6f`, tree `d8579ee47f4c133c47c50833c674d1777adceabc`; Core mainline, selection and preprocessing source hashes in manifest. Classification portfolio: logistic regression, histogram gradient boosting, extra trees, CatBoost; regression replaces logistic with ridge. Raw view is default; optional preprocessing search must be selected before B0. | No B0 adapter, full transitive Core lock, or selected run configuration. |
| VIXANA Semantic | No selected release or active build candidate. | Same repository source snapshot; proposal boundary, shadow path, and historical static portfolio file hashes are recorded separately. The historical static portfolio is not the active Semantic comparator. | Comparator implementation and all build/runtime evidence absent. |
| AutoGluon | `autogluon.tabular==1.6.3`, published universal wheel. | AMLB v2.1.7 adapter at `73823c55d8674761aab25520a75cbeea065ca124`; default framework params proposed empty. | Transitive AutoGluon packages/presets and selected runtime unresolved. |
| H2O AutoML | `h2o==3.46.0.12`, published source distribution. | Same AMLB revision; exact per-task sort/stopping override digests. | Source build, Java version, transitive/environment lock, and family-level objective behavior unresolved. |
| FLAML | `flaml==2.7.0`, published universal wheel. | Same AMLB revision; default framework params proposed empty. | Full optimizer/learner extras and Python/platform support unresolved. |
| GAMA | `gama==23.0.0.post1`, published universal wheel. | Same AMLB revision; default framework params proposed empty. | Full scikit-learn/category-encoder dependency set and adapter compatibility unresolved. |
| Tuned Random Forest | `scikit-learn==1.8.0`, published CPython 3.11 Linux wheel. | Same AMLB revision; `n_estimators=2000` from its framework definition. Adapter defaults include five CV folds, up to ten `max_features` values, ten-tree growth steps, 90% tuning fraction, and time/memory safeguards. | Full scikit-learn/AMLB transitive lock and target platform proof unresolved. |

The existing `deploy/stage2/requirements-r21-selected-lock.txt` and `requirements-science-core-lock.txt` pin only subsets and are not an executable B0 closure. `backend/requirements.txt` and `backend/requirements-stage3-optional.txt` contain unpinned entries. AMLB's pinned framework definition still says `stable`, not a release identity. The original `/2` candidate manifest therefore retains `CANDIDATE_UNRESOLVED`: `dependency_resolution_evidence=null`, `dependency_lock_sha256=null`, `distribution_bytes_verified=false`, `platform_compatibility_verified=false`, and `runtime_verification_status=NOT_VERIFIED`. H2O also lacks a selected Java runtime. Its published package SHA-256 is an upstream metadata assertion in that manifest; the separate investigation below records later local byte attestations without rewriting the proposal. The current canonical validator rejects altered readiness claims and missing provenance in its pinned configuration; a verified-closure extension must check an actual resolver report, every transitive artifact and hash, marker/extras choice, wheel or sdist build provenance, OS/Python/Java compatibility, and a reproducible lock before any status can advance.

### B0 dependency artifact investigation, 2026-10-24

The previous `/2` candidate manifest remains the immutable **proposal** (`42f5cb7d180f1a9698427d369d9f88160cbdfc0595fa54361cf37f2baba74e23`); its published-only artifact fields and `CANDIDATE_UNRESOLVED` status were not rewritten. A separate [versioned environment evidence contract](../../tools/release_engineering/stage3_b0_dependency_evidence.py) binds locally reverified wheel closure bytes to the same source snapshot, exact candidate configuration, three task objectives, protocol, slot, and v1/v2 receipt reference. It cannot grant runtime or Science status. The resolution target was CPython 3.11.15, Linux x86_64, manylinux 2.28. `uv 0.11.15` resolved with `--only-binary :all:`; a deterministic wheel-tag selector chose one wheel per locked package. The verifier checks every local byte hash against its archived official PyPI version JSON, exact package/version/WHEEL metadata, active dependency extras and markers, transitive coverage, Python constraints, candidate framework identity, and pin digests. It never installs or imports a candidate package.

| Candidate | Scoped binary graph and key resolved versions | Canonical environment digest | Remaining boundary |
|---|---|---|---|
| [Core](stage3_b0_environments/core/manifest.json) | 22 wheels; NumPy 2.3.5, scikit-learn 1.8.0, CatBoost 1.2.10 | `e2fe6330e9f41872e29af2edd0880d98f4d850e5f0ec48627119765ccc298cc7` | Modeling-library roots only; full VIXANA application/B0 adapter, single-inner-validation eligibility, budget and runtime remain open. |
| [Tuned RF](stage3_b0_environments/tuned_rf/manifest.json) | 12 wheels; scikit-learn 1.8.0, NumPy 2.4.6 | `a0dcd9b0220c0c7f003aed176ea457eac7aa8da2347f975aa7bf67bc32e93750` | AMLB adapter libraries only; full runner, effective resource/config behavior and runtime open. |
| [FLAML](stage3_b0_environments/flaml/manifest.json) | 17 wheels; FLAML 2.7.0 with `automl` extra, XGBoost 2.1.4, NumPy 2.4.6 | `c8e80d113c230eeb3cb31843416554704daeb66dbba2a65419746e76026048de` | AMLB adapter libraries only; native OpenMP, full runner and selected-build objective behavior open. |
| [AutoGluon](stage3_b0_environments/autogluon/manifest.json) | 43 wheels; `autogluon.tabular[skex]` 1.6.3, scikit-learn 1.9.1, NumPy 2.4.6 | `e3f67eb9afa3dfec86c91fc3cd059d753f501467666521c368a52ab8ecf6b129` | Scoped tabular adapter roots; stock AMLB setup also installs the AutoGluon metapackage. Native MPI, full runner, framework presets and runtime open. |
| [GAMA](stage3_b0_environments/unresolved.json) | Top-level `gama` 23.0.0.post1 wheel bytes verified; binary-only resolution stops at `stopit>=1.1.1`, for which PyPI supplies source archives only. | No complete lock | `BLOCKED_SOURCE_BUILD_REQUIRED`; GAMA also requires scikit-learn `<1.3`, so isolation from Core/RF 1.8.0 is necessary. No source build was performed. |
| [H2O AutoML](stage3_b0_environments/unresolved.json) | `h2o` 3.46.0.12 source archive bytes verified; PyPI supplies no wheel for this version. | No complete lock | `BLOCKED_SOURCE_BUILD_REQUIRED`; Java and NumPy compatibility, adapter execution and MAE family-level objective parity remain unverified. No source build was performed. |
| VIXANA Semantic | No active implemented B0 comparator build. | No lock | Preserve shadow work and proposed primary exclusion pending Science. |

All four manifest files and their [input requirements](stage3_b0_environments/core/requirements.in) and `pylock.toml` files are durable source evidence; 55 unique wheel files and archived PyPI JSON responses remain in ignored `artifacts/stage3_b0_dependency_closure/`. The verified selected wheel bytes total 993,886,720 bytes. The raw [native inventory](stage3_b0_native_inventory.json) SHA-256 is `d4f5bca96dd1739b5d556cbd39048e34aba5ac6321ea215f65754ad3c869ed1f`. Static ELF `DT_NEEDED` inspection found no parse errors. AutoGluon includes an external/system `libmpi.so.12` dependency; FLAML includes `libgomp.so.1`; common system C/C++ libraries are also listed. Static names are **not** a successful dynamic-link or runtime proof. The H2O source archive contains `h2o/backend/bin/h2o.jar`; its [published documentation](https://docs.h2o.ai/h2o/latest-stable/h2o-docs/welcome.html?highlight=java) identifies Java 8–17 and NumPy `<2` as candidate prerequisites for the cited release. This requires an isolated H2O environment and a selected, verified Java runtime; H2O cannot share Core's NumPy 2.3.5.

The [unresolved evidence manifest](stage3_b0_environments/unresolved.json) has canonical digest `171e56dd6dddabc189c4867eba1042b43a2267fa805decf8c442f78aac16dfbb`. It records the exact binary-only resolver failures, GAMA wheel and `stopit` source archive identities, H2O source archive identity, official metadata URLs and locally measured hashes. The GAMA wheel SHA-256 is `5762808d13bf6c047982966b2453400394380bfa7ab94c7d58f41eb03ba03d8f`; `stopit-1.1.2.tar.gz` is `f7f39c583fd92027bd9d06127b259aee7a5b7945c1f1fa56263811e1e766996d`; `h2o-3.46.0.12.tar.gz` is `64279024cadea9c19ed49580c7733aa21bb9aff302805a1ae2f6cdf2e3cea0d3`. These verified source archive bytes do **not** establish built-wheel or dependency closure identity.

The pinned AMLB v2.1.7 shared `requirements.txt` historically fixes NumPy 1.24.2, psutil 5.8.0 and pyarrow 11.0.0. These conflict with the proposed Core NumPy 2.3.5 and modern AutoGluon constraints, and psutil 5.8.0 lacks a suitable CPython 3.11 wheel. The scoped environments therefore use AMLB's pinned adapter **source** with modern, separately resolved shared library roots; they are not reproductions of its stock setup environment. AMLB's `stable` FLAML setup requests `<2`, whereas the existing candidate explicitly proposes 2.7.0. No framework version was silently substituted. These departures, plus the missing full runner closure, must be reviewed before executable build claims. Independently isolated comparator processes are the proposed path; shared official outer folds, hardware and budgets are separate Science decisions.

The status `DEPENDENCY_CLOSED_CANDIDATE` applies only to each **declared scoped Python distribution graph**. Artifact bytes were verified; Python wheel tags and package metadata match the target. Actual interpreter/platform installation, native linking, framework execution, objectives, predictions, performance, complete benchmark process, and Science eligibility remain unverified. No package was installed, imported, built, or fitted. The most defensible next engineering step is to complete the full AMLB runner and Core B0 adapter closure in isolated environments, then seek separate authorization for any source-build investigation of GAMA/H2O. Source-build proposals must keep original candidate identities and identify any replacement release separately.

The subsequent [Core adapter and AMLB runner integration package](stage3_b0_core_runner_integration.md) implements a no-fit Core bridge and verifies two additional Core source-import wheel scopes. It records stock AMLB dependency conflicts and source-only OpenML/ARFF blockers for the four investigated runner candidates; no complete runner lock or runtime qualification is claimed.

### Evidence required before protocol freeze or runtime capability claims

Resolve and byte-verify complete environments on the selected platform without changing the predeclared metrics; record immutable framework and adapter revisions, effective configs, seeds, budget enforcement and parallelism. Then, under separate fit authority, verify objective arguments and selected-build internal behavior, early stopping, model family constraints, probability columns and positive-class identity, failure receipts, and independent ROC-AUC/log-loss/MAE recomputation on held-out predictions. Science must review Core's single-inner-partition variance evidence, H2O family-level compatibility, and any exclusion or secondary-analysis policy before the owner freezes a protocol. The physical execution, dataset-content/admission, and governance gates remain separate.

### Decision required

Science must review whether ROC-AUC, log loss, and MAE remain the B0 primary objectives across all eligible comparators. The recommendation is **yes**, conditional on verifying each selected build's objective flow, early stopping, output shape, and independent scoring. Core V1's source-level MAE path and H2O's proposed sort/stopping configuration address the identified source gaps but do not confer eligibility. Science must decide Core's inner-validation selection policy and H2O's model-family alignment, then the owner must approve the resulting protocol and comparator eligibility. If equal-objective alignment cannot be achieved, Science and the owner must choose and approve one explicit alternative: a revised primary metric/research question, an exclusion from the primary comparison, or a clearly labeled secondary objective-mismatched descriptive result. None is selected by this package.

## Exact decisions required before freeze

1. **Official split artifact — factual source work resolved:** The three hashes, observed identities, and per-fold membership digests are pinned above. Dataset-content correspondence and later admission are separate open gates.
2. **Primary metric and comparator eligibility:** The policy and evidence above are a recommendation, not an approval. Science must decide the exact metrics, comparator objective alignment and any exclusions or alternate analysis; the owner must approve. The OpenML credit-g accuracy field and covertype's absent measure remain source metadata, separately recorded. AMLB's RMSE-first default has not been silently treated as MAE optimization.
3. **Resource and seed policy:** Set and approve actual per-fold/per-task time, memory, cores, fit limits, seed derivation, and hardware parity. Existing Stage 3 dry-run ceilings and historical three-hour AMLB runs are different contexts; neither selects the pilot budget. AMLB's default seed is `auto`.
4. **Comparator versions and configurations:** Review the candidate manifest, then pin actual framework artifacts and dependency closures, the Core B0 adapter and selected preprocessing/search configuration, an implemented Semantic comparator and its own snapshot, tuned Random Forest effective search specification, objective-specific early-stopping/selection arguments, and allowed preprocessing. The AMLB v2.1.7 source tag, task YAML, and candidate comparator manifest pin source references and intent, not executable framework builds.
5. **Failure and analysis rules:** Decide whether any failed-run imputation is appropriate for analysis while retaining Stage 3's explicit failure receipts; precommit complete-slot reporting, metric recomputation, uncertainty, paired comparison, and multiple-comparison rules.
6. **Governance:** Record owner/science review decisions and later separate dataset rights/admission and protected execution approvals. A complete draft may become `PROTOCOL_READY_FOR_INDEPENDENT_REVIEW`; it is not independently frozen or scientifically accepted until that review occurs.

The canonical no-plan protocol draft lives in `tools/release_engineering/stage3_benchmark_protocol.py`. The prior blocked draft digest was `3d880c6c946fef3151a3ebdde5a1558bb97ff0e3c3dd784643619170cd590cb0` with 23 unresolved entries. The new version 2 draft pins the official split evidence; its digest is `ff7c9a20e6d318fa2ebf1115f7c9c68abeaa7861a9c6e3439ec905ccbcfdc6e2` and it has 20 remaining entries. Only the three `official_split:*` entries were removed. The protocol remains `PROTOCOL_BLOCKED_BY_EXACT_UNRESOLVED_DECISIONS`; this does not authorize a physical fit.

The next prerequisite for a freeze review is an approved metric/objective policy, a Core development-selection eligibility decision, and a source-plus-selected-build compatibility decision for every included comparator. The protocol also still lacks an approved resource budget, seed/hardware parity policy, seven verified comparator version/configuration pairs, statistical and failure-analysis rules, and governance references. Dataset-content correspondence, rights/admission, and later execution authority are separate gates. No fit, score, or scientific acceptance is claimed here.

## First-fit runtime qualification decision record

The five historical Core/Tuned RF logs referenced by the earlier handoff are
still absent. Five fresh replacements were generated from the pinned CPython
3.11.15 runner closures and verified against their source, closure, and lock
identities. They are recorded in
[`stage3_b0_runner_import_observations.json`](stage3_b0_runner_import_observations.json),
digest `83ce13cc6ebbc0eafd28470cc53550417b044c082d2130ff5d4f36b0a66f7699`.
The qualification record is
[`stage3_b0_runtime_qualification.json`](stage3_b0_runtime_qualification.json),
digest `a773d8dd3d685dce2e2413d58c2f7f147f96064afcd3a01a5462755678e13d3d`.
It records package versions, runner-closure and source identities, sandbox
limits, historical-log status, current import outcomes, and the no-fit
boundary. Import capability is not runtime objective eligibility or fit
evidence.

Core direct OpenML import still fails at removed `np.sctypes`; the existing
scoped shim imports OpenML 0.13.1 and restores NumPy state. Tuned RF direct
import reaches the same `np.sctypes` failure. Its `sctypes` and `sctypes` plus
`np.NaN` probes both stop earlier than prior observations because AMLB import
requires `pip`, which the pinned 32-package runner closure omits. No package
was added to make those probes pass. The Tuned RF adapter source now matches
its pinned AMLB commit. Core's current adapter source hash differs from its
candidate manifest pin. The production patch remains unapplied and objective
flow is unverified.

The exact engineering smoke proposal is
[`stage3_b0_credit_g_engineering_smoke.json`](stage3_b0_credit_g_engineering_smoke.json),
digest `30552c61ea0094dcd88cfc6b8b02bb8eb8cb9d22cb313d7a0570b12e7fa36905`.
It binds credit-g task 168757 / dataset 31, official repeat 0 / fold 0, ROC-AUC,
`bad` as positive class, source order `good,bad`, raw Core preprocessing, the
declared single-inner-validation Core characteristic, two cores, 4096 MiB, 300
seconds, serial execution, one attempt, and no automatic retry. The owner
selected root seed 42, giving derived slot seed 999734655. Scope and seed are
approved for the engineering smoke; the plan remains fit-disabled.

The no-fit Gate 6 integration trace is
[`stage3_b0_protected_execution_preflight.json`](stage3_b0_protected_execution_preflight.json),
digest `3df990e239259945f66dae397bae2c88394461b528d7a3fe8ebb15b7f2c4ef5d`.
It confirms the source path for admission/custody, authority, worker, Core
adapter, scoring, and receipts, while retaining blockers for formal admission,
registered resource policy, protected authorization, prediction provenance,
runtime receipts, and deferred native host qualification. Physical fit
authority remains zero.

### Historical decisions requested from the owner and independent Science reviewer

The Core-only engineering scope and root seed 42 have since been selected by
the owner. The broader scientific decisions below remain proposals for review.

1. Confirm ROC-AUC, log loss, and MAE as the three proposed primary objectives;
   confirm `bad` and source-ordered probabilities for credit-g; and decide the
   Core raw/single-inner-validation policy.
2. Decide whether the proposed two-comparator smoke remains in scope given the
   missing Tuned RF `pip` bootstrap dependency, and review a separately pinned
   runner-bootstrap/compatibility decision. Do not infer the historical
   `np.NaN` or `_check_fit_params` failures from this run.
3. Approve the exact credit-g fold-0 engineering smoke plan, including a root
   seed, hardware/resource ceiling, one-attempt failure handling, and serial
   process isolation.
4. Grant formal rights/admission and a separately scoped protected Gate 6
   authorization. These decisions are not represented by this record.

## Core execution-path closure (no-fit)

The proposed credit-g fold-zero Core path is bound to the existing protected
architecture: the Core B0 adapter references
`V6MainlineOrchestrator.run_pipeline`; a future protected workload must carry
Gate 6 authorization, the registered resource policy, official fold custody,
and `RealWorkerFitRequest` identity before the worker can run. The new bridge
only validates those future references and provides a synthetic worker double
that has no fit operation. It does not mint or consume credentials and cannot
produce a scientific score.

OpenML 0.13.1's `np.sctypes` access is corrected by the scoped, versioned Core
compatibility overlay. The exact sandbox evidence is recorded in
`stage3_b0_core_runtime_compatibility.json` (digest
`1cf7894fcfdfb72f1f3abc32d36ae456ab0463f65d2923abb23c97dac78a798d`). The
observed import, pinned read-only credit-g loader, and state-restoration checks
are no-fit capability evidence; protected production handoff and formal admission remain pending.

The final preflight is `stage3_b0_core_first_fit_final_preflight.json` (digest
`c2fbf3fc81f49a6be5307f0c44fc62d2886b43fa75458ad4ed07628ab1692c45`). No
approval field is populated by this development milestone. The next action is
to obtain the exact owner, Science, dataset-admission, and protected-host/Gate
6 decisions for this one proposed Core attempt, then issue a separate
physical-fit authorization naming the same plan digest and budget.

The bounded source review keeps the production handoff open. Mainline's current
private Gate 6 map insertion, default and hardcoded resource/seed values, and
`outer_prediction_block=None` do not supply an authenticated Core B0 result
under the proposed smoke ceiling. The bridge records these exact missing
interfaces and cannot call `run_pipeline` under the current no-fit authority.
The historical local broker socket SELinux `init_t` create denial also leaves
protected-host qualification pending. These source and host gaps must be
closed under separate review before an actual execution authorization.
