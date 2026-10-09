# TabArena / TabRepo / AutoGluon artifact audit

Research-only, 2026-09-30. No benchmark framework imported, installed or executed; no training, datasets, prediction arrays, weights, local held_out or GPU were accessed. Read-only upstream source/JSON/CSV/parquet inspection used standard HTTP plus the existing pandas/pyarrow installation. Downloads total approximately 35 MB, with a 28 MB cap on the largest (historical result parquet). All files are under `/tmp/vixana-phase3-tabarena/`.

## Main finding

These are exceptionally rich **configuration-evaluation evidence sources**, but **zero inspected rows are currently certified direct positive Vixana training examples**. The candidate manifest contains **153 real source-row/config joins**, one per 51 datasets × 3 families. Every row has `recommended_for_vixana=false`, exact artifact SHA256, row key, dataset/task IDs, declared hyperparameters, score, validation error, protocol, runtime, and explicit missing-data values. Treat these as evidence-acquisition seeds that require licensing clearance, effective-configuration reconstruction, and separate Vixana evaluation.

Reasons: inspected CatBoost/ExtraTrees/LinearModel scores belong to **8-fold bagged models**, not a single Vixana learner; compact configuration JSON contains declared overrides, not all fitted/default/early-stopped parameters; and I did not establish a data-license grant for the inspected S3 results/configuration objects. A code license or an algorithm's license does not establish that grant.

## Source audit and actual observed counts

| Source | Actually inspected | Observed result records | Learner overlap and use |
|---|---|---:|---|
| TabArena `tabarena-2025-06-12` S3 | Three `results/model_results.parquet`, three `processed/configs_hyperparameters.json`, three `metadata.yaml`, pinned 51-row task CSV, code/checksum definitions | CatBoost **164,016**; ExtraTrees **164,016**; LinearModel **41,616**; total **369,648** | Base families CatBoost, ExtraTrees, LogisticRegression; Ridge only when LinearModel regression uses L2. Bagged-system measurements; conditional configuration prior/rerun seeds, not standalone scores. |
| Historical TabRepo `2023_11_14` | 26,004,189-byte configs.parquet; three pinned family config JSON files; pinned 244-task metadata CSV and context code | **1,106,432** rows; **244** tasks/datasets; **1,530** named configurations; folds 0–2 | CatBoost 145,865 rows /201 configs /243 datasets; ExtraTrees 145,323 /201 /241; LinearModel 38,057 /52 /244. All config names in these families join by removing `_BAG_L1`. Same bagging/effective-parameter/license caveats. |
| AutoGluon v1.3.0 baseline inside TabArena | `metadata.yaml`, 19,744-byte model_results.parquet; pinned v1.3.0 LR adapter source/defaults | **816** rows, one system identifier `AutoGluon_v130_bq_4h8c` across 51 datasets | Whole AutoML system, not a positive target for any of the five Vixana single learners. No per-learner configuration or validation score in this compact baseline parquet. |
| Historical HF `TabArena/benchmark_results` | Search/web-indexed card and file listing; direct live API attempted | None downloaded from HF | Indexed card says CC-BY-4.0 and lists 883-kB result parquet, but live dataset API returned **401**. Do not promise accessibility or transfer its license to unrelated S3 artifacts. |

TabArena family score tables each cover 816 dataset/split pairs, all 51 datasets, 30 distinct *flattened* split indices across datasets, and 201/201/51 configurations respectively. Every observed score maps to its exact config key; `(dataset,fold,method)` keys are unique; no metric/validation metric is null; **all rows have `imputed=false`**. Task mix: **30 binary, 8 multiclass, 13 regression** datasets. The column named `fold` is a flattened outer split identifier, not one of the eight inner bagging children.

Do not conflate published and observed totals. The [TabRepo paper abstract](https://arxiv.org/abs/2311.02971) says 1,310 models/200 datasets, while the [current historical README](https://github.com/autogluon/tabarena/blob/1c6027d512e7decf0b1f1489fee7c1f17d0e81c4/tabrepo.md) describes 1,530 models/211 successful datasets and 3 outer folds with 8-fold bagging. The downloaded raw table has 244 datasets with partial coverage: only **124** have all 4,590 configuration/fold rows. This is a raw acquisition pool, not the paper's filtered complete benchmark. Published model-fit counts must not be reported as usable independent corpus-example counts.

## Stable retrieval and provenance

Pinned TabArena source commit: `1c6027d512e7decf0b1f1489fee7c1f17d0e81c4`.
Pinned historical AutoML2024 commit: `3785b6f7a7853d992627cf97908081d54d908bd3`.
Pinned AutoGluon 1.3.0 adapter-source commit: `94196c0e340089d23c3d6045d473572a59692887`.

These pin inspected source/schema/location definitions, **not a proven execution-code commit for each measured run**; manifest `source_execution_code_commit` remains null.

The TabArena score download pattern is:
`https://tabarena.s3.amazonaws.com/cache/artifacts/tabarena-2025-06-12/methods/{CatBoost|ExtraTrees|LinearModel}/results/model_results.parquet`

Sibling configuration pattern: `processed/configs_hyperparameters.json`; method metadata: `metadata.yaml`.

The three score artifacts' MD5s **match the values in [upstream results_checksums.json at the pinned commit](https://github.com/autogluon/tabarena/blob/1c6027d512e7decf0b1f1489fee7c1f17d0e81c4/packages/tabarena/src/tabarena/models/_artifacts/results_checksums.json)**. Independently computed SHA256s:

| Artifact | Bytes | SHA256 |
|---|---:|---|
| CatBoost scores | 3,599,077 | `ddabfae1dec8b570e40561b6651aa0b95e0c57cc669f7c210909e1efdfd92d4d` |
| ExtraTrees scores | 3,030,790 | `febfdd9cbe1ce21c19bfe3ce7d9af2ab4b8f37a58e6ad4809259eb8f19bf47fb` |
| LinearModel scores | 810,905 | `7e47c4916a0173427e0c8042ee33ab5792d7b8016a4460a5ac9a4613b791618f` |
| TabRepo historical scores | 26,004,189 | `6d815d406e0a69d0c1ec1910ac1a9c5b0142ef821bb4a9a544244e006350836f` |
| AutoGluon baseline scores | 19,744 | `d0be4cb809205df634f1f7cf186a52ccc6617db386d94d5cfd7d17541b287dbb` |

Historical parquet: [2023_11_14/configs.parquet](https://tabrepo.s3.us-west-2.amazonaws.com/contexts/2023_11_14/configs.parquet). Historical row key: `(dataset,tid,fold,framework)`. Config keys lack `_BAG_L1`; join via exact suffix removal, not fuzzy learner-name mapping. [Pinned context definition](https://github.com/autogluon/tabarena/blob/3785b6f7a7853d992627cf97908081d54d908bd3/tabrepo/contexts/context_2023_11_14.py) establishes the source URLs and config file list.

S3 paths themselves are mutable; verify supplied checksums. Artifact row key + hash identifies a reproducible record even if the live path later changes. Local download manifests record every successful object's URL, byte count and SHA256.

## Actual schema and learner identity

TabArena columns: `dataset,fold,method,metric_error,time_train_s,time_infer_s,metric,problem_type,metric_error_val,imputed,impute_method,method_type,config_type,ta_name,ta_suite`. JSON config key equals `method`; its value contains `model_cls,model_type,ag_key,name_prefix,hyperparameters`. Preserve the exact nested AutoGluon arguments, including `ag_args_ensemble`; these are not Vixana proposal parameters.

Use the source's error convention: `metric_error` is minimized; for ROC-AUC it is `1-AUC`, not AUC. Retain both raw error columns; do not silently invert RMSE/log-loss. Runtime is source telemetry, not an LLM-authored complexity signal.

Example actual row: APSFailure / fold 0 / `CatBoost_c1_BAG_L1`: test metric error `0.0061028454`, validation error `0.009566369`, metric `roc_auc`. Its default config declares only AutoGluon naming/time-limit overrides, demonstrating why "hyperparameters available" does not mean the effective fitted parameters are complete.

The [pinned CatBoost descriptor](https://github.com/autogluon/tabarena/blob/1c6027d512e7decf0b1f1489fee7c1f17d0e81c4/packages/tabarena/src/tabarena/models/catboost/info.py) and [ExtraTrees descriptor](https://github.com/autogluon/tabarena/blob/1c6027d512e7decf0b1f1489fee7c1f17d0e81c4/packages/tabarena/src/tabarena/models/extra_trees/info.py) explicitly set `is_bag=True`. The [MethodMetadata contract](https://github.com/autogluon/tabarena/blob/1c6027d512e7decf0b1f1489fee7c1f17d0e81c4/packages/tabarena/src/tabarena/models/_method_metadata.py) explains that reported test probabilities average child predictions. Inspect per-child fit metadata or rerun before attributing these scores to a standalone learner.

[AutoGluon 1.3.0 LR source](https://github.com/autogluon/autogluon/blob/94196c0e340089d23c3d6045d473572a59692887/tabular/src/autogluon/tabular/models/lr/lr_model.py) selects LogisticRegression for classification, Ridge for regression with L2, and Lasso for regression with L1. It derives regression `alpha=1/C`. Thus **LinearModel is not synonymous with ridge_regression**, and L1 regression is unsupported. Explicit adapter-version confirmation is needed before using this conversion. For classification, this inspected adapter lists `penalty` among preprocessing-only parameters and removes it before estimator construction; a declared `penalty=L1` therefore does **not** establish an L1-fitted classifier in this version. Do not infer fitted behavior from the config label alone. In the 51 TabArena LinearModel configs, 28 use L2 including the default, but only two nondefault declared L2 configs have `0.001 <= C <= 100` (`LinearModel_r31_BAG_L1`, `LinearModel_r4_BAG_L1`).

No inspected artifact supplies `hist_gradient_boosting`. LightGBM/XGBoost/RandomForest remain unsupported; they must not become HistGradientBoosting/ExtraTrees positives.

## Licensing: separated layers

1. **Code**: inspected historical/current TabRepo/TabArena [LICENSE](https://github.com/autogluon/tabarena/blob/1c6027d512e7decf0b1f1489fee7c1f17d0e81c4/LICENSE) is Apache-2.0. This allows broad reuse of covered work subject to license/notice preservation and modification notices; see the [official Apache terms](https://www.apache.org/licenses/LICENSE-2.0). AutoGluon code is likewise Apache-2.0.
2. **Algorithm implementation**: descriptor `license` fields refer to model implementations (e.g. CatBoost Apache-2.0, ExtraTrees BSD-3-Clause). They do not explicitly license the hosted evaluation database.
3. **Hosted result/config data**: no independent S3 artifact data grant established in the inspected metadata, configs, code or README. Mark null/pending legal clarification. The [old HF card](https://huggingface.co/datasets/TabArena/benchmark_results/blob/main/README.md) says CC-BY-4.0, but current API accessibility and whether the exact S3 bytes are within that grant remain unverified. Do not inherit it by association.
4. **Underlying datasets**: the [pinned curated metadata CSV](https://github.com/autogluon/tabarena/blob/1c6027d512e7decf0b1f1489fee7c1f17d0e81c4/packages/tabarena/src/tabarena/benchmark/task/metadata/data/curated_tabarena_dataset_metadata.csv) reports 26 CC BY4, 8 `Public` (ambiguous), 6 Public Domain, 5 CC0, 2 MIT, 2 DbCL1.0, 1 CC BY-SA (`hazelnut-spread-contaminant-detection`), and 1 CC BY-NC-SA (`miami_housing`). These are curator-reported labels, not independently verified legal conclusions. Exclude NC/commercial-unclear/ambiguous records from a commercial corpus until separately cleared. BY-SA and DbCL need scope/redistribution review. Never interpret the benchmark's academic-use curation criterion as blanket commercial permission.

If a particular data artifact's CC-BY4 grant is confirmed, the [official CC-BY4 deed](https://creativecommons.org/licenses/by/4.0/) permits adaptation/commercial reuse with attribution, license link, and change identification. Model/data privacy and other rights remain a separate issue. No legal approval is asserted here.

## The 153 machine-readable acquisition seeds

File: `source_manifest.json (TabArena records)`.

Each dataset appears once per family, using split 0. Named nondefault configs are chosen by deterministic round-robin from those whose disclosed core parameters fit Vixana's relevant numerical bounds, **without selecting on measured scores**. Pools: 14 CatBoost, 41 ExtraTrees, 2 LinearModel configs. This is only a first-stage filter: unsupported extra parameters/defaults/preprocessing/bagging remain and are not discarded. Dataset coverage yields base-family suggestions: CatBoost 51, ExtraTrees 51, logistic 38, ridge 13, HistGradientBoosting 0. This is not a prescribed final corpus balance.

Every record has `exact_vixana_learner=null`, `external_effective_hyperparameters=null`, `vixana_projected_hyperparameters=null`, `vixana_survivor_binding=null`, and `recommended_for_vixana=false`. It retains an informational `candidate_base_vixana_learner` separately. Scientific measurement is `EXTERNAL_EMPIRICAL` for the external bagged system; a later single-learner Vixana score must have separate `VIXANA_EMPIRICAL_EVALUATION` provenance, not overwrite the external score.

Metadata provenance is separate too: join on exact dataset name to task/dataset IDs, feature/sample/class counts, categorical fraction, target imbalance/skew and source license. Missingness, actual training seed, per-child early-stopped iterations, complete preprocessing state, failure traces and execution-source commit are null/unavailable in these compact artifacts. Do not fabricate them or claim a Vixana survivor was used upstream.

Recommended engineering next step: independently redownload/check hashes; clear source/dataset license gates; inspect exact versioned child fit metadata without treating wrapper defaults as final params; run the real Vixana validator on any separately declared proposal projection; evaluate complete OOF in Vixana for the actual executable learner/survivor; keep both source and new evaluation records. Do not use outer test scores as user-context hints or choose benchmark train/validation splits by individual row: entire dataset families belong on one side of the corpus evaluation boundary.


## Ridge-specific evidence gap

The 13 manifest regression/LinearModel rows use two declared L2 configs: `LinearModel_r31_BAG_L1` has `C=39.28387347509524`, giving adapter-derived `alpha=0.025455738234010174`; `LinearModel_r4_BAG_L1` has `C=56.80730601971143`, giving `alpha=0.017603369532310023`. The derivation is backed by the pinned adapter, not invented algorithm substitution. Example stable seed: task 363615 / Another-Dataset-on-used-Fiat-500 / split 0 / r31 has validation RMSE 811.607402537152. Nevertheless its measured score belongs to bagged AutoGluon preprocessing+Ridge, not a standalone Vixana Ridge/survivor. The runtime backend can also be switched to sklearnex by auxiliary `use_daal`, false by default; compact artifacts do not establish every effective auxiliary value.

Prefer independently identified OpenML standalone `sklearn.linear_model.Ridge` flows/runs for externally measured Type-A Ridge examples. If too few exact compatible runs exist, preserve the shortfall: select regression datasets/configuration priors from these seeds, certify the projected parameters with Vixana's real validator, and generate complete-OOF **VIXANA_EMPIRICAL** Ridge evidence. Never relabel the old bagged RMSE as the new standalone result.
